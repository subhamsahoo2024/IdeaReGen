"""
Context Harvesting and Aggregation Layer.

Extracts, synchronizes, and token-budgets project evolution, diagram summaries,
verified academic literature, and hierarchical document chunks for document synthesis.

Modules:
1. Chronology Extraction:
   - extract_project_evolution: Queries chat messages, filters greetings/short confirmations,
     and extracts key milestones (problem formulation, architecture decisions, hurdles, novelty claims).
2. Artifact & Diagram Context Fetcher:
   - get_diagram_contexts: Fetches ProjectArtifact records where file_type == 'image'
     and extracts stored vision analysis summaries.
3. Literature & Citation Context Fetcher:
   - get_project_literature: Fetches verified papers from LiteratureReference in SQLite,
     returning citation_key, title, authors, year, abstract, relevance_score.
4. Token-Budgeted Section Context Builder:
   - build_section_context: Queries ChromaDB hierarchical chunks, appends relevant diagram
     and chronology context, and strictly clamps under max_tokens at clean sentence boundaries
     using tiktoken.
"""

import asyncio
import json
import logging
import math
import re
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Union

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.core.config import DB_PATH
from app.db.models import ChatMessage, LiteratureReference, Project, ProjectArtifact
from app.services.vector_store import vector_store_service

logger = logging.getLogger(__name__)

# ─── Tiktoken Initialization & Token Budgeting ───────────────────────────────

_TIKTOKEN_AVAILABLE = False
_ENCODER = None

try:
    import tiktoken

    _TIKTOKEN_AVAILABLE = True
    try:
        _ENCODER = tiktoken.get_encoding("cl100k_base")
    except Exception as enc_err:
        logger.warning(f"Could not load tiktoken cl100k_base encoding ({enc_err}); trying gpt-4 default.")
        _ENCODER = tiktoken.encoding_for_model("gpt-4")
except Exception as exc:
    logger.warning(f"tiktoken not available ({exc}); falling back to character-ratio token budgeting.")
    _TIKTOKEN_AVAILABLE = False
    _ENCODER = None


def count_tokens(text: str, encoding_name: str = "cl100k_base") -> int:
    """
    Counts tokens accurately using tiktoken if available, with a conservative fallback.
    """
    if not text:
        return 0

    if _ENCODER is not None:
        try:
            return len(_ENCODER.encode(text))
        except Exception:
            pass

    # Standard rule of thumb: ~4 characters per token in English
    return max(1, math.ceil(len(text) / 4.0))


def clamp_to_token_budget(
    text: str,
    max_tokens: int = 1800,
    encoding_name: str = "cl100k_base",
) -> str:
    """
    Truncates text strictly under max_tokens at a clean sentence or paragraph boundary,
    preventing mid-sentence or mid-word cuts.
    """
    if not text or max_tokens <= 0:
        return ""

    current_tokens = count_tokens(text, encoding_name=encoding_name)
    if current_tokens <= max_tokens:
        return text.strip()

    # If tiktoken is available, decode tokens slice to get the maximum allowable candidate text
    if _ENCODER is not None:
        try:
            token_ids = _ENCODER.encode(text)
            if len(token_ids) > max_tokens:
                candidate = _ENCODER.decode(token_ids[:max_tokens])
            else:
                candidate = text
        except Exception:
            candidate = text[: max_tokens * 4]
    else:
        candidate = text[: max_tokens * 4]

    # Check if candidate ends cleanly on sentence terminator
    trimmed = candidate.rstrip()
    if trimmed and trimmed[-1] in ".!?":
        if count_tokens(trimmed, encoding_name=encoding_name) <= max_tokens:
            return trimmed

    # 1. Look for the last sentence boundary: [.!?] followed by whitespace or newline
    sentence_breaks = [m.start() for m in re.finditer(r"(?<=[.!?])(?:\s+|\n+)", candidate)]
    if sentence_breaks:
        # Check from the latest boundary backwards until token budget is strictly satisfied
        for break_idx in reversed(sentence_breaks):
            candidate_sentence = candidate[:break_idx].strip()
            if candidate_sentence and count_tokens(candidate_sentence, encoding_name=encoding_name) <= max_tokens:
                return candidate_sentence

    # 2. Check for paragraph boundary (\n\n)
    last_para = candidate.rfind("\n\n")
    if last_para != -1 and last_para >= int(len(candidate) * 0.25):
        candidate_para = candidate[:last_para].strip()
        if candidate_para and count_tokens(candidate_para, encoding_name=encoding_name) <= max_tokens:
            return candidate_para

    # 3. Check for single newline boundary (\n)
    last_line = candidate.rfind("\n")
    if last_line != -1 and last_line >= int(len(candidate) * 0.25):
        candidate_line = candidate[:last_line].strip()
        if candidate_line and count_tokens(candidate_line, encoding_name=encoding_name) <= max_tokens:
            return candidate_line

    # 4. Fallback to word boundary
    last_space = candidate.rfind(" ")
    if last_space != -1 and last_space >= int(len(candidate) * 0.2):
        candidate_word = candidate[:last_space].strip() + "..."
        if count_tokens(candidate_word, encoding_name=encoding_name) <= max_tokens:
            return candidate_word

    # 5. Hard character clamp fallback ensuring token budget is never exceeded
    clamped = candidate
    while clamped and count_tokens(clamped, encoding_name=encoding_name) > max_tokens:
        clamped = clamped[:-1].rstrip()

    return clamped


