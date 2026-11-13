"""
Context Assembly Service for Comprehensive Project Report Generation (Pipeline A).

Harvests, filters, and token-budgets project artifacts, diagrams, verified literature,
problem-solving chat turns, and hierarchical ChromaDB chunks for individual chapters.
Strictly enforces a 1,800 token budget via tiktoken (cl100k_base) clamped at clean
sentence boundaries.
"""

import json
import logging
import math
import re
import sqlite3
from typing import Any, Dict, List, Optional, Union

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.core.config import DB_PATH
from app.db.models import ChatMessage, LiteratureReference, ProjectArtifact
from app.schemas.report import ChapterSpec
from app.services.context_aggregator import clamp_to_token_budget, count_tokens
from app.services.vector_store import vector_store_service

logger = logging.getLogger(__name__)

MAX_CHAPTER_CONTEXT_TOKENS = 1800


# ─── Diagram Context Helper ──────────────────────────────────────────────────

def _fetch_diagram_summaries(project_id: str, db: Union[Session, AsyncSession, None] = None) -> List[str]:
    """
    Pulls vision summaries from image ProjectArtifact records in SQLite.
    """
    summaries: List[str] = []

    # If sync Session
    if isinstance(db, Session):
        try:
            artifacts = db.query(ProjectArtifact).filter(
                ProjectArtifact.project_id == project_id,
                ProjectArtifact.file_type == "image",
                ProjectArtifact.summary.isnot(None),
            ).all()
            for art in artifacts:
                if art.summary and art.summary.strip():
                    summaries.append(f"Diagram [{art.file_name}]: {art.summary.strip()}")
            return summaries
        except Exception as exc:
            logger.warning(f"Error querying diagram artifacts via Session: {exc}")

    # Direct SQLite connection fallback for speed and thread-safety
    try:
        conn = sqlite3.connect(str(DB_PATH.resolve()))
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT file_name, summary FROM project_artifacts
            WHERE project_id = ? AND file_type = 'image' AND summary IS NOT NULL AND TRIM(summary) != ''
            ORDER BY uploaded_at DESC
            """,
            (project_id,),
        )
        for row in cursor.fetchall():
            s = row["summary"].strip()
            if s:
                summaries.append(f"Diagram [{row['file_name']}]: {s}")
        conn.close()
    except Exception as exc:
        logger.warning(f"Error fetching diagram summaries for '{project_id}': {exc}")

    return summaries


# ─── Literature References Helper ────────────────────────────────────────────

def _fetch_accepted_literature(project_id: str, db: Union[Session, AsyncSession, None] = None) -> List[Dict[str, Any]]:
    """
    Pulls accepted benchmark papers from LiteratureReference in SQLite.
    """
    papers: List[Dict[str, Any]] = []

    # If sync Session
    if isinstance(db, Session):
        try:
            refs = db.query(LiteratureReference).filter(
                LiteratureReference.project_id == project_id
            ).order_by(LiteratureReference.relevance_score.desc()).all()
            for r in refs:
                authors_list = []
                try:
                    authors_list = json.loads(r.authors) if r.authors else []
                except Exception:
                    authors_list = [r.authors] if r.authors else []
                papers.append({
                    "citation_key": r.citation_key or "ref",
                    "title": r.title,
                    "authors": authors_list,
                    "year": r.year,
                    "venue": r.venue or "arXiv",
                    "abstract": r.abstract or "",
                    "category": r.category or "baseline",
                })
            return papers
        except Exception as exc:
            logger.warning(f"Error querying literature via Session: {exc}")

    # Direct SQLite fallback
    try:
        conn = sqlite3.connect(str(DB_PATH.resolve()))
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT citation_key, title, authors, year, venue, abstract, category
            FROM literature_cache
            WHERE project_id = ?
            ORDER BY relevance_score DESC, created_at DESC
            """,
            (project_id,),
        )
        for row in cursor.fetchall():
            authors_list = []
            try:
                authors_list = json.loads(row["authors"]) if row["authors"] else []
            except Exception:
                authors_list = [row["authors"]] if row["authors"] else []
            papers.append({
                "citation_key": row["citation_key"] or "ref",
                "title": row["title"],
                "authors": authors_list,
                "year": row["year"],
                "venue": row["venue"] or "arXiv",
                "abstract": row["abstract"] or "",
                "category": row["category"] or "baseline",
            })
        conn.close()
    except Exception as exc:
        logger.warning(f"Error fetching literature for '{project_id}': {exc}")

    return papers


