"""
Document Parser Service for Academic & Innovation Copilot Workbench.

Extracts text from academic PDFs, DOCX reports, and plain text notes/markdown files,
and segments them into semantically coherent overlapping chunks for vector search.
"""

import logging
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Tuple, Union

import docx
import pypdf

logger = logging.getLogger(__name__)


def extract_text_from_pdf(file_path: Union[str, Path]) -> str:
    """
    Extracts text page-by-page from a PDF using pypdf.
    Gracefully handles scanned, unreadable, or encrypted pages.
    """
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"PDF file not found: {path}")

    page_texts: List[str] = []
    try:
        reader = pypdf.PdfReader(str(path))
        for idx, page in enumerate(reader.pages):
            try:
                page_text = page.extract_text()
                if page_text and page_text.strip():
                    page_texts.append(page_text.strip())
                else:
                    logger.debug(f"Page {idx + 1} of '{path.name}' has no extractable text.")
            except Exception as page_exc:
                logger.warning(
                    f"Could not extract text from page {idx + 1} of '{path.name}': {page_exc}"
                )
    except Exception as exc:
        logger.error(f"Error reading PDF '{path.name}': {exc}")
        raise ValueError(f"Failed to read PDF document: {exc}") from exc

    return "\n\n".join(page_texts)


def extract_text_from_docx(file_path: Union[str, Path]) -> str:
    """
    Extracts text paragraphs and table rows from a Microsoft Word (.docx) document.
    """
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"DOCX file not found: {path}")

    elements: List[str] = []
    try:
        doc = docx.Document(str(path))

        # 1. Paragraphs
        for p in doc.paragraphs:
            text = p.text.strip()
            if text:
                elements.append(text)

        # 2. Tables (represented as pipe-separated rows)
        for table in doc.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells if c.text.strip()]
                if cells:
                    elements.append(" | ".join(cells))
    except Exception as exc:
        logger.error(f"Error reading DOCX '{path.name}': {exc}")
        raise ValueError(f"Failed to read DOCX document: {exc}") from exc

    return "\n\n".join(elements)


def extract_text_from_plain_text(file_path: Union[str, Path]) -> str:
    """
    Reads text files (.txt, .md, etc.) using UTF-8 decoding with fallback to latin-1.
    """
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"Text file not found: {path}")

    try:
        return path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, LookupError):
        logger.debug(f"UTF-8 decode failed for '{path.name}', falling back to latin-1.")
        try:
            return path.read_text(encoding="latin-1")
        except Exception:
            # Last-resort fallback with character replacement
            return path.read_text(encoding="utf-8", errors="replace")


