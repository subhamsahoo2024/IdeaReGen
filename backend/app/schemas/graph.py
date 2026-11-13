"""
Strict Pydantic schemas for Knowledge Graph extraction, relationships,
candidate node governance, and React Flow serialization.
"""
from typing import List, Literal, Optional
from pydantic import BaseModel, Field

EntityCategory = Literal[
    "ProjectIdea",
    "ResearchPaper",
    "Technology",
    "Conversation",
    "Decision",
    "Requirement",
]


class ExtractedEntity(BaseModel):
    label: str = Field(..., description="Concise canonical name, e.g., 'YOLOv8', 'Offline Operation'")
    category: EntityCategory
    reason_or_detail: Optional[str] = Field(
        default=None,
        description="Context or rationale, e.g., 'Selected for mobile edge inference'"
    )


class ExtractedRelation(BaseModel):
    source_label: str
    source_category: EntityCategory
    relation: str = Field(..., description="UPPER_SNAKE_CASE verb, e.g., USES, SOLVES, REQUIRES, MOTIVATED_BY")
    target_label: str
    target_category: EntityCategory


class GraphExtractionPayload(BaseModel):
    entities: List[ExtractedEntity] = Field(default_factory=list)
    relations: List[ExtractedRelation] = Field(default_factory=list)


class ConfirmNodeRequest(BaseModel):
    approved: bool
    updated_label: Optional[str] = None


class TextIngestRequest(BaseModel):
    text: str
    source_type: str = "chat"
    source_name: str = "conversation"
    page_number: Optional[int] = None
    speaker_role: str = "user"

