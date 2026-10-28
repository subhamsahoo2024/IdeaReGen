"""
Pydantic Schemas for Pipeline B (IEEE Research Paper Generator).
"""
from typing import List, Literal, Optional
from pydantic import BaseModel, Field


class IEEESectionSpec(BaseModel):
    """Specification for an individual IEEE paper section."""
    section_id: str = Field(..., description="Unique section identifier e.g. 'abstract', 'intro', 'methodology'")
    title: str = Field(..., description="Full descriptive section title e.g. 'I. Introduction'")
    target_words: int = Field(..., description="Target word count allocated for this section")
    context_query: str = Field(..., description="Semantic search query for section context harvesting")
    requires_citations: bool = Field(default=False, description="Whether this section requires academic citations")
    requires_diagram_context: bool = Field(default=False, description="Whether to include vision summaries from diagram artifacts")
    status: Literal["pending", "drafting", "completed", "failed"] = Field(
        default="pending", description="Current drafting status of this section"
    )


class IEEEConfiguration(BaseModel):
    """Configuration payload for generating an IEEE research paper."""
    project_id: str = Field(..., description="Target project UUID")
    title: Optional[str] = Field(default=None, description="Paper title; defaults to Project title if None")
    target_page_count: int = Field(default=6, ge=2, le=12, description="Target total pages for IEEE 2-column paper (~800 words/page)")
    format: Literal["pdf", "tex", "md", "docx"] = Field(default="pdf", description="Primary output deliverable format")
    author_name: Optional[str] = Field(
        default="Academic & Innovation Copilot Workbench Research Team",
        description="Author or research group name"
    )
    author_affiliation: Optional[str] = Field(
        default="Autonomous Systems and AI Laboratory",
        description="Department or institutional affiliation"
    )
    custom_sections: Optional[List[IEEESectionSpec]] = Field(
        default=None, description="Optional user-customized section outline"
    )
    include_bibtex: bool = Field(default=True, description="Generate companion references.bib file")


class IEEEPlanRequest(BaseModel):
    """Request payload for proposing an initial IEEE paper section outline."""
    target_page_count: int = Field(default=6, ge=2, le=12, description="Target IEEE paper pages")
    title: Optional[str] = Field(default=None, description="Optional custom title")
    author_name: Optional[str] = Field(default=None, description="Optional author name")
    author_affiliation: Optional[str] = Field(default=None, description="Optional affiliation")


class IEEEPlanResponse(BaseModel):
    """Proposed section outline returned for user review and customization."""
    project_id: str
    project_title: str
    target_page_count: int
    total_target_words: int
    sections: List[IEEESectionSpec]


class IEEEGenerationProgress(BaseModel):
    """Real-time progress and completion status of an IEEE paper generation task."""
    doc_id: str
    project_id: str
    status: Literal["planning", "drafting", "stitching", "compiling", "ready", "failed"]
    progress_percent: int = Field(default=0, ge=0, le=100)
    current_section: Optional[str] = None
    completed_sections: List[str] = Field(default_factory=list)
    total_sections: int = 0
    file_path: Optional[str] = None
    tex_path: Optional[str] = None
    bib_path: Optional[str] = None
    error: Optional[str] = None


# Backward compatibility alias
IEEEGenerationStatus = IEEEGenerationProgress
