"""
Unit and integration tests for ChromaDB Vector Storage Service.
Tests isolated collections, CPU embedding, upsert, query, and deletions.
"""

import sys
import unittest
from pathlib import Path

# Add backend to sys.path
BACKEND_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import CHROMA_DIR
from app.services.vector_store import (
    get_collection_name,
    get_chroma_client,
    get_embedding_function,
    get_project_collection,
    add_documents,
    query_project,
    delete_artifact_chunks,
    delete_project_collection,
    count_project_chunks,
    _sanitize_metadata,
)


class TestVectorStore(unittest.TestCase):
    def setUp(self):
        self.test_project_id = "test-proj-1234-abcd"
        self.expected_col_name = "project_test_proj_1234_abcd"

    def tearDown(self):
        # Clean up test collection
        delete_project_collection(self.test_project_id)

    def test_collection_naming(self):
        """Test isolated collection naming rules."""
        name = get_collection_name(self.test_project_id)
        self.assertEqual(name, self.expected_col_name)

        # Test invalid project ID
        with self.assertRaises(ValueError):
            get_collection_name("")

        with self.assertRaises(ValueError):
            get_collection_name("   ")

    def test_metadata_sanitization(self):
        """Test ChromaDB metadata value sanitization."""
        raw = {
            "title": "Research Paper",
            "page": 4,
            "score": 0.95,
            "is_valid": True,
            "none_val": None,
            "tags": ["ml", "rag"],
        }
        clean = _sanitize_metadata(raw)
        self.assertEqual(clean["title"], "Research Paper")
        self.assertEqual(clean["page"], 4)
        self.assertEqual(clean["score"], 0.95)
        self.assertEqual(clean["is_valid"], True)
        self.assertNotIn("none_val", clean)
        self.assertIn("tags", clean)
        self.assertEqual(clean["tags"], '["ml", "rag"]')

    def test_get_project_collection(self):
        """Test collection retrieval and cosine similarity configuration."""
        col = get_project_collection(self.test_project_id)
        self.assertIsNotNone(col)
        self.assertEqual(col.name, self.expected_col_name)
        # Cosine space configuration
        self.assertEqual(col.metadata.get("hnsw:space"), "cosine")

    def test_empty_inputs_handling(self):
        """Test handling of empty or invalid inputs without crashing."""
        # Empty texts and ids
        res = add_documents(self.test_project_id, [], [], [])
        self.assertEqual(res, [])

        # Mismatched lengths
        with self.assertRaises(ValueError):
            add_documents(self.test_project_id, ["text 1"], ids=["id1", "id2"])

        # Query on empty collection or blank query
        res_empty = query_project(self.test_project_id, "")
        self.assertEqual(res_empty, [])

        res_spaces = query_project(self.test_project_id, "   ")
        self.assertEqual(res_spaces, [])

        res_zero = query_project(self.test_project_id, "query", n_results=0)
        self.assertEqual(res_zero, [])

    def test_crud_and_query_flow(self):
        """Test full add, query, artifact chunk delete, and collection delete flow."""
        texts = [
            "Convolutional neural networks are widely used in medical imaging for lesion detection.",
            "Transformer architectures enable state of the art results in natural language processing.",
            "Recurrent neural networks like LSTM process sequential time series datasets.",
        ]
        ids = ["chunk_art1_1", "chunk_art1_2", "chunk_art2_1"]
        metadatas = [
            {"artifact_id": "art-001", "section": "Introduction", "page": 1},
            {"artifact_id": "art-001", "section": "Methods", "page": 2},
            {"artifact_id": "art-002", "section": "Background", "page": 1},
        ]

        # 1. Add documents
        upserted_ids = add_documents(self.test_project_id, texts, metadatas, ids)
        self.assertEqual(upserted_ids, ids)
        self.assertEqual(count_project_chunks(self.test_project_id), 3)

        # 2. Query project
        query_results = query_project(
            self.test_project_id,
            query="clinical image segmentation and medical computer vision",
            n_results=2,
        )
        self.assertEqual(len(query_results), 2)
        top_match = query_results[0]
        self.assertIn("id", top_match)
        self.assertIn("text", top_match)
        self.assertIn("metadata", top_match)
        self.assertIn("distance", top_match)

        # The medical imaging chunk should be the closest match
        self.assertEqual(top_match["id"], "chunk_art1_1")
        self.assertEqual(top_match["metadata"]["artifact_id"], "art-001")

        # 3. Delete specific artifact chunks
        delete_artifact_chunks(self.test_project_id, "art-001")
        remaining_count = count_project_chunks(self.test_project_id)
        self.assertEqual(remaining_count, 1)

        # Check remaining chunk is art-002
        remaining_query = query_project(self.test_project_id, "sequential time series", n_results=5)
        self.assertEqual(len(remaining_query), 1)
        self.assertEqual(remaining_query[0]["id"], "chunk_art2_1")
        self.assertEqual(remaining_query[0]["metadata"]["artifact_id"], "art-002")

        # 4. Delete entire collection
        deleted = delete_project_collection(self.test_project_id)
        self.assertTrue(deleted)

        # Deleting again should return False gracefully
        second_delete = delete_project_collection(self.test_project_id)
        self.assertFalse(second_delete)


if __name__ == "__main__":
    unittest.main()