def extract_document_text(file_path: Union[str, Path]) -> str:
    """
    Routes document parsing based on file extension.
    Supported: .pdf, .docx, .txt, .md, .markdown.
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Document file does not exist: {file_path}")

    ext = path.suffix.lower()

    if ext == ".pdf":
        return extract_text_from_pdf(path)
    elif ext in (".docx", ".doc"):
        return extract_text_from_docx(path)
    elif ext in (".txt", ".md", ".markdown", ".rst", ".tex", ".json", ".csv"):
        return extract_text_from_plain_text(path)
    else:
        # Attempt plain text read as fallback
        try:
            return extract_text_from_plain_text(path)
        except Exception as exc:
            raise ValueError(
                f"Unsupported document format: '{ext}' for file '{path.name}'"
            ) from exc


def chunk_text(
    text: str,
    chunk_size: int = 600,
    overlap: int = 100,
) -> List[str]:
    """
    Recursively splits text into semantically coherent overlapping chunks.

    Splits progressively on:
      1. Paragraph breaks (\\n\\n)
      2. Single line breaks (\\n)
      3. Sentence boundaries (after . ! ?)
      4. Whitespace (words)
      5. Fallback character slices for individual oversized words

    Preserves semantic coherence (words are never sliced in half unless an
    individual unbroken token exceeds chunk_size). Filters out empty or
    whitespace-only chunks.
    """
    if not text or not isinstance(text, str) or not text.strip():
        return []

    chunk_size = max(1, chunk_size)
    overlap = max(0, min(overlap, chunk_size - 1))

    clean_text = text.strip()
    if len(clean_text) <= chunk_size:
        return [clean_text]

    def _split_into_units(content: str, max_size: int) -> List[str]:
        content = content.strip()
        if not content:
            return []
        if len(content) <= max_size:
            return [content]

        # 1. Paragraph breaks
        paragraphs = [p.strip() for p in content.split("\n\n") if p.strip()]
        if len(paragraphs) > 1:
            units: List[str] = []
            for p in paragraphs:
                units.extend(_split_into_units(p, max_size))
            return units

        # 2. Line breaks
        lines = [l.strip() for l in content.split("\n") if l.strip()]
        if len(lines) > 1:
            units = []
            for l in lines:
                units.extend(_split_into_units(l, max_size))
            return units

        # 3. Sentence boundaries (. ! ?)
        sentences = [
            s.strip() for s in re.split(r"(?<=[.?!])\s+", content) if s.strip()
        ]
        if len(sentences) > 1:
            units = []
            for s in sentences:
                units.extend(_split_into_units(s, max_size))
            return units

        # 4. Whitespace (words)
        words = [w.strip() for w in content.split(" ") if w.strip()]
        if len(words) > 1:
            units = []
            curr_words: List[str] = []
            curr_len = 0
            for w in words:
                add_len = len(w) + (1 if curr_words else 0)
                if curr_len + add_len > max_size and curr_words:
                    units.append(" ".join(curr_words))
                    curr_words = [w]
                    curr_len = len(w)
                else:
                    curr_words.append(w)
                    curr_len += add_len
            if curr_words:
                units.append(" ".join(curr_words))
            return units

        # 5. Fallback for single oversized unbroken string
        return [content[i : i + max_size] for i in range(0, len(content), max_size)]

    units = _split_into_units(clean_text, chunk_size)
    if not units:
        return []

    chunks: List[str] = []
    start_idx = 0
    n = len(units)

    while start_idx < n:
        curr_units: List[str] = []
        curr_len = 0
        end_idx = start_idx

        # Accumulate units up to chunk_size
        while end_idx < n:
            unit = units[end_idx]
            add_len = len(unit) + (1 if curr_units else 0)
            if curr_len + add_len > chunk_size and curr_units:
                break
            curr_units.append(unit)
            curr_len += add_len
            end_idx += 1

        chunk_str = " ".join(curr_units).strip()
        if chunk_str:
            chunks.append(chunk_str)

        if end_idx >= n:
            break

        # Calculate overlap step-back
        next_start = end_idx
        if overlap > 0 and end_idx - 1 > start_idx:
            overlap_accum = 0
            for i in range(end_idx - 1, start_idx, -1):
                cand_len = len(units[i]) + (1 if overlap_accum > 0 else 0)
                if overlap_accum + cand_len <= overlap or i == end_idx - 1:
                    overlap_accum += cand_len
                    next_start = i
                else:
                    break

        # Guarantee forward progress
        if next_start <= start_idx:
            next_start = start_idx + 1

        start_idx = next_start

    return chunks


def parse_and_chunk_document(
    file_path: Union[str, Path],
    artifact_id: str,
    file_name: str,
    chunk_size: int = 600,
    overlap: int = 100,
) -> Tuple[str, List[Dict[str, Any]]]:
    """
    Parses a user-uploaded academic document and chunks it with metadata.

    Args:
        file_path: Disk path to the document file.
        artifact_id: UUID of the artifact DB record.
        file_name: Original file name.
        chunk_size: Target maximum chunk size in characters (default 600).
        overlap: Character overlap between consecutive chunks (default 100).

    Returns:
        tuple[str, list[dict]]:
            - full_raw_text: Complete extracted text from the document.
            - chunks: List of chunk dictionaries containing text and metadata:
                [
                    {
                        "text": chunk_str,
                        "artifact_id": artifact_id,
                        "file_name": file_name,
                        "chunk_index": i,
                        "source_type": "document",
                        "metadata": {
                            "artifact_id": artifact_id,
                            "file_name": file_name,
                            "chunk_index": i,
                            "source_type": "document",
                        }
                    },
                    ...
                ]
    """
    full_text = extract_document_text(file_path)
    text_chunks = chunk_text(full_text, chunk_size=chunk_size, overlap=overlap)

    chunks: List[Dict[str, Any]] = []
    for i, chunk in enumerate(text_chunks):
        metadata = {
            "artifact_id": str(artifact_id),
            "file_name": str(file_name),
            "chunk_index": i,
            "source_type": "document",
        }
        chunks.append({
            "text": chunk,
            "artifact_id": str(artifact_id),
            "file_name": str(file_name),
            "chunk_index": i,
            "source_type": "document",
            "metadata": metadata,
        })

    logger.info(
        f"Parsed '{file_name}' ({len(full_text)} chars) into {len(chunks)} chunks "
        f"for artifact '{artifact_id}'."
    )
    return full_text, chunks
