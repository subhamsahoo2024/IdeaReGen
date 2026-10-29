"""
Integration and End-to-End Tests for Document Generation and Compilation API.

Verifies:
1. Database migration: GeneratedDocument status column.
2. POST /api/projects/{project_id}/documents/generate:
   - Returns 202 Accepted immediately.
   - Validates doc_type, format (pdf, docx, tex, md), and page_count.
3. Background Worker & Synthesis:
   - Compiles deliverable across all formats (PDF, DOCX, TeX, MD).
   - Writes to workspace/projects/{project_id}/output/{filename}.
   - Updates SQLite record with actual page_count and status='ready'.
4. GET /api/projects/{project_id}/documents/{doc_id}/status:
   - Returns DocStatusResponse with real-time section progress and percentage.
5. GET /api/projects/{project_id}/documents/{doc_id}/download:
   - Streams completed file with appropriate MIME headers.
6. Error Handling:
   - Simulates synthesis failure, checks status='failed', rejects download with 400.
7. DELETE /api/projects/{project_id}/documents/{doc_id}:
   - Cleans up disk file and SQLite row.
"""

import asyncio
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

# Setup sys.path
BACKEND_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient

from app.db.database import init_db
from app.main import app


class TestDocumentsAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Run DB migrations
        asyncio.run(init_db())

        # Setup mock LLM for fast, reliable document generation in tests
        cls.mock_llm = MagicMock()
        cls.mock_llm.ainvoke = AsyncMock(
            return_value=MagicMock(
                content=(
                    "## I. Introduction\n\n"
                    "Recent advancements in edge intelligence necessitate ultra-compact transformer architectures.\n\n"
                    "### Comparative Novelty Matrix\n"
                    "| Framework | Latency | Power | Accuracy |\n"
                    "|---|---|---|---|\n"
                    "| Standard Baseline | 45 ms | 25 W | 82.1% |\n"
                    "| Proposed Model | 12 ms | 8 W | 89.4% |\n\n"
                    "Formal citations: \\cite{ahmad2024autonomous} demonstrates boundary tracking."
                )
            )
        )
        cls.llm_patcher1 = patch("app.agents.synthesis_graph.get_llm", return_value=cls.mock_llm)
        cls.llm_patcher2 = patch("app.agents.synthesis_graph.get_fallback_llm", return_value=cls.mock_llm)
        cls.llm_patcher1.start()
        cls.llm_patcher2.start()

        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        cls.llm_patcher1.stop()
        cls.llm_patcher2.stop()

    def setUp(self):
        # Create a clean test project
        resp = self.client.post(
            "/api/projects/",
            json={
                "title": "Document Compiler Testbed",
                "description": "Autonomous edge navigation using lightweight spatial-temporal transformers.",
                "target_type": "ieee",
            },
        )
        self.assertEqual(resp.status_code, 201)
        self.project_id = resp.json()["id"]

    def tearDown(self):
        try:
            self.client.delete(f"/api/projects/{self.project_id}")
        except Exception:
            pass

    def test_01_generate_validation_and_202_accepted(self):
        """Test POST /generate endpoint returns 202 Accepted with GeneratedDocResponse."""
        print("\n--- Test 1: POST /generate 202 Accepted Validation ---")

        # 1. Invalid format test (FastAPI Literal validation returns 422 or 400)
        bad_resp = self.client.post(
            f"/api/projects/{self.project_id}/documents/generate",
            json={
                "doc_type": "ieee",
                "format": "exe",  # Invalid
                "page_count": 6,
            },
        )
        self.assertIn(bad_resp.status_code, (400, 422))
        print(f"[PASS] Invalid format rejected with {bad_resp.status_code}")

        # 2. Non-existent project
        bad_proj = self.client.post(
            "/api/projects/non-existent-uuid/documents/generate",
            json={"doc_type": "ieee", "format": "pdf"},
        )
        self.assertEqual(bad_proj.status_code, 404)
        print("[PASS] Non-existent project rejected with 404 Not Found")

        # 3. Valid generation request (PDF deliverable)
        valid_resp = self.client.post(
            f"/api/projects/{self.project_id}/documents/generate",
            json={
                "doc_type": "ieee",
                "format": "pdf",
                "page_count": 2,
                "title": "PACNav Edge Evaluation Paper",
            },
        )
        self.assertEqual(valid_resp.status_code, 202)
        data = valid_resp.json()
        self.assertIn("id", data)
        self.assertEqual(data["project_id"], self.project_id)
        self.assertEqual(data["doc_type"], "ieee")
        self.assertEqual(data["format"], "pdf")
        self.assertIn(data["status"], ("generating", "ready"))
        doc_id = data["id"]
        print(f"[PASS] 202 Accepted returned with doc_id={doc_id}, status={data['status']}")

    def test_02_status_endpoint_tracking(self):
        """Test GET /{doc_id}/status returns active section progress and percentage."""
        print("\n--- Test 2: GET /{doc_id}/status Tracking ---")

        # Generate a document
        gen_resp = self.client.post(
            f"/api/projects/{self.project_id}/documents/generate",
            json={
                "doc_type": "report",
                "format": "md",
                "page_count": 2,
                "title": "Technical Status Report",
            },
        )
        self.assertEqual(gen_resp.status_code, 202)
        doc_id = gen_resp.json()["id"]

        status_resp = self.client.get(
            f"/api/projects/{self.project_id}/documents/{doc_id}/status"
        )
        self.assertEqual(status_resp.status_code, 200)
        status_data = status_resp.json()

        self.assertEqual(status_data["document_id"], doc_id)
        self.assertEqual(status_data["status"], "ready")
        self.assertEqual(status_data["progress_percent"], 100)
        self.assertIsNotNone(status_data["current_section"])
        print(f"[PASS] Status retrieved successfully: status={status_data['status']}, progress={status_data['progress_percent']}%")

        # Test unknown doc_id returns 404
        unk_resp = self.client.get(
            f"/api/projects/{self.project_id}/documents/unknown-doc-uuid/status"
        )
        self.assertEqual(unk_resp.status_code, 404)
        print("[PASS] Unknown doc_id correctly returned 404")

    def test_03_compilation_and_download_pdf(self):
        """Test compiling and downloading PDF deliverable."""
        print("\n--- Test 3: PDF Compilation & Download ---")
        resp = self.client.post(
            f"/api/projects/{self.project_id}/documents/generate",
            json={
                "doc_type": "ieee",
                "format": "pdf",
                "page_count": 2,
                "title": "Research Paper Test Benchmark",
            },
        )
        self.assertEqual(resp.status_code, 202)
        doc_id = resp.json()["id"]

        # Download PDF
        dl_resp = self.client.get(
            f"/api/projects/{self.project_id}/documents/{doc_id}/download"
        )
        self.assertEqual(dl_resp.status_code, 200)
        self.assertEqual(dl_resp.headers["content-type"], "application/pdf")
        self.assertTrue(dl_resp.content.startswith(b"%PDF"))
        print(f"[PASS] PDF deliverable verified ({len(dl_resp.content)} bytes, header: %PDF)")

    def test_04_compilation_and_download_docx(self):
        """Test compiling and downloading DOCX deliverable."""
        print("\n--- Test 4: DOCX Compilation & Download ---")
        resp = self.client.post(
            f"/api/projects/{self.project_id}/documents/generate",
            json={
                "doc_type": "report",
                "format": "docx",
                "page_count": 2,
                "title": "Word Engineering Report",
            },
        )
        self.assertEqual(resp.status_code, 202)
        doc_id = resp.json()["id"]

        dl_resp = self.client.get(
            f"/api/projects/{self.project_id}/documents/{doc_id}/download"
        )
        self.assertEqual(dl_resp.status_code, 200)
        self.assertEqual(
            dl_resp.headers["content-type"],
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
        # DOCX is a zip file, starts with PK\x03\x04
        self.assertTrue(dl_resp.content.startswith(b"PK"))
        print(f"[PASS] DOCX deliverable verified ({len(dl_resp.content)} bytes, header: PK)")

    def test_05_compilation_and_download_tex(self):
        """Test compiling and downloading LaTeX (.tex) deliverable."""
        print("\n--- Test 5: LaTeX (.tex) Compilation & Download ---")
        resp = self.client.post(
            f"/api/projects/{self.project_id}/documents/generate",
            json={
                "doc_type": "ieee",
                "format": "tex",
                "page_count": 2,
                "title": "LaTeX Research Paper Manuscript",
            },
        )
        self.assertEqual(resp.status_code, 202)
        doc_id = resp.json()["id"]

        dl_resp = self.client.get(
            f"/api/projects/{self.project_id}/documents/{doc_id}/download"
        )
        self.assertEqual(dl_resp.status_code, 200)
        self.assertEqual(dl_resp.headers["content-type"], "application/x-tex")
        tex_text = dl_resp.content.decode("utf-8")
        self.assertIn(r"\documentclass[conference]{IEEEtran}", tex_text)
        self.assertIn(r"\begin{document}", tex_text)
        self.assertIn(r"\end{document}", tex_text)
        print(f"[PASS] LaTeX deliverable verified ({len(tex_text)} chars, includes \\documentclass[conference]{{IEEEtran}})")

    def test_06_compilation_and_download_markdown(self):
        """Test compiling and downloading Markdown (.md) deliverable."""
        print("\n--- Test 6: Markdown (.md) Compilation & Download ---")
        resp = self.client.post(
            f"/api/projects/{self.project_id}/documents/generate",
            json={
                "doc_type": "report",
                "format": "md",
                "page_count": 1,
                "title": "Engineering Notes",
            },
        )
        self.assertEqual(resp.status_code, 202)
        doc_id = resp.json()["id"]

        dl_resp = self.client.get(
            f"/api/projects/{self.project_id}/documents/{doc_id}/download"
        )
        self.assertEqual(dl_resp.status_code, 200)
        self.assertEqual(dl_resp.headers["content-type"], "text/markdown; charset=utf-8")
        md_text = dl_resp.content.decode("utf-8")
        self.assertIn("Engineering Notes", md_text)
        print(f"[PASS] Markdown deliverable verified ({len(md_text)} chars)")

    def test_07_error_handling_and_failed_status(self):
        """Test handling when synthesis worker fails, marking document status='failed'."""
        print("\n--- Test 7: Error Handling & Failed Status Transition ---")

        # Mock run_document_synthesis to simulate an unexpected exception
        async def failing_synthesis(*args, **kwargs):
            yield {"current_section": "Failed step", "progress_percent": 10, "error": "Simulated hardware failure"}

        with patch("app.api.documents.run_document_synthesis", side_effect=failing_synthesis):
            resp = self.client.post(
                f"/api/projects/{self.project_id}/documents/generate",
                json={
                    "doc_type": "report",
                    "format": "pdf",
                    "page_count": 2,
                    "title": "Failing Document Test",
                },
            )
            self.assertEqual(resp.status_code, 202)
            doc_id = resp.json()["id"]

            # Status should reflect failure
            status_resp = self.client.get(
                f"/api/projects/{self.project_id}/documents/{doc_id}/status"
            )
            self.assertEqual(status_resp.status_code, 200)
            status_data = status_resp.json()
            self.assertEqual(status_data["status"], "failed")
            self.assertIn("Simulated hardware failure", status_data["error"])
            print(f"[PASS] Failed document status verified: {status_data['status']}, error: {status_data['error']}")

            # Download should be rejected with 400
            dl_resp = self.client.get(
                f"/api/projects/{self.project_id}/documents/{doc_id}/download"
            )
            self.assertEqual(dl_resp.status_code, 400)
            self.assertIn("failed", dl_resp.json()["detail"].lower())
            print("[PASS] Download rejected with 400 Bad Request for failed document")

    def test_08_delete_document_cleans_disk_and_db(self):
        """Test DELETE /api/projects/{project_id}/documents/{doc_id} cleans up disk and DB."""
        print("\n--- Test 8: Document Deletion ---")
        resp = self.client.post(
            f"/api/projects/{self.project_id}/documents/generate",
            json={
                "doc_type": "report",
                "format": "md",
                "page_count": 1,
                "title": "Document To Delete",
            },
        )
        self.assertEqual(resp.status_code, 202)
        doc_id = resp.json()["id"]
        file_path = resp.json()["file_path"]

        self.assertTrue(os.path.exists(file_path))

        # Delete document
        del_resp = self.client.delete(
            f"/api/projects/{self.project_id}/documents/{doc_id}"
        )
        self.assertEqual(del_resp.status_code, 200)
        self.assertEqual(del_resp.json()["status"], "deleted")

        # File should be deleted from disk
        self.assertFalse(os.path.exists(file_path))

        # Download should return 404
        dl_resp = self.client.get(
            f"/api/projects/{self.project_id}/documents/{doc_id}/download"
        )
        self.assertEqual(dl_resp.status_code, 404)
        print("[PASS] Deleted document file removed from disk and database")


if __name__ == "__main__":
    unittest.main()
