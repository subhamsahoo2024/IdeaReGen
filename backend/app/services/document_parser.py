"""
Layout-Aware Document Parsing Engine for Academic & Innovation Copilot Workbench.

Extracts structured text, hierarchical headings, and Markdown-formatted tables from:
- Academic PDFs (via PyMuPDF / fitz, with multi-column layout preservation and pypdf fallback)
- Microsoft Word documents (.docx)
- Markdown (.md) and plain text notes (.txt)

Emits structured DocumentSections with contextual breadcrumbs (e.g., "Section 3: Methodology > 3.2 Evaluation Setup").
"""

import logging
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional, Tuple, Union

import docx

# Optional PyMuPDF import with pypdf fallback
try:
    import pymupdf as fitz
    HAS_PYMUPDF = True
except ImportError:
    try:
        import fitz
        HAS_PYMUPDF = True
    except ImportError:
        fitz = None
        HAS_PYMUPDF = False

import pypdf

from app.services.chunking import (
    ChildChunk,
    HierarchicalChunkResult,
    ParentChunk,
    chunk_text,
    hierarchical_chunk_document,
)

logger = logging.getLogger(__name__)


@dataclass
class DocumentSection:
    """A semantically structured document section bounded by a heading."""
    title: str
    breadcrumb: str
    content: str
    level: int = 1
    page_number: Optional[int] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ParsedDocument:
    """Full extraction result containing raw text, structured sections, and metadata."""
    full_text: str
    sections: List[DocumentSection]
    metadata: Dict[str, Any] = field(default_factory=dict)


def format_table_as_markdown(rows: List[List[Any]]) -> str:
    """
    Converts a matrix of row cells into a valid GitHub-flavored Markdown table.
    """
    if not rows or not any(rows):
        return ""

    # Clean cells
    cleaned_rows: List[List[str]] = []
    max_cols = 0
    for r in rows:
        cleaned_cells = [str(c or "").strip().replace("\n", " ").replace("|", "\\|") for c in r]
        cleaned_rows.append(cleaned_cells)
        if len(cleaned_cells) > max_cols:
            max_cols = len(cleaned_cells)

    if max_cols == 0:
        return ""

    # Normalize row lengths
    for r in cleaned_rows:
        while len(r) < max_cols:
            r.append("")

    headers = cleaned_rows[0]
    # If first row has empty headers, provide default Col 1, Col 2...
    if all(h == "" for h in headers):
        headers = [f"Col {i+1}" for i in range(max_cols)]

    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * max_cols) + " |",
    ]

    for row in cleaned_rows[1:]:
        lines.append("| " + " | ".join(row) + " |")

    return "\n".join(lines)


# ─── PDF Parsing Engine (PyMuPDF with pypdf fallback) ─────────────────────────

