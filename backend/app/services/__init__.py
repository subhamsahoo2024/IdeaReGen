"""
Backend services module for IdeaReGen - Ideate, Research, Generate.
"""

from app.services.vector_store import (
    VectorStoreService,
    vector_store_service,
    get_project_collection,
    add_documents,
    add_hierarchical_documents,
    query_project,
    query_project_hierarchical,
    delete_project_collection,
    delete_artifact_chunks,
    count_project_chunks,
    save_parent_chunks,
    get_parent_chunk,
)

from app.services.chunking import (
    ChildChunk,
    HierarchicalChunkResult,
    ParentChunk,
    chunk_text,
    hierarchical_chunk_document,
)

from app.services.document_parser import (
    DocumentSection,
    ParsedDocument,
    extract_document_text,
    extract_text_from_docx,
    extract_text_from_pdf,
    extract_text_from_plain_text,
    parse_and_chunk_document,
    parse_and_chunk_hierarchical,
    parse_structured_document,
)

from app.services.vision_parser import (
    GeminiVisionProvider,
    OllamaVisionProvider,
    VisionProvider,
    VisionProviderError,
    VisionServiceError,
    analyze_project_diagram,
)

from app.services.vision_service import (
    VisionServiceException,
    analyze_diagram,
)

from app.services.academic_search import (
    search_arxiv,
    search_semantic_scholar,
    save_references,
    get_cached_references,
    search_and_cache_literature,
    init_literature_cache,
    generate_bibtex_entry,
    async_search_arxiv,
    async_search_semantic_scholar,
    async_save_references,
    async_get_cached_references,
    async_search_and_cache_literature,
)

from app.services.context_aggregator import (
    ContextAggregator,
    context_aggregator,
    extract_project_evolution,
    get_diagram_contexts,
    get_project_literature,
    build_section_context,
    count_tokens,
    clamp_to_token_budget,
    async_extract_project_evolution,
    async_get_diagram_contexts,
    async_get_project_literature,
    async_build_section_context,
)

__all__ = [
    # Vector store
    "VectorStoreService",
    "vector_store_service",
    "get_project_collection",
    "add_documents",
    "add_hierarchical_documents",
    "query_project",
    "query_project_hierarchical",
    "delete_project_collection",
    "delete_artifact_chunks",
    "count_project_chunks",
    "save_parent_chunks",
    "get_parent_chunk",
    # Chunking
    "ParentChunk",
    "ChildChunk",
    "HierarchicalChunkResult",
    "chunk_text",
    "hierarchical_chunk_document",
    # Document parser
    "DocumentSection",
    "ParsedDocument",
    "extract_document_text",
    "extract_text_from_docx",
    "extract_text_from_pdf",
    "extract_text_from_plain_text",
    "parse_and_chunk_document",
    "parse_and_chunk_hierarchical",
    "parse_structured_document",
    # Vision parser
    "analyze_project_diagram",
    "analyze_diagram",
    "VisionServiceException",
    "VisionProvider",
    "GeminiVisionProvider",
    "OllamaVisionProvider",
    "VisionServiceError",
    "VisionProviderError",
    # Academic Search & Literature Cache
    "search_arxiv",
    "search_semantic_scholar",
    "save_references",
    "get_cached_references",
    "search_and_cache_literature",
    "init_literature_cache",
    "generate_bibtex_entry",
    "async_search_arxiv",
    "async_search_semantic_scholar",
    "async_save_references",
    "async_get_cached_references",
    "async_search_and_cache_literature",
    # Context Aggregator
    "ContextAggregator",
    "context_aggregator",
    "extract_project_evolution",
    "get_diagram_contexts",
    "get_project_literature",
    "build_section_context",
    "count_tokens",
    "clamp_to_token_budget",
    "async_extract_project_evolution",
    "async_get_diagram_contexts",
    "async_get_project_literature",
    "async_build_section_context",
]


