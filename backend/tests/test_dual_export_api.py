"""
Automated Test for FastAPI Dual-Format Download Endpoints:
- GET /api/projects/{project_id}/documents/{doc_id}/download?format=pdf
- GET /api/projects/{project_id}/documents/{doc_id}/download?format=docx
"""

import asyncio
import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

# Ensure UTF-8 output
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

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


async def setup_test_data():
    await init_db()
    project_id = "test-proj-phase6-export"
    doc_id = "test-doc-phase6-dual"

    _, output_dir = ensure_project_storage(project_id)
    safe_title = "Swarm_UAV_Surveillance"

    # Pre-compile dual deliverables
    results = compile_dual_deliverables(
        content=SAMPLE_PAPER_MD,
        doc_type="ieee",
        title="Swarm UAV Cooperative Surveillance Network",
        output_dir=output_dir,
        safe_title=safe_title,
        project_id=project_id,
    )

    pdf_path = results["pdf"][0]

    async with async_session_factory() as session:
        # Check project
        p = await session.scalar(select(Project).where(Project.id == project_id))
        if not p:
            p = Project(
                id=project_id,
                title="Phase 6 Verification Project",
                target_type="ieee",
                description="Testing dual PDF & DOCX export",
            )
            session.add(p)

        # Check doc
        d = await session.scalar(select(GeneratedDocument).where(GeneratedDocument.id == doc_id))
        if not d:
            d = GeneratedDocument(
                id=doc_id,
                project_id=project_id,
                title=safe_title,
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

    return project_id, doc_id, safe_title


def main():
    print("=== Testing FastAPI Dual Export Endpoints ===")
    project_id, doc_id, safe_title = asyncio.run(setup_test_data())

    client = TestClient(app)

    # 1. Download as PDF
    print("\n1. Testing GET download with format=pdf...")
    res_pdf = client.get(f"/api/projects/{project_id}/documents/{doc_id}/download?format=pdf")
    print(f"  Response status: {res_pdf.status_code}")
    print(f"  Content-Type: {res_pdf.headers.get('content-type')}")
    print(f"  Content-Length: {len(res_pdf.content):,} bytes")
    assert res_pdf.status_code == 200, f"Expected 200, got {res_pdf.status_code}"
    assert "application/pdf" in res_pdf.headers.get("content-type", ""), "Wrong content-type for PDF!"
    assert res_pdf.content.startswith(b"%PDF-"), "Invalid PDF binary signature!"
    assert len(res_pdf.content) > 5000, "PDF content too small!"
    print("  [PASS] PDF download endpoint returned valid binary PDF.")

    # 2. Download as DOCX
    print("\n2. Testing GET download with format=docx...")
    res_docx = client.get(f"/api/projects/{project_id}/documents/{doc_id}/download?format=docx")
    print(f"  Response status: {res_docx.status_code}")
    print(f"  Content-Type: {res_docx.headers.get('content-type')}")
    print(f"  Content-Length: {len(res_docx.content):,} bytes")
    assert res_docx.status_code == 200, f"Expected 200, got {res_docx.status_code}"
    assert "wordprocessingml.document" in res_docx.headers.get("content-type", ""), "Wrong content-type for DOCX!"
    assert res_docx.content.startswith(b"PK\x03\x04"), "Invalid DOCX binary signature (ZIP header)!"
    assert len(res_docx.content) > 5000, "DOCX content too small!"
    print("  [PASS] DOCX download endpoint returned valid binary Word document.")

    # 3. Download without format query param (defaults to doc.format)
    print("\n3. Testing GET download without format param...")
    res_default = client.get(f"/api/projects/{project_id}/documents/{doc_id}/download")
    assert res_default.status_code == 200
    assert "application/pdf" in res_default.headers.get("content-type", "")
    print("  [PASS] Default download returned primary deliverable.")

    print("\n[SUCCESS] All Dual-Format API Export Endpoints Verified Successfully!")


if __name__ == "__main__":
    main()

