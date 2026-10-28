"""
Section Planner for Pipeline B (IEEE Research Paper Generator).

Generates structured academic paper section plans and allocates word budgets based
on target page count (~800 words/page in standard two-column IEEEtran format).
"""

import logging
import sqlite3
from typing import Dict, List, Optional

from app.core.config import DB_PATH
from app.schemas.ieee_paper import IEEEConfiguration, IEEESectionSpec

logger = logging.getLogger(__name__)

# Math & Table Guardrails for IEEE Paper Section Drafting
IEEE_DRAFTING_GUARDRAILS = {
    "latex_math": (
        "Standalone equations must be wrapped in $$ ... $$ or \\begin{equation} ... \\end{equation}. "
        "Inline variables must be valid LaTeX ($P_c(t)$, $\\lambda_{\\min}$, $\\mathcal{P} \\subset \\mathbb{R}^2$). "
        "Every opening delimiter must have a matching closing delimiter. "
        "Never output corrupted math tokens like 'beginaligned', 'odot', 'boldsymbol', 'P_{\\_}c', or '\\Box'."
    ),
    "tables": (
        "Prohibit tables inside the Abstract. "
        "For Markdown tables, keep column header names concise (under 25 characters) to prevent PDF rendering overflow. "
        "For LaTeX tables, use standard \\begin{table}[htbp] with clean column specifiers (c, l, or p{width})."
    ),
}

# Standard IEEE Section Registry with two-column paper ratio allocations
# Abstract is allocated a fixed academic abstract budget (~200 words).
# The remaining word budget is distributed across sections I to V.
IEEE_STANDARD_SECTIONS = [
    {
        "section_id": "abstract",
        "title": "Abstract & Index Terms",
        "weight": 0.05,  # ~200-250 words
        "query_suffix": "problem formulation, novel methodology, core quantitative results, and research contributions",
        "requires_citations": False,
        "requires_diagram_context": False,
    },
    {
        "section_id": "introduction",
        "title": "I. Introduction",
        "weight": 0.18,
        "query_suffix": "motivation, technical challenges, limitations of existing solutions, and paper contributions",
        "requires_citations": True,
        "requires_diagram_context": False,
    },
    {
        "section_id": "related_work",
        "title": "II. Related Work & Technology Benchmarking",
        "weight": 0.18,
        "query_suffix": "prior art, baseline methodologies, academic literature, comparative taxonomy, and research gaps",
        "requires_citations": True,
        "requires_diagram_context": False,
    },
    {
        "section_id": "methodology",
        "title": "III. Methodology & System Architecture",
        "weight": 0.34,
        "query_suffix": "system architecture, mathematical formulations, algorithmic workflow, hardware integration, and sensory fusion",
        "requires_citations": True,
        "requires_diagram_context": True,
    },
    {
        "section_id": "evaluation",
        "title": "IV. Experimental Evaluation & Results",
        "weight": 0.18,
        "query_suffix": "experimental testbed, datasets, empirical benchmarks, perception latency, energy efficiency, and error metrics",
        "requires_citations": False,
        "requires_diagram_context": False,
    },
    {
        "section_id": "conclusion",
        "title": "V. Conclusion & Future Directions",
        "weight": 0.07,
        "query_suffix": "concluding remarks, validation summary, open research problems, and future development horizons",
        "requires_citations": False,
        "requires_diagram_context": False,
    },
]


def _get_project_title(project_id: str) -> str:
    """Retrieves project title from SQLite database."""
    target_db = DB_PATH.resolve()
    if not target_db.exists():
        return "Autonomous Research & Engineering Paper"

    try:
        with sqlite3.connect(str(target_db)) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT title FROM projects WHERE id = ?", (project_id,))
            row = cursor.fetchone()
            if row and row["title"]:
                return str(row["title"])
    except Exception as exc:
        logger.warning(f"Could not fetch project title for IEEE paper '{project_id}': {exc}")

    return "Autonomous Research & Engineering Paper"


def get_ieee_section_plan(config: IEEEConfiguration) -> List[IEEESectionSpec]:
    """
    Computes total word budget (config.target_page_count * 800 words) and
    allocates words to each IEEE section according to conference paper standards.
    """
    if config.custom_sections and len(config.custom_sections) > 0:
        logger.info(f"Using {len(config.custom_sections)} custom sections provided for IEEE paper.")
        return config.custom_sections

    pages = max(2, min(config.target_page_count, 12))
    # Standard IEEE conference paper has ~800 words per 2-column page
    total_words = pages * 800

    proj_title = config.title or _get_project_title(config.project_id)

    sections: List[IEEESectionSpec] = []
    accumulated_words = 0

    for i, meta in enumerate(IEEE_STANDARD_SECTIONS):
        is_last = (i == len(IEEE_STANDARD_SECTIONS) - 1)
        if is_last:
            allocated = max(150, total_words - accumulated_words)
        else:
            allocated = int(round(total_words * meta["weight"]))
            # Keep word allocations to neat increments of 10
            allocated = max(150, (allocated // 10) * 10)

        accumulated_words += allocated

        context_query = f"{proj_title}: {meta['query_suffix']}"

        spec = IEEESectionSpec(
            section_id=meta["section_id"],
            title=meta["title"],
            target_words=allocated,
            context_query=context_query,
            requires_citations=meta["requires_citations"],
            requires_diagram_context=meta["requires_diagram_context"],
            status="pending",
        )
        sections.append(spec)

    logger.info(
        f"Generated IEEE section plan for project '{config.project_id}': "
        f"{len(sections)} sections, {total_words} target words across {pages} pages."
    )
    return sections
