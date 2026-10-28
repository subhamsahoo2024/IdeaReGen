"""
Vector Storage & Hierarchical Retrieval Service.

Implements:
1. Isolated ChromaDB collections per project using sentence-transformers (all-MiniLM-L6-v2) on CPU.
2. Memory-Safe Batching: Ingests child search vectors in batches of 64/128 to prevent CPU/RAM spikes.
3. Persistent Parent Document Store: High-speed, thread-safe SQLite key-value store for parent chunks.
4. Two-Stage Retrieval with FlashRank:
   - Stage 1: Broad vector recall (top 15 child chunks).
   - Stage 2: Ultra-lightweight CPU re-ranking via FlashRank (ms-marco-TinyBERT-L-2-v2).
   - Stage 3: Parent expansion & deduplication for complete, contiguous LLM context.
"""

import json
import logging
import os
import re
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

# Suppress HuggingFace symlink/unauthenticated warnings on Windows and prevent tokenizer deadlocks
import app.core.warnings_filter  # noqa: F401
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("HF_HUB_VERBOSITY", "error")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

import chromadb
from chromadb.api.models.Collection import Collection
from chromadb.utils import embedding_functions

from app.core.config import CHROMA_DIR
from app.services.chunking import ChildChunk, HierarchicalChunkResult, ParentChunk

logger = logging.getLogger(__name__)

# Model configuration: lightweight 384-dim CPU-friendly embedding model
EMBEDDING_MODEL_NAME = "all-MiniLM-L6-v2"
BATCH_SIZE = 64

# Module-level singletons to prevent redundant re-instantiation and model loading
_persistent_client: Optional[chromadb.PersistentClient] = None
_embedding_function: Optional[embedding_functions.SentenceTransformerEmbeddingFunction] = None
_flashrank_ranker: Optional[Any] = None
_flashrank_initialized = False

# Path to parent chunks store SQLite database
PARENT_STORE_DB = CHROMA_DIR / "parent_chunks.db"


# ─── Parent Document Store (SQLite) ──────────────────────────────────────────

def _init_parent_store() -> None:
    """Initializes the SQLite table and indexes for persistent parent chunk storage."""
    CHROMA_DIR.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(PARENT_STORE_DB)) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS parent_chunks (
                parent_id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL,
                artifact_id TEXT NOT NULL,
                file_name TEXT,
                breadcrumb TEXT,
                content TEXT NOT NULL,
                metadata_json TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_parent_project ON parent_chunks (project_id);"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_parent_artifact ON parent_chunks (project_id, artifact_id);"
        )
        conn.commit()


def save_parent_chunks(
    project_id: str,
    parent_chunks: Union[List[ParentChunk], List[Dict[str, Any]]],
) -> int:
    """
    Persists parent chunks into the SQLite store.
    """
    if not parent_chunks:
        return 0

    _init_parent_store()
    inserted = 0

    with sqlite3.connect(str(PARENT_STORE_DB)) as conn:
        cursor = conn.cursor()
        for p in parent_chunks:
            if isinstance(p, ParentChunk):
                p_id = p.id
                a_id = p.artifact_id
                f_name = p.file_name
                crumb = p.breadcrumb
                content = p.content
                meta_json = json.dumps(p.metadata or {})
            else:
                p_id = str(p.get("id") or p.get("parent_id"))
                a_id = str(p.get("artifact_id", ""))
                f_name = p.get("file_name", "")
                crumb = p.get("breadcrumb", "")
                content = p.get("content", "")
                meta_json = json.dumps(p.get("metadata", {}))

            cursor.execute(
                """
                INSERT OR REPLACE INTO parent_chunks
                (parent_id, project_id, artifact_id, file_name, breadcrumb, content, metadata_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (p_id, project_id, a_id, f_name, crumb, content, meta_json),
            )
            inserted += 1
        conn.commit()

    logger.info(f"Saved {inserted} parent chunks for project '{project_id}'")
    return inserted


def get_parent_chunk(project_id: str, parent_id: str) -> Optional[Dict[str, Any]]:
    """
    Retrieves a parent chunk by its ID and project ID.
    """
    _init_parent_store()
    with sqlite3.connect(str(PARENT_STORE_DB)) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT parent_id, project_id, artifact_id, file_name, breadcrumb, content, metadata_json
            FROM parent_chunks
            WHERE project_id = ? AND parent_id = ?
            """,
            (project_id, parent_id),
        )
        row = cursor.fetchone()
        if not row:
            return None

        try:
            meta = json.loads(row[6]) if row[6] else {}
        except Exception:
            meta = {}

        return {
            "parent_id": row[0],
            "project_id": row[1],
            "artifact_id": row[2],
            "file_name": row[3],
            "breadcrumb": row[4],
            "content": row[5],
            "metadata": meta,
        }