def _extract_pdf_with_pymupdf(file_path: Path) -> ParsedDocument:
    """
    Uses PyMuPDF (fitz) to extract text while preserving multi-column reading order,
    extracting tables into Markdown, and building hierarchical breadcrumbs.
    """
    doc = fitz.open(str(file_path))
    sections: List[DocumentSection] = []
    full_text_parts: List[str] = []

    toc = doc.get_toc() if hasattr(doc, "get_toc") else []
    has_native_toc = bool(toc)

    # Active breadcrumb stack: list of (level, title)
    breadcrumb_stack: List[Tuple[int, str]] = []
    current_section_title = "Document Overview"
    current_section_lines: List[str] = []
    current_page = 1

    def _flush_section():
        nonlocal current_section_lines, current_section_title, current_page
        content = "\n".join(current_section_lines).strip()
        if content:
            crumb_path = " > ".join(t for _, t in breadcrumb_stack) if breadcrumb_stack else current_section_title
            sections.append(DocumentSection(
                title=current_section_title,
                breadcrumb=crumb_path,
                content=content,
                level=breadcrumb_stack[-1][0] if breadcrumb_stack else 1,
                page_number=current_page,
            ))
            full_text_parts.append(content)
        current_section_lines = []

    # Stream page-by-page
    for page_num in range(len(doc)):
        page = doc[page_num]
        current_page = page_num + 1

        # Detect tables quickly
        table_rects = []
        page_tables_md: List[str] = []
        if hasattr(page, "find_tables"):
            try:
                tables = page.find_tables()
                for tab in tables:
                    table_rects.append(tab.bbox)
                    rows = tab.extract()
                    md = format_table_as_markdown(rows)
                    if md:
                        page_tables_md.append(md)
            except Exception as tab_exc:
                logger.debug(f"Table detection skipped on page {current_page}: {tab_exc}")

        # Extract text blocks in reading order (sort=True handles multi-column)
        blocks = page.get_text("blocks", sort=True)

        for block in blocks:
            if len(block) < 5:
                continue
            b_type = block[6] if len(block) > 6 else 0
            if b_type != 0:
                continue

            b_rect = fitz.Rect(block[0], block[1], block[2], block[3])
            if any(b_rect.intersects(fitz.Rect(tr)) for tr in table_rects):
                continue

            text = block[4].strip()
            if not text:
                continue

            # Heading heuristics
            is_heading = False
            heading_level = 1

            numbered_match = re.match(r"^(\d+(\.\d+)*)\s+[A-Z][A-Za-z0-9\s:,\-]{2,80}$", text)
            all_caps_match = (text.isupper() and len(text) < 60 and not text.endswith("."))

            if (numbered_match or all_caps_match) and len(text.split("\n")) <= 2:
                is_heading = True
                if numbered_match:
                    depth = len(numbered_match.group(1).split("."))
                    heading_level = min(4, depth)
                else:
                    heading_level = 1

            if is_heading:
                _flush_section()
                current_section_title = text.replace("\n", " ").strip()
                while breadcrumb_stack and breadcrumb_stack[-1][0] >= heading_level:
                    breadcrumb_stack.pop()
                breadcrumb_stack.append((heading_level, current_section_title))
            else:
                current_section_lines.append(text)

        for md_table in page_tables_md:
            current_section_lines.append("\n" + md_table + "\n")

    _flush_section()
    doc.close()

    full_raw = "\n\n".join(full_text_parts).strip()
    return ParsedDocument(
        full_text=full_raw,
        sections=sections,
        metadata={
            "parser": "pymupdf",
            "page_count": len(doc) if hasattr(doc, "__len__") else 0,
            "has_native_toc": has_native_toc,
            "section_count": len(sections),
        },
    )


def _extract_pdf_with_pypdf(file_path: Path) -> ParsedDocument:
    """
    Fallback PDF extractor using pypdf with heading and section heuristics.
    """
    reader = pypdf.PdfReader(str(file_path))
    sections: List[DocumentSection] = []
    full_text_parts: List[str] = []

    breadcrumb_stack: List[Tuple[int, str]] = []
    current_title = "Document Overview"
    current_lines: List[str] = []

    def _flush():
        nonlocal current_lines, current_title
        content = "\n".join(current_lines).strip()
        if content:
            crumb_path = " > ".join(t for _, t in breadcrumb_stack) if breadcrumb_stack else current_title
            sections.append(DocumentSection(
                title=current_title,
                breadcrumb=crumb_path,
                content=content,
                level=breadcrumb_stack[-1][0] if breadcrumb_stack else 1,
            ))
            full_text_parts.append(content)
        current_lines = []

    for page_idx, page in enumerate(reader.pages):
        try:
            page_text = page.extract_text()
            if not page_text or not page_text.strip():
                continue

            paragraphs = page_text.split("\n\n")
            for para in paragraphs:
                lines = [l.strip() for l in para.split("\n") if l.strip()]
                if not lines:
                    continue

                first_line = lines[0]
                # Heading detection pattern
                if (
                    len(first_line) < 80
                    and (re.match(r"^(\d+(\.\d+)*)\s+[A-Z]", first_line) or first_line.isupper())
                    and not first_line.endswith(".")
                ):
                    _flush()
                    current_title = first_line
                    level = 1
                    if "." in first_line[:8]:
                        level = min(4, len(first_line[:8].split(".")) - 1)
                    while breadcrumb_stack and breadcrumb_stack[-1][0] >= level:
                        breadcrumb_stack.pop()
                    breadcrumb_stack.append((level, current_title))
                    current_lines.extend(lines[1:])
                else:
                    current_lines.append(para)

        except Exception as exc:
            logger.warning(f"Error extracting page {page_idx + 1} with pypdf: {exc}")

    _flush()
    full_raw = "\n\n".join(full_text_parts).strip()
    return ParsedDocument(
        full_text=full_raw,
        sections=sections,
        metadata={"parser": "pypdf", "page_count": len(reader.pages)},
    )