# ─── Database Access Helpers (Sync & Async Resilient) ────────────────────────

def _fetch_chat_messages(
    project_id: str,
    db_session: Optional[Any] = None,
    db_path: Optional[Path] = None,
) -> List[ChatMessage]:
    """
    Fetches ChatMessage records for project_id sorted chronologically.
    Supports SQLAlchemy sync Session, mock sessions, or direct SQLite access.
    """
    if db_session is not None and hasattr(db_session, "execute") and not isinstance(db_session, AsyncSession):
        try:
            stmt = (
                select(ChatMessage)
                .where(ChatMessage.project_id == project_id)
                .order_by(ChatMessage.timestamp.asc(), ChatMessage.id.asc())
            )
            res = db_session.execute(stmt)
            if hasattr(res, "scalars"):
                return list(res.scalars().all())
            elif hasattr(res, "all"):
                all_res = res.all()
                return [r[0] if isinstance(r, (tuple, list)) else r for r in all_res]
            return list(res)
        except Exception as exc:
            logger.debug(f"Direct session execution failed ({exc}); querying SQLite fallback.")

    # Direct SQLite query (guarantees non-blocking reads in async or standalone mode)
    target_db = (db_path or DB_PATH).resolve()
    if not target_db.exists():
        return []

    messages: List[ChatMessage] = []
    conn = sqlite3.connect(str(target_db))
    try:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, project_id, role, content, attached_files, timestamp
            FROM chat_messages
            WHERE project_id = ?
            ORDER BY timestamp ASC, id ASC
            """,
            (project_id,),
        )
        for row in cursor.fetchall():
            msg = ChatMessage(
                id=row["id"],
                project_id=row["project_id"],
                role=row["role"],
                content=row["content"] or "",
                attached_files=row["attached_files"] or "[]",
            )
            messages.append(msg)
    finally:
        conn.close()

    return messages


def _fetch_image_artifacts(
    project_id: str,
    db_session: Optional[Any] = None,
    db_path: Optional[Path] = None,
) -> List[ProjectArtifact]:
    """
    Fetches all ProjectArtifact records where file_type == 'image'.
    """
    if db_session is not None and hasattr(db_session, "execute") and not isinstance(db_session, AsyncSession):
        try:
            stmt = select(ProjectArtifact).where(
                ProjectArtifact.project_id == project_id,
                ProjectArtifact.file_type == "image",
            )
            res = db_session.execute(stmt)
            if hasattr(res, "scalars"):
                return list(res.scalars().all())
            elif hasattr(res, "all"):
                all_res = res.all()
                return [r[0] if isinstance(r, (tuple, list)) else r for r in all_res]
            return list(res)
        except Exception as exc:
            logger.debug(f"Direct session execution failed ({exc}); querying SQLite fallback.")

    target_db = (db_path or DB_PATH).resolve()
    if not target_db.exists():
        return []

    artifacts: List[ProjectArtifact] = []
    conn = sqlite3.connect(str(target_db))
    try:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, project_id, file_name, file_type, file_path, file_size, status, summary
            FROM project_artifacts
            WHERE project_id = ? AND file_type = 'image'
            ORDER BY uploaded_at DESC
            """,
            (project_id,),
        )
        for row in cursor.fetchall():
            art = ProjectArtifact(
                id=row["id"],
                project_id=row["project_id"],
                file_name=row["file_name"],
                file_type=row["file_type"],
                file_path=row["file_path"],
                file_size=row["file_size"],
                status=row["status"],
                summary=row["summary"],
            )
            artifacts.append(art)
    finally:
        conn.close()

    return artifacts