def delete_parent_chunks_by_artifact(project_id: str, artifact_id: str) -> int:
    """
    Purges all parent chunks associated with a specific artifact.
    """
    _init_parent_store()
    with sqlite3.connect(str(PARENT_STORE_DB)) as conn:
        cursor = conn.cursor()
        cursor.execute(
            "DELETE FROM parent_chunks WHERE project_id = ? AND artifact_id = ?",
            (project_id, artifact_id),
        )
        deleted = cursor.rowcount
        conn.commit()
    logger.info(f"Deleted {deleted} parent chunks for artifact '{artifact_id}' in project '{project_id}'")
    return deleted


def delete_parent_chunks_by_project(project_id: str) -> int:
    """
    Purges all parent chunks associated with an entire project.
    """
    _init_parent_store()
    with sqlite3.connect(str(PARENT_STORE_DB)) as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM parent_chunks WHERE project_id = ?", (project_id,))
        deleted = cursor.rowcount
        conn.commit()
    logger.info(f"Deleted {deleted} parent chunks for project '{project_id}'")
    return deleted


# ─── FlashRank Re-Ranking Engine ──────────────────────────────────────────────

def get_flashrank_ranker() -> Optional[Any]:
    """
    Retrieves or initializes the FlashRank cross-encoder singleton (CPU-optimized).
    Model: ms-marco-TinyBERT-L-2-v2 (<40MB memory footprint, pure CPU execution).
    """
    global _flashrank_ranker, _flashrank_initialized
    if not _flashrank_initialized:
        try:
            from flashrank import Ranker
            logger.info("Initializing FlashRank Ranker ('ms-marco-TinyBERT-L-2-v2')...")
            _flashrank_ranker = Ranker(model_name="ms-marco-TinyBERT-L-2-v2", cache_dir=str(CHROMA_DIR / "flashrank"))
            logger.info("FlashRank Ranker successfully initialized.")
        except ImportError:
            logger.info("flashrank package not found; falling back to cosine similarity scores.")
            _flashrank_ranker = None
        except Exception as exc:
            logger.warning(f"Could not load FlashRank cross-encoder: {exc}. Using cosine fallback.")
            _flashrank_ranker = None
        finally:
            _flashrank_initialized = True
    return _flashrank_ranker


def rerank_candidates(
    query: str,
    candidates: List[Dict[str, Any]],
    top_n: int = 5,
) -> List[Dict[str, Any]]:
    """
    Re-scores candidate chunks against the user query using FlashRank cross-encoder.
    Falls back gracefully to original vector similarity distance ordering if FlashRank is unavailable.
    """
    if not candidates:
        return []

    ranker = get_flashrank_ranker()
    if ranker is not None:
        try:
            from flashrank import RerankRequest
            passages = [
                {
                    "id": c["id"],
                    "text": c["text"],
                    "meta": c,
                }
                for c in candidates
            ]
            rerank_request = RerankRequest(query=query, passages=passages)
            ranked_results = ranker.rerank(rerank_request)

            reranked: List[Dict[str, Any]] = []
            for item in ranked_results[:top_n]:
                original = item.get("meta", {})
                original_copy = dict(original)
                original_copy["rerank_score"] = float(item.get("score", 0.0))
                reranked.append(original_copy)
            return reranked
        except Exception as exc:
            logger.warning(f"FlashRank reranking error: {exc}. Falling back to vector distance.")

    # Fallback to vector distance ordering (lower distance = higher similarity)
    sorted_candidates = sorted(candidates, key=lambda c: c.get("distance", 1.0))
    for c in sorted_candidates:
        dist = c.get("distance", 1.0)
        c["rerank_score"] = max(0.0, 1.0 - dist)
    return sorted_candidates[:top_n]


# ─── ChromaDB Client & Collection Management ──────────────────────────────────

def get_collection_name(project_id: str) -> str:
    """
    Generate a sanitized, isolated collection name for a project.
    """
    if not project_id or not isinstance(project_id, str) or not project_id.strip():
        raise ValueError("Invalid project_id: must be a non-empty string.")

    cleaned_id = project_id.strip().replace("-", "_")
    cleaned_id = re.sub(r"[^a-zA-Z0-9_]", "_", cleaned_id)
    cleaned_id = re.sub(r"_+", "_", cleaned_id).strip("_")

    if not cleaned_id:
        raise ValueError("Invalid project_id: no alphanumeric characters found.")

    collection_name = f"project_{cleaned_id}"
    if len(collection_name) > 63:
        collection_name = collection_name[:63].rstrip("_")

    return collection_name


