"""
Pipeline A: Comprehensive Project Report Generator Entrypoint.

Aggregates planning, context harvesting, sequential drafting, and deliverable compilation.
"""

from app.schemas.report import (
    ChapterSpec,
    ReportConfiguration,
    ReportGenerationStatus,
    ReportPlanRequest,
    ReportPlanResponse,
)
from app.services.report_context import (
    MAX_CHAPTER_CONTEXT_TOKENS,
    harvest_chapter_context,
)
from app.services.report_generator import (
    run_report_pipeline,
)
from app.services.report_planner import (
    STANDARD_CHAPTER_REGISTRY,
    generate_report_plan,
)

__all__ = [
    "ChapterSpec",
    "ReportConfiguration",
    "ReportGenerationStatus",
    "ReportPlanRequest",
    "ReportPlanResponse",
    "STANDARD_CHAPTER_REGISTRY",
    "MAX_CHAPTER_CONTEXT_TOKENS",
    "generate_report_plan",
    "harvest_chapter_context",
    "run_report_pipeline",
]