def _fetch_literature_references(
    project_id: str,
    db_session: Optional[Any] = None,
    db_path: Optional[Path] = None,
) -> List[LiteratureReference]:
    """
    Fetches all verified papers from LiteratureReference (literature_cache table).
    """
    if db_session is not None and hasattr(db_session, "execute") and not isinstance(db_session, AsyncSession):
        try:
            stmt = (
                select(LiteratureReference)
                .where(LiteratureReference.project_id == project_id)
                .order_by(LiteratureReference.relevance_score.desc(), LiteratureReference.created_at.desc())
            )
            res = db_session.execute(stmt)
            if hasattr(res, "scalars"):
                return list(res.scalars().all())
            elif hasattr(res, "all"):
                all_res = res.all()
                return [r[0] if isinstance(r, (tuple, list)) else r for r in all_res]
            return list(res)
        except Exception as exc:
            logger.debug(f"Direct session execution failed ({exc}); querying SQLite fallback.")

    target_db = (db_path or DB_PATH).resolve()
    if not target_db.exists():
        return []

    references: List[LiteratureReference] = []
    conn = sqlite3.connect(str(target_db))
    try:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, project_id, citation_key, title, authors, year, venue, abstract,
                   url, doi, bibtex, relevance_score, category, source
            FROM literature_cache
            WHERE project_id = ?
            ORDER BY relevance_score DESC, year DESC, created_at DESC
            """,
            (project_id,),
        )
        for row in cursor.fetchall():
            ref = LiteratureReference(
                id=row["id"],
                project_id=row["project_id"],
                citation_key=row["citation_key"] or "",
                title=row["title"],
                authors=row["authors"] or "[]",
                year=row["year"],
                venue=row["venue"] or "arXiv",
                abstract=row["abstract"] or "",
                url=row["url"] or "",
                doi=row["doi"],
                bibtex=row["bibtex"] or "",
                relevance_score=float(row["relevance_score"] or 0.0),
                category=row["category"] or "methodology",
                source=row["source"] or "unknown",
            )
            references.append(ref)
    finally:
        conn.close()

    return references


def _fetch_project_metadata(
    project_id: str,
    db_session: Optional[Any] = None,
    db_path: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """Fetches high-level project metadata (title, description)."""
    if db_session is not None and hasattr(db_session, "execute") and not isinstance(db_session, AsyncSession):
        try:
            stmt = select(Project).where(Project.id == project_id)
            res = db_session.execute(stmt)
            proj = res.scalar_one_or_none() if hasattr(res, "scalar_one_or_none") else None
            if proj:
                return {"title": proj.title, "description": proj.description or ""}
        except Exception:
            pass

    target_db = (db_path or DB_PATH).resolve()
    if not target_db.exists():
        return None

    conn = sqlite3.connect(str(target_db))
    try:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute("SELECT title, description FROM projects WHERE id = ?", (project_id,))
        row = cursor.fetchone()
        if row:
            return {"title": row["title"], "description": row["description"] or ""}
    finally:
        conn.close()

    return None


# ─── 1. Chronology Extraction ────────────────────────────────────────────────

GREETING_CONFIRMATION_PATTERN = re.compile(
    r"^(?:"
    r"hi|hello|hey|good\s+(?:morning|afternoon|evening)|"
    r"thanks|thank\s+you|thank\s+you\s+so\s+much|thanks\s+a\s+lot|"
    r"ok|okay|okay\s+thanks|ok\s+thanks|got\s+it|sure|sounds\s+good|yes|no|"
    r"great|acknowledged|will\s+do|alright|perfect|awesome|understood|"
    r"makes\s+sense|let\'s\s+do\s+it|noted"
    r")[\s.!?,]*$",
    re.IGNORECASE,
)


def _clean_milestone_text(text: str) -> str:
    """Cleans markdown bullets, leading colons, quotes, and excess whitespace."""
    t = text.strip()
    t = re.sub(r"^(?:[-*•]|\d+\.|\>|\:)\s*", "", t)
    t = t.strip("\"'` :-\t")
    # Capitalize first character
    if t:
        t = t[0].upper() + t[1:]
    return t.strip()


def extract_project_evolution(
    project_id: str,
    db_session: Optional[Any] = None,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Extracts key project evolution milestones from ChatMessage history in SQLite:
    - Filters out greetings and short confirmations (< 15 characters).
    - Extracts key decision milestones:
        * problem formulation
        * architecture critiques & design decisions
        * novelty agreements & claims
        * implementation hurdles & bottlenecks
    - Returns condensed structured summary dictionary:
        {
            "problem_statement": str,
            "decisions": list[str],
            "hurdles_faced": list[str],
            "novelty_claims": list[str]
        }
    """
    messages = _fetch_chat_messages(project_id, db_session=db_session, db_path=db_path)

    # 1. Filter out greetings and short confirmations (< 15 characters)
    meaningful_messages: List[ChatMessage] = []
    for msg in messages:
        content = (msg.content or "").strip()
        if len(content) < 15:
            continue
        if GREETING_CONFIRMATION_PATTERN.match(content):
            continue
        meaningful_messages.append(msg)

    problem_candidates: List[str] = []
    decisions: List[str] = []
    hurdles_faced: List[str] = []
    novelty_claims: List[str] = []

    seen_decisions: Set[str] = set()
    seen_hurdles: Set[str] = set()
    seen_novelty: Set[str] = set()

    def add_decision(text: str) -> None:
        cleaned = _clean_milestone_text(text)
        norm = re.sub(r"[^a-z0-9]", "", cleaned.lower())
        if len(cleaned) >= 12 and norm not in seen_decisions:
            seen_decisions.add(norm)
            decisions.append(cleaned)

    def add_hurdle(text: str) -> None:
        cleaned = _clean_milestone_text(text)
        norm = re.sub(r"[^a-z0-9]", "", cleaned.lower())
        if len(cleaned) >= 12 and norm not in seen_hurdles:
            seen_hurdles.add(norm)
            hurdles_faced.append(cleaned)

    def add_novelty(text: str) -> None:
        cleaned = _clean_milestone_text(text)
        norm = re.sub(r"[^a-z0-9]", "", cleaned.lower())
        if len(cleaned) >= 12 and norm not in seen_novelty:
            seen_novelty.add(norm)
            novelty_claims.append(cleaned)

    # Regex patterns for milestone classification
    re_problem = re.compile(
        r"(?:the\s+problem\s+(?:statement|we\s+are\s+tackling|to\s+solve)\s+(?:is|focuses\s+on|centers\s+around)?[:\s]+|"
        r"(?:our\s+goal|project\s+goal|primary\s+objective)\s+is\s+to\s+|"
        r"(?:we\s+aim\s+to|aiming\s+to|we\s+are\s+building|we\s+are\s+developing|developing|we\s+propose\s+(?:a|an)?)\s+|"
        r"(?:this\s+project\s+addresses|tackles|tackling\s+the\s+challenge\s+of)\s+)"
        r"([^.!?\n]{15,})",
        re.IGNORECASE,
    )

    re_decision = re.compile(
        r"(?:(?:we(?:\s+have)?\s+)?(?:decided\s+to|opted\s+for|chose\s+to|agreed\s+(?:to|on)|settled\s+on)\s+|"
        r"(?:architectural\s+decision|architecture\s+critique|design\s+selection|stack\s+choice|consensus):\s*|"
        r"(?:switched\s+to|migrated\s+to|recommend\s+using|implementing\s+with)\s+|"
        r"(?:we\s+will\s+use|we\s+should\s+use)\s+)"
        r"([^.!?\n]{10,})",
        re.IGNORECASE,
    )

    re_hurdle = re.compile(
        r"(?:(?:faced(?:\s+an)?|encountered|ran\s+into|struggled\s+with|issue\s+with|problem\s+with)\s+|"
        r"(?:technical\s+hurdle|key\s+hurdle|challenge|bottleneck|limitation|roadblock|obstacle):\s*|"
        r"(?:out\s+of\s+memory|oom\s+error|high\s+latency|thermal\s+throttling|hardware\s+constraint|slowdown)\s+(?:in|when|during|caused)?\s*|"
        r"(?:(?:caused|causing)\s+(?:high\s+false\s+positive|errors|failures|performance\s+issues|bottlenecks))\s+|"
        r"(?:failed\s+to|unable\s+to|struggling\s+to)\s+)"
        r"([^.!?\n]{10,})",
        re.IGNORECASE,
    )

    re_novelty = re.compile(
        r"(?:(?:(?:our\s+)?(?:key\s+|core\s+)?novelty(?:\s+claim)?|key\s+contribution|innovation|unique\s+aspect|differentiator)(?:\s+is\s+that|\s+is|\s*:\s*)\s*|"
        r"(?:our\s+novel\s+approach|our\s+core\s+contribution\s+is|differentiator\s+is)\s+|"
        r"(?:unlike\s+existing|in\s+contrast\s+to\s+prior|improvement\s+over\s+(?:sota|baseline)|outperforms\s+existing)\s+|"
        r"(?:first\s+to\s+demonstrate|first\s+to\s+propose|first\s+to\s+implement|first\s+edge-native)\s+)"
        r"([^.!?\n]{10,})",
        re.IGNORECASE,
    )

    # 2. Iterate through meaningful messages and parse both structured headers & conversational sentences
    for msg in meaningful_messages:
        content = msg.content

        # A. Check for structured Markdown sections (e.g. ### Key Decisions)
        sections = re.split(r"(?m)^#{1,4}\s+", content)
        for sec in sections:
            sec_clean = sec.strip()
            if not sec_clean:
                continue
            lines = sec_clean.splitlines()
            header = lines[0].lower()
            body_lines = lines[1:]

            is_problem_sec = any(k in header for k in ["problem", "formulation", "objective", "scope", "statement"])
            is_decision_sec = any(k in header for k in ["decision", "architecture", "critique", "design choice", "stack"])
            is_hurdle_sec = any(k in header for k in ["hurdle", "challenge", "bottleneck", "issue", "limitation", "obstacle"])
            is_novelty_sec = any(k in header for k in ["novelty", "contribution", "innovation", "differentiator", "unique"])

            for line in body_lines:
                clean_l = _clean_milestone_text(line)
                if not clean_l or len(clean_l) < 10:
                    continue
                if is_problem_sec:
                    problem_candidates.append(clean_l)
                elif is_decision_sec:
                    add_decision(clean_l)
                elif is_hurdle_sec:
                    add_hurdle(clean_l)
                elif is_novelty_sec:
                    add_novelty(clean_l)

        # B. Conversational regex scanning over sentences
        sentences = re.split(r"(?<=[.!?\n])\s+", content)
        for s in sentences:
            s_clean = s.strip()
            if not s_clean or len(s_clean) < 12:
                continue

            for match in re_problem.finditer(s_clean):
                val = match.group(1).strip(" .!?")
                if len(val) >= 15:
                    problem_candidates.append(val)

            for match in re_decision.finditer(s_clean):
                add_decision(match.group(1).strip(" .!?"))

            for match in re_hurdle.finditer(s_clean):
                add_hurdle(match.group(1).strip(" .!?"))

            for match in re_novelty.finditer(s_clean):
                add_novelty(match.group(1).strip(" .!?"))

    # Synthesize problem statement
    problem_statement = ""
    if problem_candidates:
        # Sort by length and pick the most descriptive formulation
        problem_candidates.sort(key=len, reverse=True)
        problem_statement = _clean_milestone_text(problem_candidates[0])
    else:
        # Fallback to project metadata description if available
        meta = _fetch_project_metadata(project_id, db_session=db_session, db_path=db_path)
        if meta and meta.get("description"):
            problem_statement = meta["description"].strip()
        elif meta and meta.get("title"):
            problem_statement = f"Investigating and developing {meta['title']}."

    return {
        "problem_statement": problem_statement,
        "decisions": decisions[:12],
        "hurdles_faced": hurdles_faced[:12],
        "novelty_claims": novelty_claims[:12],
    }


