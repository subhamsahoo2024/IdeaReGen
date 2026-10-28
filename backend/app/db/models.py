import uuid
from datetime import datetime, timezone
from typing import Any, List, Optional

from sqlalchemy import (
    String,
    Text,
    Integer,
    Float,
    DateTime,
    ForeignKey,
    Index,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def generate_uuid() -> str:
    return str(uuid.uuid4())


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    target_type: Mapped[str] = mapped_column(String(20), nullable=False, default="report")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active")

    # Cascading relationships
    messages: Mapped[List["ChatMessage"]] = relationship(
        "ChatMessage",
        back_populates="project",
        cascade="all, delete-orphan",
        order_by="ChatMessage.timestamp.asc()",
    )
    artifacts: Mapped[List["ProjectArtifact"]] = relationship(
        "ProjectArtifact",
        back_populates="project",
        cascade="all, delete-orphan",
        order_by="ProjectArtifact.uploaded_at.desc()",
    )
    documents: Mapped[List["GeneratedDocument"]] = relationship(
        "GeneratedDocument",
        back_populates="project",
        cascade="all, delete-orphan",
        order_by="GeneratedDocument.created_at.desc()",
    )
    references: Mapped[List["LiteratureReference"]] = relationship(
        "LiteratureReference",
        back_populates="project",
        cascade="all, delete-orphan",
        order_by="LiteratureReference.relevance_score.desc(), LiteratureReference.created_at.desc()",
    )



class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)  # 'user' | 'assistant'
    content: Mapped[str] = mapped_column(Text, nullable=False)
    attached_files: Mapped[str] = mapped_column(Text, nullable=False, default="[]")  # JSON list
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    project: Mapped["Project"] = relationship("Project", back_populates="messages")


class ProjectArtifact(Base):
    __tablename__ = "project_artifacts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_type: Mapped[str] = mapped_column(String(20), nullable=False)  # 'pdf'|'docx'|'image'|'note'
    file_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    file_size: Mapped[str] = mapped_column(String(50), nullable=False)  # e.g., "1.2 MB"
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="indexing")  # 'indexing' | 'ready' | 'failed'
    summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    project: Mapped["Project"] = relationship("Project", back_populates="artifacts")


class GeneratedDocument(Base):
    __tablename__ = "generated_documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    doc_type: Mapped[str] = mapped_column(String(20), nullable=False)  # 'report' | 'ieee'
    format: Mapped[str] = mapped_column(String(10), nullable=False)  # 'pdf' | 'docx' | 'tex' | 'md'
    page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    file_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="generating")  # 'generating' | 'ready' | 'failed'
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    project: Mapped["Project"] = relationship("Project", back_populates="documents")


class LiteratureReference(Base):
    __tablename__ = "literature_cache"
    __table_args__ = (
        Index("idx_lit_project_title", "project_id", "title"),
        Index("idx_lit_project_citekey", "project_id", "citation_key"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    project_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    citation_key: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False, index=True)
    authors: Mapped[str] = mapped_column(Text, nullable=False, default="[]")  # JSON string of author names
    year: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    venue: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, default="arXiv")
    abstract: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    doi: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    url: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    bibtex: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    relevance_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True, default=0.0)
    category: Mapped[Optional[str]] = mapped_column(String(50), nullable=True, default="methodology")  # 'baseline' | 'methodology' | 'tangential'
    source: Mapped[str] = mapped_column(String(50), nullable=False, default="unknown")  # 'arxiv' | 'semantic_scholar'
    raw_data: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # Full JSON payload
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    project: Mapped["Project"] = relationship("Project", back_populates="references")

    def __getitem__(self, key: str) -> Any:
        return getattr(self, key)

    def __contains__(self, key: str) -> bool:
        return hasattr(self, key)

    def get(self, key: str, default: Any = None) -> Any:
        return getattr(self, key, default)


# Backwards compatibility alias
LiteratureCache = LiteratureReference

