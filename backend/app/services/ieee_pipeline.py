"""
Pipeline B: IEEE Research Paper Generator Facade.

Provides high-level programmatic entrypoints for:
- get_ieee_section_plan: Section breakdown and word distribution.
- harvest_ieee_context: 1,800-token clamped context with citations and diagrams.
- run_ieee_pipeline: End-to-end IEEE research paper generation and compilation.
"""

from typing import Any, Callable, Dict, List, Optional, Union
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.schemas.ieee_paper import (
    IEEEConfiguration,
    IEEEGenerationProgress,
    IEEEPlanResponse,
    IEEESectionSpec,
)
from app.services.ieee_context import (
    MAX_IEEE_SECTION_CONTEXT_TOKENS,
    harvest_ieee_context,
)
from app.services.ieee_generator import run_ieee_pipeline
from app.services.ieee_planner import (
    _get_project_title,
    get_ieee_section_plan,
)

__all__ = [
    "MAX_IEEE_SECTION_CONTEXT_TOKENS",
    "IEEEConfiguration",
    "IEEESectionSpec",
    "IEEEGenerationProgress",
    "IEEEPlanResponse",
    "get_ieee_section_plan",
    "harvest_ieee_context",
    "run_ieee_pipeline",
    "_get_project_title",
]
