"""
Section Planner Agent for Comprehensive Project Report Generation (Pipeline A).

Generates structured chapter outlines and allocates word budgets based on target
page count (~450 words/page) according to standard technical engineering report ratios.
"""

import logging
import sqlite3
from typing import Dict, List, Optional

from app.core.config import DB_PATH
from app.schemas.report import ChapterSpec, ReportConfiguration

logger = logging.getLogger(__name__)

# Math & Table Guardrails for Comprehensive Engineering Report Drafting
REPORT_DRAFTING_GUARDRAILS = {
    "latex_math": (
        "Standalone equations must be wrapped in $$ ... $$ or \\[ ... \\]. "
        "Inline variables must be valid LaTeX ($P_c(t)$, $\\lambda_{\\min}$, $\\mathcal{P} \\subset \\mathbb{R}^2$). "
        "Every opening delimiter must have a matching closing delimiter."
    ),
    "tables": (
        "Prohibit tables inside the Executive Summary. "
        "For Markdown tables, keep column header names concise (under 25 characters) to prevent PDF rendering overflow."
    ),
}

# Standard Chapter Registry with engineering report ratio allocations
STANDARD_CHAPTER_REGISTRY = [
    {
        "chapter_id": "executive_summary",
        "title": "Executive Summary & System Objectives",
        "weight": 0.08,
        "query_suffix": "executive summary, problem formulation, core objectives, and high-level outcomes",
        "include_diagrams": False,
        "include_literature": False,
    },
    {
        "chapter_id": "problem_definition",
        "title": "1. Problem Definition, Constraints & Operational Requirements",
        "weight": 0.14,
        "query_suffix": "problem definition, operational constraints, scope, real-world deployment challenges, and requirements",
        "include_diagrams": False,
        "include_literature": True,
    },
    {
        "chapter_id": "literature_benchmark",
        "title": "2. Literature Review & Technology Benchmarking",
        "weight": 0.16,
        "query_suffix": "prior art, academic literature, related baseline models, state of the art, and comparative novelty matrix",
        "include_diagrams": False,
        "include_literature": True,
    },
    {
        "chapter_id": "system_architecture",
        "title": "3. System Architecture & Detailed Component Design",
        "weight": 0.24,
        "query_suffix": "system architecture, pipeline components, mathematical formulation, hardware setup, and flowchart design",
        "include_diagrams": True,
        "include_literature": False,
    },
    {
        "chapter_id": "implementation_details",
        "title": "4. Implementation Details, Software Stack & Integration",
        "weight": 0.18,
        "query_suffix": "software modules, algorithms, edge computing stack, communication protocols, and pipeline integration",
        "include_diagrams": True,
        "include_literature": False,
    },
    {
        "chapter_id": "evaluation_results",
        "title": "5. Experimental Evaluation, Benchmarks & Empirical Results",
        "weight": 0.12,
        "query_suffix": "datasets, experimental evaluation, latency benchmarks, efficiency, power draw, and comparative metrics",
        "include_diagrams": False,
        "include_literature": False,
    },
    {
        "chapter_id": "retrospective",
        "title": "6. Engineering Retrospective, Hurdles Overcome & Future Directions",
        "weight": 0.08,
        "query_suffix": "engineering hurdles, unexpected bugs, architectural pivots, lessons learned, and future research directions",
        "include_diagrams": False,
        "include_literature": False,
    },
]


def _get_project_title(project_id: str) -> str:
    """Retrieves project title from SQLite database."""
    target_db = DB_PATH.resolve()
    if not target_db.exists():
        return "Autonomous Research & Engineering Project"

    try:
        with sqlite3.connect(str(target_db)) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT title FROM projects WHERE id = ?", (project_id,))
            row = cursor.fetchone()
            if row and row["title"]:
                return str(row["title"])
    except Exception as exc:
        logger.warning(f"Could not fetch project title for '{project_id}': {exc}")

    return "Autonomous Research & Engineering Project"


def generate_report_plan(config: ReportConfiguration) -> List[ChapterSpec]:
    """
    Computes total word budget (config.target_page_count * 450 words) and
    distributes word allocations across chapters according to standard ratios.
    Returns a structured list of ChapterSpec objects.
    """
    # If the user explicitly provided custom chapters, respect that outline
    if config.custom_chapters and len(config.custom_chapters) > 0:
        logger.info(f"Using {len(config.custom_chapters)} custom chapters provided in configuration.")
        return config.custom_chapters

    page_count = max(2, int(config.target_page_count or 10))
    total_words = page_count * 450  # ~450 words per single-column technical report page

    proj_title = config.title or _get_project_title(config.project_id)

    chapters: List[ChapterSpec] = []
    for reg in STANDARD_CHAPTER_REGISTRY:
        allocated_words = max(80, int(total_words * reg["weight"]))
        context_query = f"{proj_title} {reg['query_suffix']}"

        chapters.append(
            ChapterSpec(
                chapter_id=reg["chapter_id"],
                title=reg["title"],
                target_words=allocated_words,
                context_query=context_query,
                include_diagrams=reg["include_diagrams"],
                include_literature=reg["include_literature"],
                status="pending",
            )
        )

    logger.info(
        f"Generated report plan for '{proj_title}': {len(chapters)} chapters, "
        f"total {total_words} words for {page_count} pages."
    )

    return chapters
