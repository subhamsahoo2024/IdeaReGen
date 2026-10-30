"""
Integration and API tests for Artifacts Endpoints.
Tests upload, background ingestion task, document/vision indexing into ChromaDB,
preview retrieval, direct file serving, and cascading deletion.
"""

import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

# Add backend to sys.path
BACKEND_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient
from PIL import Image

from app.db.database import init_db
from app.main import app
from app.services.vector_store import (
    count_project_chunks,
    delete_project_collection,
    query_project,
)


class TestArtifactsAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def setUp(self):
        # Create a test project for artifacts
        resp = self.client.post(
            "/api/projects/",
            json={
                "title": "Artifact Testing Project",
                "description": "Project for testing artifact ingestion and previews",
                "target_type": "report",
            },
        )
        self.assertEqual(resp.status_code, 201)
        self.project_id = resp.json()["id"]

    def tearDown(self):
        # Delete project and wipe ChromaDB collection
        self.client.delete(f"/api/projects/{self.project_id}")
        delete_project_collection(self.project_id)

    def test_upload_text_note_and_preview(self):
        """Test uploading a text note, background ingestion, ChromaDB chunking, and preview."""
        content = (
            "Abstract: This is an academic research document.\n\n"
            "Section 1: Background on Artificial Intelligence.\n\n"
            "Section 2: Transformer attention mechanisms allow model scaling.\n\n"
            "Conclusion: Offline execution ensures privacy."
        )
        file_bytes = io.BytesIO(content.encode("utf-8"))

        # Upload artifact
        upload_resp = self.client.post(
            f"/api/projects/{self.project_id}/artifacts/",
            files={"file": ("research_notes.txt", file_bytes, "text/plain")},
        )
        self.assertEqual(upload_resp.status_code, 201)
        artifact_data = upload_resp.json()
        artifact_id = artifact_data["id"]

        self.assertEqual(artifact_data["file_name"], "research_notes.txt")
        self.assertEqual(artifact_data["file_type"], "note")
        self.assertEqual(artifact_data["project_id"], self.project_id)

        # Check preview endpoint
        preview_resp = self.client.get(
            f"/api/projects/{self.project_id}/artifacts/{artifact_id}/preview"
        )
        self.assertEqual(preview_resp.status_code, 200)
        preview_data = preview_resp.json()

        self.assertEqual(preview_data["id"], artifact_id)
        self.assertEqual(preview_data["status"], "ready")
        self.assertIn("Abstract: This is an academic research document.", preview_data["summary"])
        self.assertEqual(
            preview_data["file_url"],
            f"/api/projects/{self.project_id}/artifacts/{artifact_id}/file",
        )

        # Verify ChromaDB received the chunks
        self.assertGreater(count_project_chunks(self.project_id), 0)
        query_res = query_project(self.project_id, "Transformer attention mechanisms", n_results=1)
        self.assertGreater(len(query_res), 0)
        self.assertEqual(query_res[0]["metadata"]["artifact_id"], artifact_id)

        # Check raw file endpoint
        file_resp = self.client.get(preview_data["file_url"])
        self.assertEqual(file_resp.status_code, 200)
        self.assertIn("Abstract:", file_resp.text)

    @patch("app.api.artifacts.analyze_diagram")
    @patch("app.api.artifacts.analyze_project_diagram")
    def test_upload_image_and_vision_indexing(self, mock_legacy_vision, mock_analyze_diagram):
        """Test uploading an image, vision analysis background task, and ChromaDB diagram chunks."""
        mock_analyze_diagram.return_value = (
            "Technical architecture showing distributed microservices with ChromaDB and Ollama."
        )
        mock_legacy_vision.return_value = {
            "summary": "Technical architecture showing distributed microservices with ChromaDB and Ollama.",
            "diagram_type": "Distributed Systems Architecture",
            "key_entities": ["Microservices", "ChromaDB", "Ollama"],
            "chunks": [
                {
                    "text": "Diagram Type: Distributed Systems Architecture\nCore Components: Microservices, ChromaDB, Ollama",
                    "chunk_index": 0,
                    "section": "components_overview",
                    "source_type": "diagram_analysis",
                    "metadata": {"diagram_type": "Distributed Systems Architecture"},
                }
            ],
        }

        # Create a valid test PNG in memory
        img_buffer = io.BytesIO()
        img = Image.new("RGB", (100, 100), color=(50, 100, 150))
        img.save(img_buffer, format="PNG")
        img_buffer.seek(0)

        upload_resp = self.client.post(
            f"/api/projects/{self.project_id}/artifacts/",
            files={"file": ("system_architecture.png", img_buffer, "image/png")},
        )
        self.assertEqual(upload_resp.status_code, 201)
        artifact_data = upload_resp.json()
        artifact_id = artifact_data["id"]

        self.assertEqual(artifact_data["file_type"], "image")

        # Check preview endpoint
        preview_resp = self.client.get(
            f"/api/projects/{self.project_id}/artifacts/{artifact_id}/preview"
        )
        self.assertEqual(preview_resp.status_code, 200)
        preview_data = preview_resp.json()

        self.assertEqual(preview_data["status"], "ready")
        self.assertIn("ChromaDB and Ollama", preview_data["summary"])

        # Verify ChromaDB contains the vision chunk with source_type='diagram'
        matches = query_project(self.project_id, "Microservices and ChromaDB", n_results=1)
        self.assertGreater(len(matches), 0)
        self.assertEqual(matches[0]["metadata"]["artifact_id"], artifact_id)
        self.assertEqual(matches[0]["metadata"]["source_type"], "diagram")

        # Test deletion wipes file, DB row, and ChromaDB vector chunks
        del_resp = self.client.delete(
            f"/api/projects/{self.project_id}/artifacts/{artifact_id}"
        )
        self.assertEqual(del_resp.status_code, 200)

        # Preview should now be 404
        post_del_preview = self.client.get(
            f"/api/projects/{self.project_id}/artifacts/{artifact_id}/preview"
        )
        self.assertEqual(post_del_preview.status_code, 404)

        # ChromaDB chunks for this artifact should be deleted
        post_del_matches = query_project(self.project_id, "Microservices", n_results=5)
        self.assertEqual(len(post_del_matches), 0)


if __name__ == "__main__":
    unittest.main()
