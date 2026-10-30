"""
Unit and Integration Tests for Stopping Document Generation.
Verifies:
1. Intent classification recognizes queries to stop/cancel generation.
2. Partial file cleanup purges .pdf, .docx, .tex, .md, .aux, .log, etc.
3. stop_document_generation cancels background tasks, deletes partial files, and purges SQLite rows.
4. POST /api/projects/{id}/documents/{id}/stop returns 200 and cleans up state.
5. stop_document_generation_node confirms cancellation and storage preservation in chat copilot.
"""

import asyncio
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.documents import (
    _DOCUMENT_CANCEL_REQUESTS,
    _DOCUMENT_PROGRESS,
    _DOCUMENT_TASKS,
    cleanup_document_partial_files,
    run_document_generation_worker,
    stop_document_generation,
    stop_project_generating_documents,
)
from app.agents.nodes import _heuristic_classify_intent, stop_document_generation_node
from app.core.storage import ensure_project_storage
from app.db.database import async_session_factory, init_db
from app.db.models import GeneratedDocument, Project
from app.main import app


class TestStopDocumentGeneration(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        asyncio.run(init_db())
        cls.client = TestClient(app)

    async def asyncSetUp(self):
        self.test_project_id = f"test-stop-proj-{os.urandom(4).hex()}"
        async with async_session_factory() as session:
            p = Project(
                id=self.test_project_id,
                title="Stop Generation Verification Project",
                description="Testing cancellation and cleanup of unfinished documents",
                target_type="report",
            )
            session.add(p)
            await session.commit()

        _, self.output_dir = ensure_project_storage(self.test_project_id)

    async def asyncTearDown(self):
        try:
            await stop_project_generating_documents(self.test_project_id)
        except Exception:
            pass

        async with async_session_factory() as session:
            stmt = select(Project).where(Project.id == self.test_project_id)
            p = (await session.execute(stmt)).scalar_one_or_none()
            if p:
                await session.delete(p)
                await session.commit()

        import shutil
        proj_dir = self.output_dir.parent
        if proj_dir.exists():
            shutil.rmtree(proj_dir, ignore_errors=True)

    def test_01_stop_generation_intent_classification(self):
        """Verifies rule-based classifier detects stop_document_generation intent."""
        test_queries = [
            "stop generation",
            "cancel generation",
            "stop the document generation",
            "cancel paper generation",
            "abort document synthesis",
            "please stop writing the paper",
            "halt generation now",
            "stop document",
            "cancel document",
        ]
        for q in test_queries:
            intent = _heuristic_classify_intent(q)
            self.assertEqual(
                intent,
                "stop_document_generation",
                f"Query '{q}' was classified as '{intent}' instead of 'stop_document_generation'",
            )

    def test_02_cleanup_document_partial_files(self):
        """Verifies cleanup_document_partial_files removes all .pdf, .docx, .tex, .md, .aux, .log files."""
        safe_title = "Unfinished_Autonomous_Drone_Paper"

        # Create dummy partial files
        extensions = [".pdf", ".docx", ".tex", ".md", ".aux", ".log", ".out", ".synctex.gz"]
        created_files = []
        for ext in extensions:
            fp = self.output_dir / f"{safe_title}{ext}"
            fp.write_text("Partial dummy compiler content", encoding="utf-8")
            created_files.append(fp)

        # Also create a temporary intermediate file matching prefix
        temp_file = self.output_dir / f"{safe_title}_stage1.tmp"
        temp_file.write_text("intermediate data", encoding="utf-8")
        created_files.append(temp_file)

        # Create an unrelated file that should NOT be deleted
        other_file = self.output_dir / "Unrelated_Finished_Report.pdf"
        other_file.write_text("Keep me alive", encoding="utf-8")

        for f in created_files:
            self.assertTrue(f.exists(), f"Failed to setup test file {f}")

        # Trigger cleanup
        cleanup_document_partial_files(self.output_dir, safe_title)

        # Verify all target partial files are wiped
        for f in created_files:
            self.assertFalse(f.exists(), f"Partial file {f} was not deleted!")

        # Verify unrelated file was preserved
        self.assertTrue(other_file.exists(), "Unrelated project file was mistakenly deleted!")
        other_file.unlink(missing_ok=True)

    async def test_03_stop_document_generation_cancels_task_and_purges_db(self):
        """Verifies stop_document_generation cancels running task, wipes disk files, and deletes SQLite row."""
        doc_id = f"test-doc-{os.urandom(4).hex()}"
        safe_title = "Interrupted_Survey_Report"
        file_path = self.output_dir / f"{safe_title}.pdf"

        # 1. Create partial files on disk
        for ext in (".pdf", ".docx", ".tex", ".md"):
            (self.output_dir / f"{safe_title}{ext}").write_text("Partial draft", encoding="utf-8")

        # 2. Insert GeneratedDocument into SQLite
        async with async_session_factory() as session:
            doc = GeneratedDocument(
                id=doc_id,
                project_id=self.test_project_id,
                title=safe_title,
                doc_type="report",
                format="pdf",
                page_count=6,
                file_path=str(file_path),
                status="generating",
            )
            session.add(doc)
            await session.commit()

        # 3. Simulate active task & in-memory progress
        mock_task = MagicMock()
        mock_task.done.return_value = False
        _DOCUMENT_TASKS[doc_id] = mock_task
        _DOCUMENT_PROGRESS[doc_id] = {
            "document_id": doc_id,
            "status": "generating",
            "current_section": "Drafting section 2...",
            "progress_percent": 35,
            "error": None,
        }

        # 4. Invoke stop_document_generation
        title = await stop_document_generation(self.test_project_id, doc_id)
        self.assertEqual(title, safe_title)

        # 5. Assert task cancelled
        mock_task.cancel.assert_called_once()

        # 6. Assert files deleted from disk
        for ext in (".pdf", ".docx", ".tex", ".md"):
            self.assertFalse((self.output_dir / f"{safe_title}{ext}").exists())

        # 7. Assert SQLite row deleted
        async with async_session_factory() as session:
            stmt = select(GeneratedDocument).where(GeneratedDocument.id == doc_id)
            row = (await session.execute(stmt)).scalar_one_or_none()
            self.assertIsNone(row, "GeneratedDocument record should have been deleted from SQLite")

        # 8. Assert in-memory progress cleared
        self.assertNotIn(doc_id, _DOCUMENT_PROGRESS)
        self.assertNotIn(doc_id, _DOCUMENT_TASKS)

    def test_04_stop_document_api_endpoint(self):
        """Verifies POST /api/projects/{id}/documents/{id}/stop returns 200 and cleans up."""
        doc_id = f"test-doc-api-{os.urandom(4).hex()}"
        safe_title = "API_Interrupted_Document"
        file_path = self.output_dir / f"{safe_title}.pdf"

        # Create dummy file & DB record
        file_path.write_text("Dummy pdf content", encoding="utf-8")
        asyncio.run(self._create_dummy_doc(doc_id, safe_title, str(file_path)))

        _DOCUMENT_PROGRESS[doc_id] = {
            "document_id": doc_id,
            "status": "generating",
            "current_section": "Synthesizing...",
            "progress_percent": 20,
            "error": None,
        }

        # Call Stop API endpoint
        resp = self.client.post(
            f"/api/projects/{self.test_project_id}/documents/{doc_id}/stop"
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["status"], "stopped")
        self.assertEqual(data["id"], doc_id)
        self.assertIn("stopped and all partial files removed", data["message"])

        # File should be unlinked
        self.assertFalse(file_path.exists())

        # Status check should return 404
        status_resp = self.client.get(
            f"/api/projects/{self.test_project_id}/documents/{doc_id}/status"
        )
        self.assertEqual(status_resp.status_code, 404)

    async def _create_dummy_doc(self, doc_id: str, title: str, file_path: str):
        async with async_session_factory() as session:
            doc = GeneratedDocument(
                id=doc_id,
                project_id=self.test_project_id,
                title=title,
                doc_type="report",
                format="pdf",
                page_count=4,
                file_path=file_path,
                status="generating",
            )
            session.add(doc)
            await session.commit()

    async def test_05_stop_document_generation_node_dispatches_stop(self):
        """Verifies stop_document_generation_node stops running documents and returns informative confirmation."""
        doc_id = f"test-node-stop-{os.urandom(4).hex()}"
        safe_title = "Edge_Transformer_Paper"
        file_path = self.output_dir / f"{safe_title}.pdf"
        file_path.write_text("partial text", encoding="utf-8")

        await self._create_dummy_doc(doc_id, safe_title, str(file_path))
        _DOCUMENT_PROGRESS[doc_id] = {
            "document_id": doc_id,
            "status": "generating",
            "current_section": "Drafting section 1...",
            "progress_percent": 15,
            "error": None,
        }

        state = {
            "project_id": self.test_project_id,
            "current_query": "Stop generating the document immediately",
            "messages": [],
            "retrieved_context": [],
        }

        res = await stop_document_generation_node(state)
        self.assertEqual(res["intent"], "stop_document_generation")
        self.assertIn("Document Generation Stopped", res["direct_response"])
        self.assertIn("Edge_Transformer_Paper", res["direct_response"])
        self.assertIn("All unfinished deliverable files", res["direct_response"])

        # File must be deleted
        self.assertFalse(file_path.exists())


if __name__ == "__main__":
    unittest.main()