def extract_pdf_document(file_path: Union[str, Path]) -> ParsedDocument:
    """
    Main PDF ingestion router. Prefers layout-aware PyMuPDF and falls back to pypdf.
    """
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"PDF file not found: {path}")

    if HAS_PYMUPDF:
        try:
            return _extract_pdf_with_pymupdf(path)
        except Exception as exc:
            logger.warning(f"PyMuPDF layout extraction failed for '{path.name}', falling back to pypdf: {exc}")

    return _extract_pdf_with_pypdf(path)


# ─── Word (.docx) Parsing Engine ──────────────────────────────────────────────

def extract_docx_document(file_path: Union[str, Path]) -> ParsedDocument:
    """
    Extracts text paragraphs, tables, and hierarchical headings from Word documents.
    """
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"DOCX file not found: {path}")

    doc = docx.Document(str(path))
    sections: List[DocumentSection] = []
    full_text_parts: List[str] = []

    breadcrumb_stack: List[Tuple[int, str]] = []
    current_title = "Document Overview"
    current_lines: List[str] = []

    def _flush():
        nonlocal current_lines, current_title
        content = "\n".join(current_lines).strip()
        if content:
            crumb_path = " > ".join(t for _, t in breadcrumb_stack) if breadcrumb_stack else current_title
            sections.append(DocumentSection(
                title=current_title,
                breadcrumb=crumb_path,
                content=content,
                level=breadcrumb_stack[-1][0] if breadcrumb_stack else 1,
            ))
            full_text_parts.append(content)
        current_lines = []

    # Iterate through paragraphs and track Heading styles
    for p in doc.paragraphs:
        text = p.text.strip()
        if not text:
            continue

        style_name = p.style.name if p.style else ""
        is_heading = False
        heading_level = 1

        if style_name.startswith("Heading"):
            is_heading = True
            level_str = style_name.replace("Heading", "").strip()
            if level_str.isdigit():
                heading_level = int(level_str)
        elif style_name.lower() in ("title", "subtitle"):
            is_heading = True
            heading_level = 1

        if is_heading:
            _flush()
            current_title = text
            while breadcrumb_stack and breadcrumb_stack[-1][0] >= heading_level:
                breadcrumb_stack.pop()
            breadcrumb_stack.append((heading_level, current_title))
        else:
            current_lines.append(text)

    # Process tables into Markdown tables
    for table in doc.tables:
        rows_matrix: List[List[str]] = []
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells]
            rows_matrix.append(cells)
        md_table = format_table_as_markdown(rows_matrix)
        if md_table:
            current_lines.append("\n" + md_table + "\n")

    _flush()
    full_raw = "\n\n".join(full_text_parts).strip()
    return ParsedDocument(
        full_text=full_raw,
        sections=sections,
        metadata={"parser": "python-docx", "section_count": len(sections)},
    )


# ─── Markdown & Plain Text Parsing Engine ─────────────────────────────────────

def extract_markdown_document(file_path: Union[str, Path]) -> ParsedDocument:
    """
    Parses Markdown and text notes, extracting header hierarchies (# Heading 1).
    """
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"File not found: {path}")

    try:
        raw_content = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raw_content = path.read_text(encoding="latin-1", errors="replace")

    lines = raw_content.split("\n")
    sections: List[DocumentSection] = []
    full_text_parts: List[str] = []

    breadcrumb_stack: List[Tuple[int, str]] = []
    current_title = "Document Overview"
    current_lines: List[str] = []

    def _flush():
        nonlocal current_lines, current_title
        content = "\n".join(current_lines).strip()
        if content:
            crumb_path = " > ".join(t for _, t in breadcrumb_stack) if breadcrumb_stack else current_title
            sections.append(DocumentSection(
                title=current_title,
                breadcrumb=crumb_path,
                content=content,
                level=breadcrumb_stack[-1][0] if breadcrumb_stack else 1,
            ))
            full_text_parts.append(content)
        current_lines = []

    for line in lines:
        stripped = line.strip()
        header_match = re.match(r"^(#{1,6})\s+(.+)$", stripped)

        if header_match:
            _flush()
            hashes = header_match.group(1)
            heading_level = len(hashes)
            current_title = header_match.group(2).strip()

            while breadcrumb_stack and breadcrumb_stack[-1][0] >= heading_level:
                breadcrumb_stack.pop()
            breadcrumb_stack.append((heading_level, current_title))
        else:
            current_lines.append(line)

    _flush()
    full_raw = "\n\n".join(full_text_parts).strip()
    return ParsedDocument(
        full_text=full_raw,
        sections=sections,
        metadata={"parser": "markdown", "section_count": len(sections)},
    )


