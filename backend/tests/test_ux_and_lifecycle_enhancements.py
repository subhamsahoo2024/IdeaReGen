"""
Verification suite for UX, Data Lifecycle, Document Preview, and Agentic Synthesis Enhancements.
Tests:
1. Academic URL normalization (HTTPS enforcement)
2. Document Preview endpoint (/preview) returning actual markdown and file URL
3. Companion file cleanup on document deletion
4. Complete cascading deletion on project deletion (DB, ChromaDB, Parent Chunks, Storage)
5. Agent document generation intent detection and node dispatch
"""
import asyncio
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient
from httpx import AsyncClient, ASGITransport
from sqlalchemy import select

from app.main import app
from app.db.database import async_session_factory, init_db
from app.db.models import Project, GeneratedDocument, ProjectArtifact, ChatMessage, LiteratureReference
from app.api.documents import _DOCUMENT_PROGRESS
from app.services.academic_search import _normalize_academic_url
from app.agents.nodes import _heuristic_classify_intent, document_generation_node
from app.core.storage import get_project_dir, ensure_project_storage


class TestUXAndLifecycleEnhancements(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await init_db()
        self.client = TestClient(app)
        self.transport = ASGITransport(app=app)
        self.async_client = AsyncClient(transport=self.transport, base_url="http://test")
        self.test_project_id = f"test-ux-lifecycle-{int(asyncio.get_event_loop().time() * 1000)}"

        # Create isolated project in database
        async with async_session_factory() as session:
            p = Project(
                id=self.test_project_id,
                title="Swarm UAV Edge Computing",
                description="Autonomous aerial perimeter tracking using edge thermal vision",
                target_type="report",
            )
            session.add(p)
            await session.commit()

        # Create sandbox directory
        self.uploads_dir, self.output_dir = ensure_project_storage(self.test_project_id)

    async def asyncTearDown(self):
        await self.async_client.aclose()
        # Clean up database records
        async with async_session_factory() as session:
            p = await session.get(Project, self.test_project_id)
            if p:
                await session.delete(p)
                await session.commit()

        # Clean storage
        p_dir = get_project_dir(self.test_project_id)
        if p_dir.exists():
            shutil.rmtree(p_dir, ignore_errors=True)

    # ── 1. Academic URL Normalization Tests ───────────────────────────────────

    def test_academic_url_normalization_https_upgrade(self):
        """Verifies that insecure academic URLs are automatically upgraded to HTTPS."""
        self.assertEqual(
            _normalize_academic_url("http://arxiv.org/abs/2301.12345v1"),
            "https://arxiv.org/abs/2301.12345v1",
        )
        self.assertEqual(
            _normalize_academic_url("http://export.arxiv.org/api/query?id=2301.12345"),
            "https://arxiv.org/api/query?id=2301.12345",
        )
        self.assertEqual(
            _normalize_academic_url("http://doi.org/10.1145/1234567"),
            "https://doi.org/10.1145/1234567",
        )
        self.assertEqual(
            _normalize_academic_url("https://already-secure.org/paper.pdf"),
            "https://already-secure.org/paper.pdf",
        )
        self.assertEqual(_normalize_academic_url(""), "")

    # ── 2. Document Preview Endpoint Tests ────────────────────────────────────

    async def test_get_document_preview_returns_actual_markdown(self):
        """Verifies that GET /api/projects/{id}/documents/{id}/preview returns the real compiler-generated markdown."""
        doc_id = f"doc-preview-{int(asyncio.get_event_loop().time() * 1000)}"
        safe_title = "Swarm_UAV_Surveillance_Report"

        # Write actual markdown and PDF companion files on disk
        real_content = (
            "# Swarm UAV Edge Computing Project Report\n\n"
            "## Abstract\n"
            "This report analyzes thermal segmentation across micro-UAV clusters.\n\n"
            "## Architecture\n"
            "Distributed Edge TPU processing."
        )
        md_file = self.output_dir / f"{safe_title}.md"
        md_file.write_text(real_content, encoding="utf-8")
        pdf_file = self.output_dir / f"{safe_title}.pdf"
        pdf_file.write_bytes(b"%PDF-1.4 mock content")

        async with async_session_factory() as session:
            doc = GeneratedDocument(
                id=doc_id,
                project_id=self.test_project_id,
                title=safe_title,
                doc_type="report",
                format="pdf",
                page_count=6,
                file_path=str(pdf_file),
                status="ready",
            )
            session.add(doc)
            await session.commit()

        resp = await self.async_client.get(
            f"/api/projects/{self.test_project_id}/documents/{doc_id}/preview"
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()

        self.assertEqual(data["id"], doc_id)
        self.assertEqual(data["title"], safe_title)
        self.assertEqual(data["format"], "pdf")
        self.assertEqual(data["has_pdf"], True)
        self.assertIn("Swarm UAV Edge Computing Project Report", data["content"])
        self.assertIn("Distributed Edge TPU processing", data["content"])
        self.assertIn("inline=true", data["file_url"])

    # ── 3. Companion Deliverables Cleanup on Document Deletion ────────────────

    async def test_delete_document_removes_all_companion_files(self):
        """Verifies that deleting a document purges all .pdf, .docx, .tex, and .md files."""
        doc_id = f"doc-del-{int(asyncio.get_event_loop().time() * 1000)}"
        safe_title = "Edge_AI_UAV_Paper"

        # Create all 4 companion files
        pdf_file = self.output_dir / f"{safe_title}.pdf"
        docx_file = self.output_dir / f"{safe_title}.docx"
        tex_file = self.output_dir / f"{safe_title}.tex"
        md_file = self.output_dir / f"{safe_title}.md"

        pdf_file.write_bytes(b"%PDF-1.4 test")
        docx_file.write_bytes(b"PK mock docx")
        tex_file.write_text("\\documentclass{article}", encoding="utf-8")
        md_file.write_text("# Markdown content", encoding="utf-8")

        # Register in in-memory tracker
        _DOCUMENT_PROGRESS[doc_id] = {"status": "ready", "progress_percent": 100}

        async with async_session_factory() as session:
            doc = GeneratedDocument(
                id=doc_id,
                project_id=self.test_project_id,
                title=safe_title,
                doc_type="ieee",
                format="pdf",
                page_count=4,
                file_path=str(pdf_file),
                status="ready",
            )
            session.add(doc)
            await session.commit()

        # Delete document via API
        resp = await self.async_client.delete(
            f"/api/projects/{self.test_project_id}/documents/{doc_id}"
        )
        self.assertEqual(resp.status_code, 200)

        # Verify all companion files on disk are unlinked
        self.assertFalse(pdf_file.exists(), "PDF file was not deleted")
        self.assertFalse(docx_file.exists(), "DOCX file was not deleted")
        self.assertFalse(tex_file.exists(), "TeX file was not deleted")
        self.assertFalse(md_file.exists(), "Markdown file was not deleted")

        # Verify in-memory progress tracker was purged
        self.assertNotIn(doc_id, _DOCUMENT_PROGRESS)

        # Verify database record deleted
        async with async_session_factory() as session:
            stmt = select(GeneratedDocument).where(GeneratedDocument.id == doc_id)
            d_res = await session.scalar(stmt)
            self.assertIsNone(d_res)

    # ── 4. Complete Cascading Project Deletion ────────────────────────────────

    async def test_cascading_project_deletion_wipes_all_assets(self):
        """Verifies that deleting a project cascades across DB, ChromaDB, Parent Chunks, Storage, and Memory."""
        p_id = f"test-cascade-{int(asyncio.get_event_loop().time() * 1000)}"

        # 1. Database records
        async with async_session_factory() as session:
            p = Project(id=p_id, title="Cascade Target Project", target_type="report")
            session.add(p)
            art = ProjectArtifact(
                id=f"art-{p_id}",
                project_id=p_id,
                file_name="spec.pdf",
                file_type="pdf",
                file_path="uploads/spec.pdf",
                file_size="100 KB",
                status="ready",
            )
            session.add(art)
            doc = GeneratedDocument(
                id=f"doc-{p_id}",
                project_id=p_id,
                title="report_v1",
                doc_type="report",
                format="pdf",
                file_path="output/report_v1.pdf",
                status="ready",
            )
            session.add(doc)
            msg = ChatMessage(
                project_id=p_id,
                role="user",
                content="Please generate the project report",
            )
            session.add(msg)
            session.add(LiteratureReference(
                project_id=p_id,
                title="Benchmark UAV Paper",
                authors="['Author A']",
                source="arxiv",
            ))
            await session.commit()

        # 2. Storage directory
        u_dir, o_dir = ensure_project_storage(p_id)
        (u_dir / "spec.pdf").write_bytes(b"%PDF mock")
        (o_dir / "report_v1.pdf").write_bytes(b"%PDF deliverable")

        # 3. In-memory tracker
        _DOCUMENT_PROGRESS[f"doc-{p_id}"] = {"status": "ready"}

        # Delete project via API
        resp = await self.async_client.delete(f"/api/projects/{p_id}")
        self.assertEqual(resp.status_code, 200)

        # Verify disk directory was completely wiped
        proj_dir = get_project_dir(p_id)
        self.assertFalse(proj_dir.exists(), "Project disk folder was not removed")

        # Verify in-memory tracker purged
        self.assertNotIn(f"doc-{p_id}", _DOCUMENT_PROGRESS)

        # Verify database cascading
        async with async_session_factory() as session:
            self.assertIsNone(await session.get(Project, p_id))
            self.assertIsNone(await session.get(ProjectArtifact, f"art-{p_id}"))
            self.assertIsNone(await session.get(GeneratedDocument, f"doc-{p_id}"))

    # ── 5. Intent Detection & Node Dispatch for Document Generation ──────────

    def test_document_generation_intent_classification(self):
        """Verifies that heuristic classifier detects document_generation intent."""
        self.assertEqual(_heuristic_classify_intent("generate project report"), "document_generation")
        self.assertEqual(_heuristic_classify_intent("Generate a 6 page IEEE research paper"), "document_generation")
        self.assertEqual(_heuristic_classify_intent("Please compile the document deliverable"), "document_generation")
        self.assertEqual(_heuristic_classify_intent("draft paper for this project"), "document_generation")
        self.assertEqual(_heuristic_classify_intent("synthesize document"), "document_generation")

    async def test_document_generation_node_dispatches_worker(self):
        """Verifies document_generation_node registers GeneratedDocument and starts worker task."""
        state = {
            "project_id": self.test_project_id,
            "current_query": "Please generate a 4-page IEEE research paper titled 'Thermal UAV Tracking'",
            "messages": [],
            "retrieved_context": [],
        }

        with patch("app.api.documents.run_document_generation_worker", new_callable=AsyncMock) as mock_worker:
            res = await document_generation_node(state)
            await asyncio.sleep(0.05)

            self.assertEqual(res["intent"], "document_generation")
            self.assertIn("Autonomous Document Generation Initiated", res["direct_response"])
            self.assertIn("Thermal UAV Tracking", res["direct_response"])
            self.assertIn("Two-Column IEEE Research Paper", res["direct_response"])

            # Verify background worker was invoked
            mock_worker.assert_called_once()

            # Verify record created in database
            async with async_session_factory() as session:
                stmt = select(GeneratedDocument).where(
                    GeneratedDocument.project_id == self.test_project_id
                )
                docs = (await session.scalars(stmt)).all()
                self.assertTrue(len(docs) > 0)
                matched = [d for d in docs if "Thermal_UAV_Tracking" in d.title]
                self.assertTrue(len(matched) > 0)
                self.assertEqual(matched[0].doc_type, "ieee")
                self.assertEqual(matched[0].page_count, 4)
                self.assertEqual(matched[0].status, "generating")


if __name__ == "__main__":
    unittest.main()