# ─── 2. Artifact & Diagram Context Fetcher ────────────────────────────────────

def get_diagram_contexts(
    project_id: str,
    db_session: Optional[Any] = None,
    db_path: Optional[Path] = None,
) -> List[str]:
    """
    Fetches all ProjectArtifact records where file_type == 'image'
    and extracts the stored vision analysis summaries describing architecture/flowcharts.
    """
    artifacts = _fetch_image_artifacts(project_id, db_session=db_session, db_path=db_path)

    diagram_summaries: List[str] = []
    for art in artifacts:
        summary = (art.summary or "").strip()
        if summary:
            diagram_summaries.append(summary)

    logger.info(f"Retrieved {len(diagram_summaries)} diagram vision summary(s) for project '{project_id}'")
    return diagram_summaries


# ─── 3. Literature & Citation Context Fetcher ─────────────────────────────────

def get_project_literature(
    project_id: str,
    db_session: Optional[Any] = None,
    db_path: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """
    Fetches all verified papers from LiteratureReference in SQLite.
    Returns list of dicts with:
      - citation_key: str
      - title: str
      - authors: list[str]
      - year: int or None
      - abstract: str
      - relevance_score: float
    """
    refs = _fetch_literature_references(project_id, db_session=db_session, db_path=db_path)

    results: List[Dict[str, Any]] = []
    for r in refs:
        # Parse authors JSON or comma-delimited string into list of author names
        authors_list: List[str] = []
        raw_authors = r.authors
        if isinstance(raw_authors, list):
            authors_list = [str(a).strip() for a in raw_authors if str(a).strip()]
        elif isinstance(raw_authors, str):
            try:
                loaded = json.loads(raw_authors)
                if isinstance(loaded, list):
                    authors_list = [str(a).strip() for a in loaded if str(a).strip()]
                else:
                    authors_list = [str(loaded).strip()]
            except Exception:
                authors_list = [a.strip() for a in raw_authors.split(",") if a.strip()]

        results.append({
            "citation_key": r.citation_key or "",
            "title": r.title or "",
            "authors": authors_list,
            "year": r.year,
            "abstract": r.abstract or "",
            "relevance_score": float(r.relevance_score or 0.0),
        })

    logger.info(f"Retrieved {len(results)} literature reference(s) for project '{project_id}'")
    return results


# ─── 4. Token-Budgeted Section Context Builder ────────────────────────────────

def build_section_context(
    project_id: str,
    section_name: str,
    query: str,
    max_tokens: int = 1800,
    db_session: Optional[Any] = None,
    db_path: Optional[Path] = None,
) -> str:
    """
    Constructs a token-budgeted section context prompt:
    1. Uses tiktoken to enforce the hard token budget.
    2. Queries ChromaDB via vector_store_service.query_project_hierarchical using section-specific query.
    3. Appends extracted diagram summaries and chronology snippets if relevant to that section.
    4. Clamps the combined text strictly under max_tokens at a clean sentence boundary.
    """
    sec_lower = (section_name or "").lower().strip()
    query_text = (query or "").strip()
    effective_query = query_text if query_text else section_name

    # 1. Query ChromaDB Hierarchical Vector Storage
    retrieved_chunks: List[Dict[str, Any]] = []
    try:
        retrieved_chunks = vector_store_service.query_project_hierarchical(
            project_id=project_id,
            query=effective_query,
            initial_recall_k=15,
            final_parent_k=4,
        )
    except Exception as exc:
        logger.warning(f"ChromaDB retrieval warning for project '{project_id}': {exc}")
        retrieved_chunks = []

    # 2. Retrieve Diagram Contexts
    diagram_summaries = get_diagram_contexts(project_id, db_session=db_session, db_path=db_path)

    # 3. Retrieve Project Evolution Chronology
    evolution = extract_project_evolution(project_id, db_session=db_session, db_path=db_path)

    # 4. Retrieve Literature References
    literature_refs = get_project_literature(project_id, db_session=db_session, db_path=db_path)

    # Determine Section Category Relevance
    is_architecture = any(
        k in sec_lower or k in query_text.lower()
        for k in [
            "architecture",
            "diagram",
            "system",
            "design",
            "method",
            "methodology",
            "pipeline",
            "workflow",
            "flowchart",
            "component",
            "overview",
            "hardware",
            "model",
        ]
    )

    is_introduction = any(
        k in sec_lower or k in query_text.lower()
        for k in [
            "introduction",
            "background",
            "problem",
            "motivation",
            "scope",
            "abstract",
            "contribution",
            "objective",
        ]
    )

    is_hurdles_discussion = any(
        k in sec_lower or k in query_text.lower()
        for k in [
            "discussion",
            "challenge",
            "hurdle",
            "limitation",
            "evaluation",
            "result",
            "analysis",
            "future work",
            "conclusion",
        ]
    )

    is_literature = any(
        k in sec_lower or k in query_text.lower()
        for k in [
            "related work",
            "literature",
            "prior art",
            "state of the art",
            "sota",
            "benchmark",
            "benchmarking",
            "citation",
            "survey",
        ]
    )

    # Assemble Structured Sections
    sections_text: List[str] = [f"=== CONTEXT FOR SECTION: {section_name.upper()} ==="]

    # A. Relevant Document Excerpts from Hierarchical RAG
    if retrieved_chunks:
        sections_text.append("--- Verified Document & Artifact Excerpts ---")
        for chunk in retrieved_chunks:
            crumb = chunk.get("breadcrumb") or "Document"
            fname = chunk.get("file_name") or "Artifact"
            text_body = (chunk.get("text") or "").strip()
            if text_body:
                sections_text.append(f"[{crumb} | Source: {fname}]\n{text_body}")

    # B. Architecture & Diagram Vision Summaries
    if is_architecture and diagram_summaries:
        sections_text.append("--- System Architecture & Diagram Analyses ---")
        for idx, d_summary in enumerate(diagram_summaries, 1):
            sections_text.append(f"[Diagram Analysis #{idx}]\n{d_summary}")

    # C. Project Chronology Milestones
    chronology_items: List[str] = []

    # Problem Statement: include in intro, architecture, or general
    if (is_introduction or not (is_hurdles_discussion or is_literature)) and evolution.get("problem_statement"):
        chronology_items.append(f"• Problem Formulation: {evolution['problem_statement']}")

    # Decisions: include in architecture, methodology, discussion, or general
    if (is_architecture or is_hurdles_discussion or not is_introduction) and evolution.get("decisions"):
        dec_list = "; ".join(evolution["decisions"][:4])
        chronology_items.append(f"• Key Architecture & Design Decisions: {dec_list}")

    # Hurdles: include in discussion, architecture, conclusion, or general
    if (is_hurdles_discussion or is_architecture or not is_literature) and evolution.get("hurdles_faced"):
        hurdles_list = "; ".join(evolution["hurdles_faced"][:4])
        chronology_items.append(f"• Technical Challenges & Hurdles Faced: {hurdles_list}")

    # Novelty Claims: include in intro, literature, conclusion, or general
    if (is_introduction or is_literature or is_hurdles_discussion) and evolution.get("novelty_claims"):
        novelty_list = "; ".join(evolution["novelty_claims"][:4])
        chronology_items.append(f"• Novelty & Differentiator Claims: {novelty_list}")

    if chronology_items:
        sections_text.append("--- Project Evolution & Milestones ---")
        sections_text.extend(chronology_items)

    # D. Verified Literature & Citation Anchors
    if is_literature or is_introduction:
        if literature_refs:
            sections_text.append("--- Verified Academic Literature & Citations ---")
            for paper in literature_refs[:5]:
                cite_key = paper.get("citation_key") or "ref"
                p_title = paper.get("title") or "Untitled"
                p_authors = ", ".join(paper.get("authors") or [])[:60]
                p_year = paper.get("year") or "n.d."
                p_abstract = (paper.get("abstract") or "")[:250]
                sections_text.append(
                    f"[{cite_key}] {p_title} ({p_authors}, {p_year}).\nAbstract: {p_abstract}..."
                )

    # E. Verified Knowledge Graph Relational Facts
    try:
        from app.services.graph_service import ProjectGraphService
        graph_svc = ProjectGraphService(project_id)
        kg_context = graph_svc.query_subgraph_context(query_text or section_name)
        if kg_context:
            sections_text.append(f"--- Verified Knowledge Graph Connections ---\n{kg_context}")
    except Exception as kg_err:
        logger.debug(f"Knowledge graph injection into section context skipped: {kg_err}")

    raw_assembled = "\n\n".join(sections_text)

    # 5. Enforce Hard Token Budget Clamping at Clean Sentence Boundary
    clamped_context = clamp_to_token_budget(raw_assembled, max_tokens=max_tokens)
    return clamped_context


# ─── Asynchronous Wrappers for FastAPI & LangGraph ───────────────────────────

async def async_extract_project_evolution(
    project_id: str,
    db_session: Optional[Any] = None,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Asynchronous wrapper for extract_project_evolution."""
    return await asyncio.to_thread(extract_project_evolution, project_id, db_session, db_path)


async def async_get_diagram_contexts(
    project_id: str,
    db_session: Optional[Any] = None,
    db_path: Optional[Path] = None,
) -> List[str]:
    """Asynchronous wrapper for get_diagram_contexts."""
    return await asyncio.to_thread(get_diagram_contexts, project_id, db_session, db_path)


async def async_get_project_literature(
    project_id: str,
    db_session: Optional[Any] = None,
    db_path: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """Asynchronous wrapper for get_project_literature."""
    return await asyncio.to_thread(get_project_literature, project_id, db_session, db_path)


async def async_build_section_context(
    project_id: str,
    section_name: str,
    query: str,
    max_tokens: int = 1800,
    db_session: Optional[Any] = None,
    db_path: Optional[Path] = None,
) -> str:
    """Asynchronous wrapper for build_section_context."""
    return await asyncio.to_thread(
        build_section_context,
        project_id,
        section_name,
        query,
        max_tokens,
        db_session,
        db_path,
    )


# ─── ContextAggregator Class & Singleton ─────────────────────────────────────

class ContextAggregator:
    """OOP Service wrapper for Dependency Injection and testing."""

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path

    def extract_project_evolution(
        self,
        project_id: str,
        db_session: Optional[Any] = None,
    ) -> Dict[str, Any]:
        return extract_project_evolution(project_id, db_session=db_session, db_path=self.db_path)

    def get_diagram_contexts(
        self,
        project_id: str,
        db_session: Optional[Any] = None,
    ) -> List[str]:
        return get_diagram_contexts(project_id, db_session=db_session, db_path=self.db_path)

    def get_project_literature(
        self,
        project_id: str,
        db_session: Optional[Any] = None,
    ) -> List[Dict[str, Any]]:
        return get_project_literature(project_id, db_session=db_session, db_path=self.db_path)

    def build_section_context(
        self,
        project_id: str,
        section_name: str,
        query: str,
        max_tokens: int = 1800,
        db_session: Optional[Any] = None,
    ) -> str:
        return build_section_context(
            project_id=project_id,
            section_name=section_name,
            query=query,
            max_tokens=max_tokens,
            db_session=db_session,
            db_path=self.db_path,
        )


context_aggregator = ContextAggregator()