# ─── Retrospective Chat Turns Helper ─────────────────────────────────────────

def _fetch_retrospective_chat_turns(project_id: str, db: Union[Session, AsyncSession, None] = None) -> List[Dict[str, str]]:
    """
    Extracts problem-solving and architectural pivot turns from ChatMessage where
    key decisions, engineering hurdles, or trade-offs were logged.
    """
    raw_messages: List[Dict[str, str]] = []

    # If sync Session
    if isinstance(db, Session):
        try:
            msgs = db.query(ChatMessage).filter(
                ChatMessage.project_id == project_id
            ).order_by(ChatMessage.timestamp.asc()).all()
            for m in msgs:
                raw_messages.append({"role": m.role, "content": m.content})
        except Exception as exc:
            logger.warning(f"Error querying chat messages via Session: {exc}")

    if not raw_messages:
        try:
            conn = sqlite3.connect(str(DB_PATH.resolve()))
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT role, content FROM chat_messages
                WHERE project_id = ?
                ORDER BY timestamp ASC
                """,
                (project_id,),
            )
            for row in cursor.fetchall():
                raw_messages.append({"role": row["role"], "content": row["content"]})
            conn.close()
        except Exception as exc:
            logger.warning(f"Error fetching chat messages for '{project_id}': {exc}")

    if not raw_messages:
        return []

    # Milestone & Hurdle Indicators
    hurdle_patterns = re.compile(
        r"\b(hurdle|challenge|failed|error|bug|issue|bottleneck|thermal|latency|overheating|packet loss|"
        r"pivot|decision|resolved|solution|fix|trade-off|architecture|novelty|benchmark|compromise)\b",
        re.IGNORECASE,
    )
    ignore_patterns = re.compile(
        r"^(hi|hello|hey|good morning|thanks|thank you|ok|okay|got it|sounds good|yes|sure)[\.!\?]?$",
        re.IGNORECASE,
    )

def _clean_truncate(text: str, max_chars: int = 400) -> str:
    """
    Truncates text cleanly at a sentence or word boundary, ensuring it terminates
    with punctuation rather than being severed mid-word.
    """
    clean = re.sub(r"\s+", " ", text).strip()
    if len(clean) <= max_chars:
        if clean and clean[-1] not in ".!?)\"]|":
            clean += "."
        return clean

    # Try sentence boundary first
    candidate = clean[:max_chars]
    sentence_end = max(candidate.rfind("."), candidate.rfind("!"), candidate.rfind("?"))
    if sentence_end >= int(max_chars * 0.4):
        return candidate[: sentence_end + 1].strip()

    # Fallback to word boundary
    word_end = candidate.rfind(" ")
    if word_end >= int(max_chars * 0.3):
        return candidate[:word_end].strip() + "..."

    return candidate.rstrip() + "..."


    filtered_turns: List[Dict[str, str]] = []
    for m in raw_messages:
        content = m["content"].strip()
        if len(content) < 18 or ignore_patterns.match(content):
            continue
        if hurdle_patterns.search(content):
            # Clean excessive markdown fences or whitespace
            cleaned = re.sub(r"```[a-zA-Z]*\n[\s\S]*?\n```", "[Code Implementation Snippet]", content)
            truncated = _clean_truncate(cleaned, max_chars=400)
            if truncated:
                filtered_turns.append({"role": m["role"], "content": truncated})

    return filtered_turns


# ─── Main Chapter Context Harvester ──────────────────────────────────────────

def harvest_chapter_context(
    project_id: str,
    spec: ChapterSpec,
    db: Union[Session, AsyncSession, None] = None,
    max_tokens: int = MAX_CHAPTER_CONTEXT_TOKENS,
) -> str:
    """
    Harvests all relevant context streams for an individual chapter:
    1. If spec.include_diagrams: Pulls vision summaries from image ProjectArtifact records.
    2. If spec.include_literature: Pulls accepted papers from LiteratureReference table.
    3. If spec.chapter_id == 'retrospective': Extracts decision/hurdle chat milestones.
    4. Queries ChromaDB hierarchical chunks using spec.context_query.
    5. Assembles all streams and strictly clamps under 1,800 tokens at clean sentence boundaries.
    """
    context_sections: List[str] = []

    # 1. Architectural Diagram Analysis (if requested)
    if spec.include_diagrams:
        diagram_summaries = _fetch_diagram_summaries(project_id, db=db)
        if diagram_summaries:
            diag_lines = ["### Verified Architectural Diagram Specifications:"]
            for s in diagram_summaries[:2]:  # Top diagrams
                diag_lines.append(f"- {s}")
            context_sections.append("\n".join(diag_lines))

    # 2. Accepted Literature & Prior Art Benchmarks (if requested)
    if spec.include_literature:
        literature_papers = _fetch_accepted_literature(project_id, db=db)
        if literature_papers:
            lit_lines = ["### Benchmark Prior Art & Literature References:"]
            for p in literature_papers[:4]:
                cite = p["citation_key"]
                title = p["title"]
                year = p.get("year") or "n.d."
                venue = p.get("venue") or "arXiv"
                abstract_snippet = (p.get("abstract") or "")[:180].strip()
                lit_lines.append(f"- [\\cite{{{cite}}}] {title} ({year}, {venue}): {abstract_snippet}...")
            context_sections.append("\n".join(lit_lines))

    # 3. Project Evolution & Retrospective Hurdles (if retrospective chapter)
    if spec.chapter_id == "retrospective" or "retrospective" in spec.title.lower():
        retrospective_turns = _fetch_retrospective_chat_turns(project_id, db=db)
        if retrospective_turns:
            turn_lines = ["### Engineering Hurdles, Trade-Off Decisions & Solutions:"]
            for idx, turn in enumerate(retrospective_turns[:5], 1):
                turn_lines.append(f"Turn {idx} [{turn['role'].upper()}]: {turn['content']}")
            context_sections.append("\n".join(turn_lines))

    # 4. Hierarchical Document Chunks from ChromaDB
    query_str = spec.context_query or spec.title
    try:
        hierarchical_hits = vector_store_service.query_project_hierarchical(
            project_id=project_id,
            query=query_str,
            initial_recall_k=15,
            final_parent_k=3,
        )
        if hierarchical_hits:
            doc_lines = ["### Harvested Project Documentation & Research Artifacts:"]
            for hit in hierarchical_hits:
                src_name = hit.get("file_name") or "Project Upload"
                crumb = hit.get("breadcrumb") or "Section"
                txt = hit.get("text", "").strip()
                if txt:
                    # Compact snippet with clean boundary
                    clean_txt = _clean_truncate(txt, max_chars=450)
                    doc_lines.append(f"[Source: {src_name} | {crumb}]:\n{clean_txt}")
            context_sections.append("\n\n".join(doc_lines))
    except Exception as exc:
        logger.warning(f"Error querying hierarchical vector chunks for '{project_id}': {exc}")

    # 4b. Verified Knowledge Graph Connections & Provenance
    try:
        from app.services.graph_service import ProjectGraphService
        graph_svc = ProjectGraphService(project_id)
        kg_context = graph_svc.query_subgraph_context(query_str)
        if kg_context:
            context_sections.append(f"### Verified Knowledge Graph Relationships:\n{kg_context}")
    except Exception as kg_err:
        logger.debug(f"Knowledge graph injection skipped in report context: {kg_err}")

    # Combine all harvested context streams
    if not context_sections:
        combined_text = (
            f"Project Context for {spec.title}:\n"
            f"Focus on concrete engineering architecture, operational safety constraints, and reproducible metrics."
        )
    else:
        combined_text = "\n\n---\n\n".join(context_sections)

    # 5. Strict Sentence-Boundary Clamping via Tiktoken (1,800 tokens)
    clamped_context = clamp_to_token_budget(
        text=combined_text,
        max_tokens=max_tokens,
        encoding_name="cl100k_base",
    ).strip()

    # Ensure clamped context terminates cleanly with punctuation
    if clamped_context and clamped_context[-1] not in ".!?)\"]|":
        clamped_context += "."

    logger.info(
        f"Harvested context for chapter '{spec.chapter_id}': "
        f"{count_tokens(clamped_context)} tokens (budget: {max_tokens})"
    )

    return clamped_context