# ─── Unified Parsing & Ingestion Router ───────────────────────────────────────

def parse_structured_document(file_path: Union[str, Path]) -> ParsedDocument:
    """
    Routes document parsing based on file format.
    Supports .pdf, .docx, .md, .txt, .py, .json, .csv.
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Document file does not exist: {file_path}")

    ext = path.suffix.lower()

    if ext == ".pdf":
        return extract_pdf_document(path)
    elif ext in (".docx", ".doc"):
        return extract_docx_document(path)
    elif ext in (".md", ".markdown", ".txt", ".py", ".json", ".csv", ".tex", ".log"):
        return extract_markdown_document(path)
    else:
        # Fallback to plain text read
        return extract_markdown_document(path)


def extract_document_text(file_path: Union[str, Path]) -> str:
    """
    Extracts the complete raw text from a document.
    Preserves backwards compatibility with existing workspace endpoints.
    """
    parsed = parse_structured_document(file_path)
    return parsed.full_text


def parse_and_chunk_hierarchical(
    file_path: Union[str, Path],
    artifact_id: str,
    file_name: str,
    source_type: str = "document",
) -> Tuple[str, HierarchicalChunkResult]:
    """
    Performs full layout-aware extraction followed by two-tier Parent-Child chunking.

    Returns:
        tuple[str, HierarchicalChunkResult]:
            - full_raw_text: Complete extracted text from the document.
            - chunk_result: HierarchicalChunkResult containing ParentChunks and ChildChunks.
    """
    parsed = parse_structured_document(file_path)

    # Convert sections to dict format for chunking engine
    section_dicts = [
        {
            "title": sec.title,
            "breadcrumb": sec.breadcrumb,
            "content": sec.content,
        }
        for sec in parsed.sections
    ]

    # If no sections were identified, treat full document as one section
    if not section_dicts:
        section_dicts = [{
            "title": "Document Overview",
            "breadcrumb": "Overview",
            "content": parsed.full_text,
        }]

    chunk_result = hierarchical_chunk_document(
        sections=section_dicts,
        artifact_id=artifact_id,
        file_name=file_name,
        source_type=source_type,
    )

    logger.info(
        f"Parsed and chunked '{file_name}': {len(parsed.sections)} sections -> "
        f"{chunk_result.parent_count} parent chunks, {chunk_result.child_count} child chunks."
    )

    return parsed.full_text, chunk_result


def parse_and_chunk_document(
    file_path: Union[str, Path],
    artifact_id: str,
    file_name: str,
    chunk_size: int = 600,
    overlap: int = 100,
) -> Tuple[str, List[Dict[str, Any]]]:
    """
    Backwards-compatible legacy signature that returns flat chunks with metadata.
    """
    full_text, hierarchical_res = parse_and_chunk_hierarchical(
        file_path=file_path,
        artifact_id=artifact_id,
        file_name=file_name,
    )

    flat_chunks: List[Dict[str, Any]] = []
    for c in hierarchical_res.children:
        flat_chunks.append({
            "text": c.embedded_text,
            "artifact_id": c.artifact_id,
            "file_name": c.file_name,
            "chunk_index": c.chunk_index,
            "source_type": c.source_type,
            "metadata": c.metadata,
        })

    return full_text, flat_chunks


def extract_text_from_pdf(file_path: Union[str, Path]) -> str:
    """Legacy helper: extracts raw text from PDF."""
    return extract_pdf_document(file_path).full_text


def extract_text_from_docx(file_path: Union[str, Path]) -> str:
    """Legacy helper: extracts raw text from DOCX."""
    return extract_docx_document(file_path).full_text


def extract_text_from_plain_text(file_path: Union[str, Path]) -> str:
    """Legacy helper: extracts raw text from text or markdown file."""
    return extract_markdown_document(file_path).full_text

