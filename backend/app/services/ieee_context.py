"""
Context Harvester for Pipeline B (Research Paper Generator).

Harvests, filters, and token-budgets project artifacts, verified literature benchmarks,
diagram summaries, and hierarchical ChromaDB chunks for individual research paper sections.
Strictly enforces a 1,800-token ceiling using tiktoken (cl100k_base) clamped cleanly
at sentence boundaries.
"""

import json
import logging
import re
import sqlite3
from typing import Any, Dict, List, Optional, Union

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.core.config import DB_PATH
from app.db.models import LiteratureReference, ProjectArtifact
from app.schemas.ieee_paper import IEEESectionSpec
from app.services.context_aggregator import clamp_to_token_budget, count_tokens
from app.services.vector_store import vector_store_service

logger = logging.getLogger(__name__)

MAX_IEEE_SECTION_CONTEXT_TOKENS = 1800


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


def _fetch_diagram_summaries(
    project_id: str,
    db: Union[Session, AsyncSession, None] = None,
) -> List[str]:
    """
    Pulls vision summaries from image ProjectArtifact records.
    """
    summaries: List[str] = []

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
        logger.warning(f"Error fetching diagram summaries for research paper '{project_id}': {exc}")

    return summaries


def _fetch_verified_citations(
    project_id: str,
    db: Union[Session, AsyncSession, None] = None,
) -> List[Dict[str, Any]]:
    """
    Retrieves verified entries from LiteratureReference (literature_cache table).
    """
    papers: List[Dict[str, Any]] = []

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
                    "abstract": r.abstract,
                    "bibtex": r.bibtex,
                })
            return papers
        except Exception as exc:
            logger.warning(f"Error querying literature via Session: {exc}")

    try:
        conn = sqlite3.connect(str(DB_PATH.resolve()))
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT citation_key, title, authors, year, venue, abstract, bibtex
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
                "abstract": row["abstract"],
                "bibtex": row["bibtex"],
            })
        conn.close()
    except Exception as exc:
        logger.warning(f"Error fetching literature citations for research paper '{project_id}': {exc}")

    return papers


def harvest_ieee_context(
    project_id: str,
    spec: IEEESectionSpec,
    db: Union[Session, AsyncSession, None] = None,
    max_tokens: int = MAX_IEEE_SECTION_CONTEXT_TOKENS,
) -> str:
    """
    Harvests, filters, and token-budgets context streams for an individual research paper section:
    1. If spec.requires_citations: Retrieves verified entries from LiteratureReference
       formatted as a key-summary list with \\cite{key}.
    2. If spec.requires_diagram_context: Retrieves vision summaries from ProjectArtifact.
    3. Queries ChromaDB hierarchical chunks using spec.context_query.
    4. Combines streams and clamps strictly under 1,800 tokens at clean sentence boundaries.
    """
    context_sections: List[str] = []

    # 1. Academic Literature Citations & Benchmarks
    if spec.requires_citations:
        papers = _fetch_verified_citations(project_id, db=db)
        if papers:
            lit_lines = ["### Verified Prior Art Benchmarks & Academic Citations:"]
            for p in papers[:6]:  # Top relevant prior art
                cite = p["citation_key"]
                title = p["title"]
                year = p.get("year") or "n.d."
                venue = p.get("venue") or "Academic Venue"
                authors_str = ", ".join(p["authors"][:3]) if p["authors"] else "et al."
                abstract_clean = _clean_truncate(p.get("abstract") or "", max_chars=220)
                lit_lines.append(
                    f"- [\\cite{{{cite}}}] {title} ({year}, {venue}). Authors: {authors_str}. Summary: {abstract_clean}"
                )
            context_sections.append("\n".join(lit_lines))

    # 2. Architectural Diagrams & Visual Grounding
    if spec.requires_diagram_context:
        diagrams = _fetch_diagram_summaries(project_id, db=db)
        if diagrams:
            diag_lines = ["### Verified Architectural Diagram Specifications:"]
            for d in diagrams[:2]:
                diag_lines.append(f"- {d}")
            context_sections.append("\n".join(diag_lines))

    # 3. Hierarchical ChromaDB Vector Chunks
    query_str = spec.context_query or spec.title
    try:
        hierarchical_hits = vector_store_service.query_project_hierarchical(
            project_id=project_id,
            query=query_str,
            initial_recall_k=15,
            final_parent_k=3,
        )
        if hierarchical_hits:
            doc_lines = ["### Harvested Research Artifacts & System Notes:"]
            for hit in hierarchical_hits:
                src_name = hit.get("file_name") or "Project Upload"
                crumb = hit.get("breadcrumb") or "Section"
                txt = hit.get("text", "").strip()
                if txt:
                    clean_txt = _clean_truncate(txt, max_chars=400)
                    doc_lines.append(f"[Source: {src_name} | {crumb}]:\n{clean_txt}")
            context_sections.append("\n\n".join(doc_lines))
    except Exception as exc:
        logger.warning(f"Error querying hierarchical vector chunks for research paper section '{spec.section_id}': {exc}")

    # 3b. Verified Knowledge Graph Relational Facts
    try:
        from app.services.graph_service import ProjectGraphService
        graph_svc = ProjectGraphService(project_id)
        kg_context = graph_svc.query_subgraph_context(query_str)
        if kg_context:
            context_sections.append(f"### Verified Knowledge Graph Facts:\n{kg_context}")
    except Exception as kg_err:
        logger.debug(f"Knowledge graph injection skipped in IEEE context: {kg_err}")

    # Fallback if empty
    if not context_sections:
        combined_text = (
            f"Research Context for {spec.title}:\n"
            f"Focus on rigorous academic methodology, formal mathematical definitions, and empirical validation."
        )
    else:
        combined_text = "\n\n---\n\n".join(context_sections)

    # 4. Strict Sentence-Boundary Clamping via Tiktoken (1,800 tokens)
    clamped_context = clamp_to_token_budget(
        text=combined_text,
        max_tokens=max_tokens,
        encoding_name="cl100k_base",
    ).strip()

    # Guarantee terminating punctuation
    if clamped_context and clamped_context[-1] not in ".!?)\"]|":
        clamped_context += "."

    logger.info(
        f"Harvested research paper context for section '{spec.section_id}': "
        f"{count_tokens(clamped_context)} tokens (budget: {max_tokens})"
    )

    return clamped_context