def get_chroma_client(persist_path: Optional[str] = None) -> chromadb.PersistentClient:
    """
    Retrieve or initialize the Chroma PersistentClient singleton.
    """
    global _persistent_client
    target_path = Path(persist_path) if persist_path else CHROMA_DIR

    if _persistent_client is None:
        target_path.mkdir(parents=True, exist_ok=True)
        logger.info(f"Initializing ChromaDB PersistentClient at: {target_path}")
        _persistent_client = chromadb.PersistentClient(path=str(target_path))

    return _persistent_client


def get_embedding_function() -> embedding_functions.SentenceTransformerEmbeddingFunction:
    """
    Retrieve or initialize the CPU-optimized SentenceTransformerEmbeddingFunction singleton.
    """
    global _embedding_function
    if _embedding_function is None:
        logger.info(f"Loading embedding model '{EMBEDDING_MODEL_NAME}' on CPU...")
        _embedding_function = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name=EMBEDDING_MODEL_NAME,
            device="cpu",
        )
    return _embedding_function


def _sanitize_metadata(meta: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    ChromaDB metadata values must be str, int, float, or bool.
    """
    if not meta or not isinstance(meta, dict):
        return {}

    sanitized: Dict[str, Any] = {}
    for key, value in meta.items():
        if value is None:
            continue
        if isinstance(value, (str, int, float, bool)):
            sanitized[key] = value
        elif isinstance(value, (list, dict, tuple, set)):
            sanitized[key] = json.dumps(value)
        else:
            sanitized[key] = str(value)
    return sanitized


def get_project_collection(project_id: str) -> Collection:
    """
    Get or create an isolated Chroma collection for a project.
    Uses cosine similarity for distance calculation.
    """
    collection_name = get_collection_name(project_id)
    client = get_chroma_client()
    embedding_fn = get_embedding_function()

    collection = client.get_or_create_collection(
        name=collection_name,
        embedding_function=embedding_fn,
        metadata={"hnsw:space": "cosine"},
    )
    return collection


# ─── Memory-Safe Batch Ingestion ──────────────────────────────────────────────

def add_documents(
    project_id: str,
    texts: List[str],
    metadatas: Optional[List[Dict[str, Any]]] = None,
    ids: Optional[List[str]] = None,
    batch_size: int = BATCH_SIZE,
) -> List[str]:
    """
    Upserts chunked text into the project's isolated collection using memory-safe batching.

    Args:
        project_id: Target project UUID.
        texts: List of text content chunks to store and embed.
        metadatas: Optional metadata dicts for each chunk.
        ids: Unique chunk identifiers.
        batch_size: Batch size for embedding and ingestion (default 64).
    """
    if not texts or not ids:
        return []

    if len(texts) != len(ids):
        raise ValueError(f"Mismatch: texts ({len(texts)}) and ids ({len(ids)}) must match.")

    if metadatas is not None and len(metadatas) != len(texts):
        raise ValueError(f"Mismatch: metadatas ({len(metadatas)}) and texts ({len(texts)}) must match.")

    sanitized_metas = (
        [_sanitize_metadata(m) for m in metadatas]
        if metadatas is not None
        else [{} for _ in texts]
    )

    collection = get_project_collection(project_id)
    total = len(texts)

    # Ingest in memory-safe batches of 64 chunks
    for start_idx in range(0, total, batch_size):
        end_idx = min(start_idx + batch_size, total)
        b_texts = texts[start_idx:end_idx]
        b_metas = sanitized_metas[start_idx:end_idx]
        b_ids = ids[start_idx:end_idx]

        collection.upsert(
            documents=b_texts,
            metadatas=b_metas,
            ids=b_ids,
        )

    logger.info(
        f"Upserted {total} document chunks in batches of {batch_size} into collection for project '{project_id}'"
    )
    return ids


def add_hierarchical_documents(
    project_id: str,
    hierarchical_result: HierarchicalChunkResult,
) -> Tuple[int, int]:
    """
    Convenience method to save parent chunks to SQLite parent store and
    embed/index child search chunks into ChromaDB with memory-safe batching.
    """
    # 1. Save parents to SQLite store
    parent_count = save_parent_chunks(project_id, hierarchical_result.parents)

    # 2. Embed children in batches into ChromaDB
    children = hierarchical_result.children
    if children:
        child_texts = [c.embedded_text for c in children]
        child_metas = [c.metadata for c in children]
        child_ids = [c.id for c in children]

        add_documents(
            project_id=project_id,
            texts=child_texts,
            metadatas=child_metas,
            ids=child_ids,
            batch_size=BATCH_SIZE,
        )

    return parent_count, len(children)


# ─── Two-Stage Hierarchical Retrieval ─────────────────────────────────────────

def query_project(
    project_id: str,
    query: str,
    n_results: int = 5,
) -> List[Dict[str, Any]]:
    """
    Legacy broad vector query returning raw matches.
    """
    if not query or not query.strip() or n_results <= 0:
        return []

    collection = get_project_collection(project_id)
    doc_count = collection.count()
    if doc_count == 0:
        return []

    k = min(n_results, doc_count)
    results = collection.query(
        query_texts=[query.strip()],
        n_results=k,
        include=["documents", "metadatas", "distances"],
    )

    matches: List[Dict[str, Any]] = []
    if results and results.get("ids") and len(results["ids"]) > 0:
        ids_list = results["ids"][0]
        docs_list = results.get("documents", [[]])[0] if results.get("documents") else []
        metas_list = results.get("metadatas", [[]])[0] if results.get("metadatas") else []
        dists_list = results.get("distances", [[]])[0] if results.get("distances") else []

        for i, chunk_id in enumerate(ids_list):
            matches.append({
                "id": chunk_id,
                "text": docs_list[i] if i < len(docs_list) else "",
                "metadata": metas_list[i] if i < len(metas_list) and metas_list[i] is not None else {},
                "distance": dists_list[i] if i < len(dists_list) else 0.0,
            })

    return matches


def query_project_hierarchical(
    project_id: str,
    query: str,
    initial_recall_k: int = 15,
    final_parent_k: int = 4,
) -> List[Dict[str, Any]]:
    """
    Two-Stage Hierarchical Retrieval with Cross-Encoder Re-Ranking:

    Stage 1 (Broad Recall): Query ChromaDB for top k=15 child chunks using cosine similarity.
    Stage 2 (Precision Re-Ranking): Re-score candidates against user query via FlashRank.
    Stage 3 (Parent Expansion & Deduplication): Map top re-ranked child hits to their
            corresponding Parent Chunks in the SQLite store. Deduplicates identical parents
            so the LLM receives contiguous, complete context without repetitive overlap.

    Returns:
        List of expanded parent context dicts:
        [
            {
                "parent_id": str,
                "breadcrumb": str,
                "text": str,           # Complete contiguous parent context
                "file_name": str,
                "score": float,         # FlashRank relevance score
                "matched_child": {
                    "id": str,
                    "text": str,
                    "distance": float,
                },
                "metadata": dict,
            },
            ...
        ]
    """
    if not query or not query.strip():
        return []

    # Stage 1: Broad vector recall
    candidate_children = query_project(
        project_id=project_id,
        query=query,
        n_results=initial_recall_k,
    )

    if not candidate_children:
        return []

    # Stage 2: Precision Re-Ranking using FlashRank
    reranked_children = rerank_candidates(
        query=query,
        candidates=candidate_children,
        top_n=initial_recall_k,
    )

    # Stage 3: Parent Expansion & Deduplication
    seen_parent_ids = set()
    final_contexts: List[Dict[str, Any]] = []

    for child in reranked_children:
        meta = child.get("metadata", {})
        parent_id = meta.get("parent_id")
        score = child.get("rerank_score", 1.0 - child.get("distance", 1.0))

        if parent_id and parent_id not in seen_parent_ids:
            seen_parent_ids.add(parent_id)
            parent_record = get_parent_chunk(project_id, parent_id)

            if parent_record:
                final_contexts.append({
                    "parent_id": parent_id,
                    "breadcrumb": parent_record.get("breadcrumb", meta.get("breadcrumb", "")),
                    "text": parent_record.get("content", child.get("text", "")),
                    "file_name": parent_record.get("file_name", meta.get("file_name", "")),
                    "score": score,
                    "matched_child": {
                        "id": child.get("id", ""),
                        "text": child.get("text", ""),
                        "distance": child.get("distance", 0.0),
                    },
                    "metadata": parent_record.get("metadata", meta),
                })
            else:
                # Fallback to child chunk itself if parent record wasn't found
                final_contexts.append({
                    "parent_id": parent_id,
                    "breadcrumb": meta.get("breadcrumb", "Document"),
                    "text": child.get("text", ""),
                    "file_name": meta.get("file_name", ""),
                    "score": score,
                    "matched_child": {
                        "id": child.get("id", ""),
                        "text": child.get("text", ""),
                        "distance": child.get("distance", 0.0),
                    },
                    "metadata": meta,
                })
        elif not parent_id:
            # Handle non-hierarchical or legacy diagram chunks
            final_contexts.append({
                "parent_id": child.get("id", ""),
                "breadcrumb": meta.get("breadcrumb", meta.get("source_type", "Diagram")),
                "text": child.get("text", ""),
                "file_name": meta.get("file_name", ""),
                "score": score,
                "matched_child": {
                    "id": child.get("id", ""),
                    "text": child.get("text", ""),
                    "distance": child.get("distance", 0.0),
                },
                "metadata": meta,
            })

        if len(final_contexts) >= final_parent_k:
            break

    return final_contexts


# ─── Lifecycle & Deletion Operations ──────────────────────────────────────────

def delete_artifact_chunks(project_id: str, artifact_id: str) -> None:
    """
    Deletes all child vector chunks from ChromaDB and all corresponding
    parent chunks from the SQLite parent store.
    """
    if not project_id or not artifact_id or not str(artifact_id).strip():
        return

    # 1. Delete ChromaDB vector collection chunks
    try:
        collection = get_project_collection(project_id)
        if collection.count() > 0:
            collection.delete(where={"artifact_id": str(artifact_id).strip()})
            logger.info(f"Deleted ChromaDB chunks for artifact '{artifact_id}' in project '{project_id}'")
    except Exception as exc:
        logger.warning(f"Error purging ChromaDB chunks for artifact '{artifact_id}': {exc}")

    # 2. Delete parent chunks from SQLite store
    try:
        delete_parent_chunks_by_artifact(project_id, str(artifact_id).strip())
    except Exception as exc:
        logger.warning(f"Error purging SQLite parent chunks for artifact '{artifact_id}': {exc}")


def delete_project_collection(project_id: str) -> bool:
    """
    Deletes the entire isolated collection and all parent chunks when a project is deleted.
    """
    deleted_chroma = False
    try:
        collection_name = get_collection_name(project_id)
        client = get_chroma_client()
        client.delete_collection(name=collection_name)
        deleted_chroma = True
    except Exception as exc:
        logger.info(f"Chroma collection for '{project_id}' not found or already deleted: {exc}")

    try:
        delete_parent_chunks_by_project(project_id)
    except Exception as exc:
        logger.warning(f"Error purging parent store for project '{project_id}': {exc}")

    return deleted_chroma


def count_project_chunks(project_id: str) -> int:
    """Returns total vector chunks in project's Chroma collection."""
    try:
        collection = get_project_collection(project_id)
        return collection.count()
    except Exception:
        return 0


class VectorStoreService:
    """OOP Service wrapper for dependency injection and testing."""

    def __init__(self, persist_path: Optional[str] = None):
        self.persist_path = persist_path

    def get_collection(self, project_id: str) -> Collection:
        return get_project_collection(project_id)

    def add_documents(
        self,
        project_id: str,
        texts: List[str],
        metadatas: Optional[List[Dict[str, Any]]] = None,
        ids: Optional[List[str]] = None,
        batch_size: int = BATCH_SIZE,
    ) -> List[str]:
        return add_documents(project_id, texts, metadatas, ids, batch_size)

    def add_hierarchical_documents(
        self,
        project_id: str,
        hierarchical_result: HierarchicalChunkResult,
    ) -> Tuple[int, int]:
        return add_hierarchical_documents(project_id, hierarchical_result)

    def query_project(
        self,
        project_id: str,
        query: str,
        n_results: int = 5,
    ) -> List[Dict[str, Any]]:
        return query_project(project_id, query, n_results)

    def query_project_hierarchical(
        self,
        project_id: str,
        query: str,
        initial_recall_k: int = 15,
        final_parent_k: int = 4,
    ) -> List[Dict[str, Any]]:
        return query_project_hierarchical(project_id, query, initial_recall_k, final_parent_k)

    def delete_project_collection(self, project_id: str) -> bool:
        return delete_project_collection(project_id)

    def delete_artifact_chunks(self, project_id: str, artifact_id: str) -> None:
        return delete_artifact_chunks(project_id, artifact_id)

    def count_chunks(self, project_id: str) -> int:
        return count_project_chunks(project_id)


# Singleton instance
vector_store_service = VectorStoreService()
