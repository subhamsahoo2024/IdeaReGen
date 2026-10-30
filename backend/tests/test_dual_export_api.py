"""
Automated Test for FastAPI Dual-Format Download Endpoints:
- GET /api/projects/{project_id}/documents/{doc_id}/download?format=pdf
- GET /api/projects/{project_id}/documents/{doc_id}/download?format=docx
"""

import asyncio
import os
import sys
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.storage import ensure_project_storage
from app.db.database import async_session_factory, init_db
from app.db.models import GeneratedDocument, Project
from app.export.compiler import compile_dual_deliverables
from app.main import app

SAMPLE_PAPER_MD = r"""# Swarm UAV Cooperative Surveillance Network

## Abstract
This paper presents a robust mesh networking framework for cooperative aerial surveillance. **Index Terms**—UAVs, ad-hoc networks, distributed robotics.

## I. System Overview
The objective function for cooperative state tracking is given by:

\begin{equation}
\mathcal{J} = \sum_{i=1}^N \|\mathbf{x}_i(t) - \mathbf{x}_{\text{ref}}\|^2
\end{equation}

## II. Benchmark Results
Experimental metrics across standard benchmark environments:

| Protocol | Throughput (Mbps) | Latency (ms) | Packet Loss (%) |
| :--- | :--- | :--- | :--- |
| **Proposed Mesh** | 42.5 | 14.2 | 0.8% |
| Ad-Hoc 802.11s | 18.0 | 48.6 | 6.5% |
| Central Base | 22.4 | 36.1 | 4.2% |
"""


class TestDualExportAPI(unittest.TestCase):
    """Test suite for downloading dual-format PDF and DOCX files from the REST API."""

    @classmethod
    def setUpClass(cls):
        asyncio.run(cls._setup_data())
        cls.client = TestClient(app)

    @classmethod
    async def _setup_data(cls):
        await init_db()
        cls.project_id = "test-proj-phase6-export"
        cls.doc_id = "test-doc-phase6-dual"

        _, output_dir = ensure_project_storage(cls.project_id)
        cls.safe_title = "Swarm_UAV_Surveillance"

        results = compile_dual_deliverables(
            content=SAMPLE_PAPER_MD,
            doc_type="ieee",
            title="Swarm UAV Cooperative Surveillance Network",
            output_dir=output_dir,
            safe_title=cls.safe_title,
            project_id=cls.project_id,
        )

        pdf_path = results["pdf"][0]

        async with async_session_factory() as session:
            p = await session.scalar(select(Project).where(Project.id == cls.project_id))
            if not p:
                p = Project(
                    id=cls.project_id,
                    title="Phase 6 Verification Project",
                    target_type="ieee",
                    description="Testing dual PDF & DOCX export",
                )
                session.add(p)

            d = await session.scalar(select(GeneratedDocument).where(GeneratedDocument.id == cls.doc_id))
            if not d:
                d = GeneratedDocument(
                    id=cls.doc_id,
                    project_id=cls.project_id,
                    title=cls.safe_title,
                    doc_type="ieee",
                    format="pdf",
                    page_count=results["pdf"][1],
                    file_path=str(pdf_path),
                    status="ready",
                )
                session.add(d)
            else:
                d.file_path = str(pdf_path)
                d.status = "ready"

            await session.commit()

    def test_download_pdf(self):
        res_pdf = self.client.get(f"/api/projects/{self.project_id}/documents/{self.doc_id}/download?format=pdf")
        self.assertEqual(res_pdf.status_code, 200)
        self.assertIn("application/pdf", res_pdf.headers.get("content-type", ""))
        self.assertTrue(res_pdf.content.startswith(b"%PDF-"))
        self.assertGreater(len(res_pdf.content), 5000)

    def test_download_docx(self):
        res_docx = self.client.get(f"/api/projects/{self.project_id}/documents/{self.doc_id}/download?format=docx")
        self.assertEqual(res_docx.status_code, 200)
        self.assertIn("wordprocessingml.document", res_docx.headers.get("content-type", ""))
        self.assertTrue(res_docx.content.startswith(b"PK\x03\x04"))
        self.assertGreater(len(res_docx.content), 5000)

    def test_download_default(self):
        res_default = self.client.get(f"/api/projects/{self.project_id}/documents/{self.doc_id}/download")
        self.assertEqual(res_default.status_code, 200)
        self.assertIn("application/pdf", res_default.headers.get("content-type", ""))


if __name__ == "__main__":
    unittest.main()
