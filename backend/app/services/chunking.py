"""
Hierarchical (Parent-Child) & Semantic Chunking Engine.
Optimized for high-speed linear slicing without while-loop stalls.
"""

import re
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class ParentChunk:
    id: str
    artifact_id: str
    file_name: str
    breadcrumb: str
    content: str
    chunk_index: int
    char_length: int = field(init=False)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        self.char_length = len(self.content)


@dataclass
class ChildChunk:
    id: str
    parent_id: str
    artifact_id: str
    file_name: str
    breadcrumb: str
    content: str
    embedded_text: str
    chunk_index: int
    source_type: str = "document"
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class HierarchicalChunkResult:
    parents: List[ParentChunk]
    children: List[ChildChunk]

    @property
    def parent_count(self) -> int:
        return len(self.parents)

    @property
    def child_count(self) -> int:
        return len(self.children)


def split_text_into_paragraphs(text: str) -> List[str]:
    if not text or not text.strip():
        return []
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    raw_paragraphs = re.split(r"\n\s*\n", normalized)
    return [p.strip() for p in raw_paragraphs if p.strip()]


def split_into_sentences(text: str) -> List[str]:
    if not text or not text.strip():
        return []
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    return [s.strip() for s in sentences if s.strip()]


def slice_text_overlapping(
    text: str,
    target_size: int = 1100,
    overlap: int = 150,
) -> List[str]:
    """
    Slices text into overlapping chunks using a deterministic single-pass loop.
    Guaranteed O(N) execution with no while-loop stalls.
    """
    if not text or not text.strip():
        return []

    clean = text.strip()
    if len(clean) <= target_size:
        return [clean]

    sentences = split_into_sentences(clean)
    if not sentences:
        sentences = [clean]

    chunks: List[str] = []
    current_sentences: List[str] = []
    current_len = 0

    for sent in sentences:
        sent_len = len(sent)

        # Handle edge-case: single sentence longer than target size
        if sent_len > target_size:
            if current_sentences:
                chunks.append(" ".join(current_sentences).strip())
                current_sentences = []
                current_len = 0

            # Slice giant sentences by character step
            step = max(100, target_size - overlap)
            for i in range(0, sent_len, step):
                sub = sent[i : i + target_size].strip()
                if sub:
                    chunks.append(sub)
            continue

        add_len = sent_len + (1 if current_sentences else 0)

        if current_len + add_len > target_size and current_sentences:
            chunk_str = " ".join(current_sentences).strip()
            if chunk_str:
                chunks.append(chunk_str)

            # Build overlap strictly bounded by `overlap` character length
            overlap_sentences: List[str] = []
            overlap_accum = 0
            for prev_sent in reversed(current_sentences):
                p_len = len(prev_sent)
                if overlap_accum + p_len + (1 if overlap_sentences else 0) <= overlap:
                    overlap_sentences.insert(0, prev_sent)
                    overlap_accum += p_len + 1
                else:
                    break

            current_sentences = overlap_sentences
            current_len = sum(len(s) for s in current_sentences) + max(0, len(current_sentences) - 1)

        current_sentences.append(sent)
        current_len += sent_len + (1 if len(current_sentences) > 1 else 0)

    if current_sentences:
        tail = " ".join(current_sentences).strip()
        if tail and (not chunks or tail != chunks[-1]):
            chunks.append(tail)

    return chunks


def build_breadcrumb_header(file_name: str, breadcrumb: str) -> str:
    clean_name = file_name.strip() if file_name else "Document"
    clean_crumb = breadcrumb.strip() if breadcrumb else "General"
    return f"[Document: {clean_name} | Section: {clean_crumb}]"


def chunk_section_hierarchical(
    section_title: str,
    breadcrumb: str,
    section_content: str,
    artifact_id: str,
    file_name: str,
    source_type: str = "document",
    parent_target_size: int = 4200,
    child_target_size: int = 1100,
    child_overlap: int = 150,
    start_parent_index: int = 0,
) -> HierarchicalChunkResult:
    content = section_content.strip()
    if not content:
        return HierarchicalChunkResult(parents=[], children=[])

    paragraphs = split_text_into_paragraphs(content)
    if not paragraphs:
        paragraphs = [content]

    parent_texts: List[str] = []
    curr_paras: List[str] = []
    curr_len = 0

    for para in paragraphs:
        p_len = len(para) + 2
        if curr_len + p_len > parent_target_size and curr_paras:
            parent_texts.append("\n\n".join(curr_paras).strip())
            curr_paras = [para]
            curr_len = len(para)
        else:
            curr_paras.append(para)
            curr_len += p_len

    if curr_paras:
        parent_texts.append("\n\n".join(curr_paras).strip())

    parents: List[ParentChunk] = []
    children: List[ChildChunk] = []
    header_prefix = build_breadcrumb_header(file_name, breadcrumb)

    for p_offset, p_text in enumerate(parent_texts):
        p_idx = start_parent_index + p_offset
        parent_id = str(uuid.uuid4())

        parent = ParentChunk(
            id=parent_id,
            artifact_id=artifact_id,
            file_name=file_name,
            breadcrumb=breadcrumb,
            content=p_text,
            chunk_index=p_idx,
            metadata={
                "artifact_id": artifact_id,
                "file_name": file_name,
                "breadcrumb": breadcrumb,
                "section_title": section_title,
                "source_type": source_type,
                "parent_index": p_idx,
            },
        )
        parents.append(parent)

        child_slices = slice_text_overlapping(
            p_text,
            target_size=child_target_size,
            overlap=child_overlap,
        )

        for c_idx, child_slice in enumerate(child_slices):
            child_id = f"{artifact_id}_child_{parent_id[:8]}_{c_idx}"
            embedded_text = f"{header_prefix}\n{child_slice}"

            child_metadata = {
                "artifact_id": str(artifact_id),
                "file_name": str(file_name),
                "parent_id": str(parent_id),
                "source_type": str(source_type),
                "chunk_index": int(c_idx),
                "breadcrumb": str(breadcrumb),
            }

            child = ChildChunk(
                id=child_id,
                parent_id=parent_id,
                artifact_id=artifact_id,
                file_name=file_name,
                breadcrumb=breadcrumb,
                content=child_slice,
                embedded_text=embedded_text,
                chunk_index=c_idx,
                source_type=source_type,
                metadata=child_metadata,
            )
            children.append(child)

    return HierarchicalChunkResult(parents=parents, children=children)


def hierarchical_chunk_document(
    sections: List[Dict[str, Any]],
    artifact_id: str,
    file_name: str,
    source_type: str = "document",
    parent_target_size: int = 4200,
    child_target_size: int = 1100,
    child_overlap: int = 150,
) -> HierarchicalChunkResult:
    all_parents: List[ParentChunk] = []
    all_children: List[ChildChunk] = []

    for section in sections:
        title = section.get("title", "")
        breadcrumb = section.get("breadcrumb", title or "Overview")
        content = section.get("content", "")

        res = chunk_section_hierarchical(
            section_title=title,
            breadcrumb=breadcrumb,
            section_content=content,
            artifact_id=artifact_id,
            file_name=file_name,
            source_type=source_type,
            parent_target_size=parent_target_size,
            child_target_size=child_target_size,
            child_overlap=child_overlap,
            start_parent_index=len(all_parents),
        )

        all_parents.extend(res.parents)
        all_children.extend(res.children)

    return HierarchicalChunkResult(parents=all_parents, children=all_children)


def chunk_text(text: str, chunk_size: int = 600, overlap: int = 100) -> List[str]:
    return slice_text_overlapping(text, target_size=chunk_size, overlap=overlap)
