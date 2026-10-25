"""
Backend services module for Academic & Innovation Copilot Workbench.
"""

from app.services.vector_store import (
    VectorStoreService,
    vector_store_service,
    get_project_collection,
    add_documents,
    query_project,
    delete_project_collection,
    delete_artifact_chunks,
    count_project_chunks,
)

from app.services.document_parser import (
    chunk_text,
    extract_document_text,
    extract_text_from_docx,
    extract_text_from_pdf,
    extract_text_from_plain_text,
    parse_and_chunk_document,
)

from app.services.vision_parser import (
    GeminiVisionProvider,
    OllamaVisionProvider,
    VisionProvider,
    VisionProviderError,
    VisionServiceError,
    analyze_project_diagram,
)

__all__ = [
    # Vector store
    "VectorStoreService",
    "vector_store_service",
    "get_project_collection",
    "add_documents",
    "query_project",
    "delete_project_collection",
    "delete_artifact_chunks",
    "count_project_chunks",
    # Document parser
    "chunk_text",
    "extract_document_text",
    "extract_text_from_docx",
    "extract_text_from_pdf",
    "extract_text_from_plain_text",
    "parse_and_chunk_document",
    # Vision parser
    "analyze_project_diagram",
    "VisionProvider",
    "GeminiVisionProvider",
    "OllamaVisionProvider",
    "VisionServiceError",
    "VisionProviderError",
]
