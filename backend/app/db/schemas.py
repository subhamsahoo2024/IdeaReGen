import json
from datetime import datetime
from typing import List, Optional, Literal, Union
from pydantic import BaseModel, Field, field_validator



# ─── Project Schemas ──────────────────────────────────────────────────────────

class ProjectCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=255, description="Project title")
    description: Optional[str] = Field(None, description="Optional project description or domain scope")
    target_type: Literal["report", "ieee"] = Field("report", description="Target deliverable format ('report' for Project Report or 'ieee' for Research Paper)")


class ProjectUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = None
    target_type: Optional[Literal["report", "ieee"]] = None
    status: Optional[Literal["active", "archived"]] = None


class ProjectResponse(BaseModel):
    id: str
    title: str
    description: Optional[str] = None
    target_type: str
    created_at: datetime
    status: str
    artifact_count: int = 0
    document_count: int = 0

    class Config:
        from_attributes = True


# ─── Artifact Schemas ─────────────────────────────────────────────────────────

class ArtifactResponse(BaseModel):
    id: str
    project_id: str
    file_name: str
    file_type: str
    file_path: str
    file_size: str
    uploaded_at: datetime
    status: str = "indexing"
    summary: Optional[str] = None

    class Config:
        from_attributes = True


class ArtifactPreviewResponse(ArtifactResponse):
    file_url: str
    content: Optional[str] = None



# ─── Chat Message Schemas ────────────────────────────────────────────────────

class ChatMessageCreate(BaseModel):
    role: Literal["user", "assistant"] = Field(..., description="Message author role")
    content: str = Field(..., min_length=1, description="Message text content")
    attached_files: Optional[List[str]] = Field(default_factory=list, description="List of referenced file names")


class ChatStreamRequest(BaseModel):
    content: Optional[str] = Field(None, description="Message text content")
    message: Optional[str] = Field(None, description="Alternative field for message text content")
    role: Optional[Literal["user", "assistant"]] = Field("user", description="Message author role")
    attached_files: Optional[List[str]] = Field(default_factory=list, description="List of referenced file names")


class ChatMessageResponse(BaseModel):
    id: int
    project_id: str
    role: str
    content: str
    attached_files: List[str] = Field(default_factory=list)
    timestamp: datetime

    @field_validator("attached_files", mode="before")
    @classmethod
    def parse_attached_files(cls, v):
        if isinstance(v, str):
            try:
                return json.loads(v)
            except Exception:
                return []
        elif isinstance(v, list):
            return v
        return []

    class Config:
        from_attributes = True


# ─── Document Generation Schemas ─────────────────────────────────────────────

class GenerateDocRequest(BaseModel):
    doc_type: Literal["report", "ieee"] = Field("report", description="Target document format ('report' for Project Report or 'ieee' for Research Paper)")
    format: Literal["pdf", "docx", "tex", "md"] = Field("pdf", description="File extension / format")
    page_count: int = Field(default=6, ge=1, le=50, description="Estimated target page count")
    title: Optional[str] = Field(None, description="Optional custom document title")


class GeneratedDocResponse(BaseModel):
    id: str
    project_id: str
    title: str
    doc_type: str
    format: str
    page_count: int
    file_path: str
    status: str = "ready"
    created_at: datetime

    class Config:
        from_attributes = True


class DocStatusResponse(BaseModel):
    document_id: str
    status: str  # 'generating' | 'ready' | 'failed'
    current_section: Optional[str] = None
    progress_percent: int = 0
    error: Optional[str] = None


# ─── Project Detail (Aggregated) ─────────────────────────────────────────────

class ProjectDetailResponse(ProjectResponse):
    artifacts: List[ArtifactResponse] = Field(default_factory=list)
    messages: List[ChatMessageResponse] = Field(default_factory=list)
    documents: List[GeneratedDocResponse] = Field(default_factory=list)


# ─── Literature Cache Schemas ────────────────────────────────────────────────

class LiteratureReferenceResponse(BaseModel):
    id: str
    project_id: str
    citation_key: Optional[str] = None
    title: str
    authors: List[str] = Field(default_factory=list)
    year: Optional[int] = None
    venue: Optional[str] = "arXiv"
    abstract: Optional[str] = None
    url: Optional[str] = None
    doi: Optional[str] = None
    bibtex: Optional[str] = None
    relevance_score: Optional[float] = 0.0
    category: Optional[str] = "methodology"
    source: str = "unknown"
    created_at: Optional[Union[datetime, str]] = None

    @field_validator("authors", mode="before")
    @classmethod
    def parse_authors(cls, v):
        if isinstance(v, str):
            try:
                parsed = json.loads(v)
                if isinstance(parsed, list):
                    return parsed
            except Exception:
                return [a.strip() for a in v.split(",") if a.strip()]
        elif isinstance(v, list):
            return v
        return []

    class Config:
        from_attributes = True



class LiteratureSearchRequest(BaseModel):
    query: str = Field(..., min_length=1, description="Academic search query or topic keywords")
    max_results: int = Field(default=5, ge=1, le=25, description="Maximum results per academic database")
    sources: Optional[List[Literal["arxiv", "semantic_scholar"]]] = Field(
        default=["arxiv", "semantic_scholar"],
        description="Academic sources to query",
    )

