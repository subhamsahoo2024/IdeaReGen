"""
Vector Storage Service using ChromaDB and CPU-optimized SentenceTransformers.

Provides isolated vector collections per project, persistent local storage,
and chunk-level lifecycle operations for the Academic & Innovation Copilot Workbench.
"""

import json
import logging
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

# Suppress HuggingFace symlink warnings on Windows and prevent tokenizer deadlocks
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

import chromadb
from chromadb.api.models.Collection import Collection
from chromadb.utils import embedding_functions

from app.core.config import CHROMA_DIR

logger = logging.getLogger(__name__)

# Model configuration: lightweight 384-dim CPU-friendly embedding model
EMBEDDING_MODEL_NAME = "all-MiniLM-L6-v2"

# Module-level singletons to prevent redundant re-instantiation and model loading
_persistent_client: Optional[chromadb.PersistentClient] = None
_embedding_function: Optional[embedding_functions.SentenceTransformerEmbeddingFunction] = None


def get_collection_name(project_id: str) -> str:
    """
    Generate a sanitized, isolated collection name for a project.
    Chroma requirements:
      - 3 to 63 characters
      - Starts and ends with an alphanumeric character
      - Only alphanumeric characters, underscores, or hyphens
    """
    if not project_id or not isinstance(project_id, str) or not project_id.strip():
        raise ValueError("Invalid project_id: must be a non-empty string.")

    # Format collection name replacing dashes with underscores as specified
    cleaned_id = project_id.strip().replace("-", "_")
    # Strip any characters that Chroma disallows
    cleaned_id = re.sub(r"[^a-zA-Z0-9_]", "_", cleaned_id)
    # Avoid double underscores and trim
    cleaned_id = re.sub(r"_+", "_", cleaned_id).strip("_")

    if not cleaned_id:
        raise ValueError("Invalid project_id: no alphanumeric characters found.")

    collection_name = f"project_{cleaned_id}"

    # Chroma collections maximum length is 63 chars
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
    Runs strictly on CPU (device='cpu') without demanding CUDA or GPU resources.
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
    Remove None values and serialize complex nested types to JSON strings.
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
    Uses cosine similarity for distance calculation (hnsw:space: cosine).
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


def add_documents(
    project_id: str,
    texts: List[str],
    metadatas: Optional[List[Dict[str, Any]]] = None,
    ids: Optional[List[str]] = None,
) -> List[str]:
    """
    Upserts chunked text into the project's isolated collection.

    Args:
        project_id: The target project UUID or identifier.
        texts: List of text content chunks to store and embed.
        metadatas: Optional list of metadata dictionaries corresponding to each chunk.
        ids: List of unique document chunk identifiers.

    Returns:
        List of upserted IDs.
    """
    if not texts or not ids:
        logger.warning(f"add_documents called with empty texts or ids for project '{project_id}'")
        return []

    if len(texts) != len(ids):
        raise ValueError(
            f"Length mismatch: texts ({len(texts)}) and ids ({len(ids)}) must have the same length."
        )

    if metadatas is not None and len(metadatas) != len(texts):
        raise ValueError(
            f"Length mismatch: metadatas ({len(metadatas)}) and texts ({len(texts)}) must have the same length."
        )

    # Sanitize metadatas and fill default empty dicts if not provided
    if metadatas is None:
        sanitized_metadatas = [{} for _ in texts]
    else:
        sanitized_metadatas = [_sanitize_metadata(m) for m in metadatas]

    collection = get_project_collection(project_id)
    collection.upsert(
        documents=texts,
        metadatas=sanitized_metadatas,
        ids=ids,
    )
    logger.info(f"Upserted {len(ids)} document chunks into collection for project '{project_id}'")
    return ids


def query_project(
    project_id: str,
    query: str,
    n_results: int = 5,
) -> List[Dict[str, Any]]:
    """
    Queries the project collection and returns top matches with text and metadata.

    Args:
        project_id: The target project UUID or identifier.
        query: Search string or semantic query.
        n_results: Maximum number of matches to retrieve (default 5).

    Returns:
        List of match dictionaries:
          [
            {
              "id": str,
              "text": str,
              "metadata": dict,
              "distance": float,
            },
            ...
          ]
    """
    if not query or not query.strip() or n_results <= 0:
        return []

    collection = get_project_collection(project_id)
    doc_count = collection.count()
    if doc_count == 0:
        return []

    # Safeguard: do not ask for more results than items present in collection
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


def delete_project_collection(project_id: str) -> bool:
    """
    Deletes the entire isolated collection when a project is deleted.

    Args:
        project_id: Project identifier to wipe from ChromaDB.

    Returns:
        True if deleted, False if collection did not exist or could not be found.
    """
    try:
        collection_name = get_collection_name(project_id)
        client = get_chroma_client()
        client.delete_collection(name=collection_name)
        logger.info(f"Successfully deleted collection '{collection_name}' for project '{project_id}'")
        return True
    except Exception as exc:
        logger.info(f"Collection for project '{project_id}' was not found or already deleted: {exc}")
        return False


def delete_artifact_chunks(project_id: str, artifact_id: str) -> None:
    """
    Deletes all vector chunks associated with a specific artifact_id metadata.

    Args:
        project_id: Target project identifier.
        artifact_id: Target artifact ID whose chunks should be wiped.
    """
    if not project_id or not artifact_id or not str(artifact_id).strip():
        return

    try:
        collection = get_project_collection(project_id)
        if collection.count() == 0:
            return

        collection.delete(where={"artifact_id": str(artifact_id).strip()})
        logger.info(
            f"Deleted vector chunks for artifact '{artifact_id}' in project '{project_id}'"
        )
    except Exception as exc:
        logger.warning(
            f"Failed to delete vector chunks for artifact '{artifact_id}' in project '{project_id}': {exc}"
        )


def count_project_chunks(project_id: str) -> int:
    """
    Returns the total count of vector chunks in the project's collection.
    """
    try:
        collection = get_project_collection(project_id)
        return collection.count()
    except Exception:
        return 0


class VectorStoreService:
    """
    Object-oriented service wrapper for dependency injection and testing.
    """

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
    ) -> List[str]:
        return add_documents(project_id, texts, metadatas, ids)

    def query_project(
        self,
        project_id: str,
        query: str,
        n_results: int = 5,
    ) -> List[Dict[str, Any]]:
        return query_project(project_id, query, n_results)

    def delete_project_collection(self, project_id: str) -> bool:
        return delete_project_collection(project_id)

    def delete_artifact_chunks(self, project_id: str, artifact_id: str) -> None:
        return delete_artifact_chunks(project_id, artifact_id)

    def count_chunks(self, project_id: str) -> int:
        return count_project_chunks(project_id)


# Singleton instance
vector_store_service = VectorStoreService()
