"""
Pydantic Schemas for Pipeline A (Comprehensive Project Report Generator).
"""
from typing import List, Literal, Optional
from pydantic import BaseModel, Field


class ChapterSpec(BaseModel):
    """Specification for an individual report chapter."""
    chapter_id: str = Field(..., description="Unique chapter identifier e.g. 'intro', 'architecture'")
    title: str = Field(..., description="Full descriptive chapter title")
    target_words: int = Field(..., description="Target word count allocated for this chapter")
    context_query: str = Field(..., description="Semantic search query for chapter context harvesting")
    include_diagrams: bool = Field(default=False, description="Whether to include vision summaries from diagram artifacts")
    include_literature: bool = Field(default=False, description="Whether to include accepted literature benchmark references")
    status: Literal["pending", "drafting", "completed", "failed"] = Field(
        default="pending", description="Current drafting status of this chapter"
    )


class ReportConfiguration(BaseModel):
    """Configuration payload for generating a comprehensive technical report."""
    project_id: str = Field(..., description="Target project UUID")
    title: Optional[str] = Field(default=None, description="Report title; defaults to Project title if None")
    target_page_count: int = Field(default=10, ge=2, le=50, description="Target total pages (~450 words/page)")
    format: Literal["pdf", "docx", "tex", "md"] = Field(default="md", description="Output deliverable format")
    custom_chapters: Optional[List[ChapterSpec]] = Field(
        default=None, description="Optional user-customized chapter outline"
    )
    include_executive_summary: bool = Field(default=True, description="Prepend formal executive summary")
    include_table_of_contents: bool = Field(default=True, description="Prepend structured table of contents")


class ReportPlanRequest(BaseModel):
    """Request payload for proposing an initial report chapter outline."""
    target_page_count: int = Field(default=10, ge=2, le=50, description="Target report pages")
    title: Optional[str] = Field(default=None, description="Optional custom title")


class ReportPlanResponse(BaseModel):
    """Proposed chapter outline returned for user review and customization."""
    project_id: str
    project_title: str
    target_page_count: int
    total_target_words: int
    chapters: List[ChapterSpec]


class ReportGenerationStatus(BaseModel):
    """Real-time progress and completion status of a report generation task."""
    doc_id: str
    project_id: str
    status: Literal["planning", "drafting", "stitching", "ready", "failed"]
    progress_percent: int = Field(default=0, ge=0, le=100)
    current_chapter: Optional[str] = None
    completed_chapters: List[str] = Field(default_factory=list)
    total_chapters: int = 0
    file_path: Optional[str] = None
    error: Optional[str] = None
