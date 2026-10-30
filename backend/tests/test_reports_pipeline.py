"""
Comprehensive Verification and Test Suite for Pipeline A (Project Report Generator).

Validates:
1. Pydantic Data Models (ReportConfiguration, ChapterSpec, ReportGenerationStatus).
2. Report Planner (generate_report_plan, word budget allocation at 450 words/page).
3. Context Harvester (harvest_chapter_context, 1,800 token clamping, diagrams, literature, retrospective).
4. End-to-End Pipeline Runner (run_report_pipeline, sequential chapter drafting, stitching, disk output).
5. FastAPI REST API Endpoints (/plan, /generate, /{doc_id}/progress, /{doc_id}/download).
"""

import asyncio
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

# Add backend to sys.path
BACKEND_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND_DIR))

# Apply system-wide warning filters and patches before other imports
import app.core.warnings_filter  # noqa: F401

# Ensure UTF-8 output
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import tiktoken
from fastapi.testclient import TestClient

from app.core.config import DB_PATH
from app.db.database import async_session_factory
from app.db.models import GeneratedDocument, Project
from app.main import app
from app.schemas.report import (
    ChapterSpec,
    ReportConfiguration,
    ReportGenerationStatus,
    ReportPlanRequest,
    ReportPlanResponse,
)
from app.services.context_aggregator import count_tokens
from app.services.report_context import (
    MAX_CHAPTER_CONTEXT_TOKENS,
    harvest_chapter_context,
)
from app.services.report_generator import run_report_pipeline
from app.services.report_planner import (
    STANDARD_CHAPTER_REGISTRY,
    generate_report_plan,
)

# Test active project ID from Phase 5
TEST_PROJECT_ID = "edb6b61f-f1a0-43db-945d-8fd0049f86a4"


class TestReportPipelineModelsAndPlanner(unittest.TestCase):
    """Unit tests for Pydantic data models and section planner agent."""

    def test_chapter_spec_model(self):
        spec = ChapterSpec(
            chapter_id="system_architecture",
            title="3. System Architecture & Detailed Component Design",
            target_words=1080,
            context_query="System architecture dual-spectral pipeline",
            include_diagrams=True,
            include_literature=False,
            status="pending",
        )
        self.assertEqual(spec.chapter_id, "system_architecture")
        self.assertTrue(spec.include_diagrams)
        self.assertEqual(spec.status, "pending")

    def test_report_configuration_model(self):
        config = ReportConfiguration(
            project_id=TEST_PROJECT_ID,
            title="Custom Report Title",
            target_page_count=8,
            format="md",
            include_executive_summary=True,
            include_table_of_contents=True,
        )
        self.assertEqual(config.target_page_count, 8)
        self.assertEqual(config.format, "md")

    def test_report_planner_allocation(self):
        target_pages = 10
        expected_words = target_pages * 450  # 4,500 words
        config = ReportConfiguration(
            project_id=TEST_PROJECT_ID,
            target_page_count=target_pages,
        )
        chapters = generate_report_plan(config)

        self.assertEqual(len(chapters), len(STANDARD_CHAPTER_REGISTRY))
        total_allocated = sum(c.target_words for c in chapters)

        # Allow slight rounding variation (within 50 words)
        self.assertAlmostEqual(total_allocated, expected_words, delta=50)

        # Check chapter IDs
        chapter_ids = [c.chapter_id for c in chapters]
        self.assertIn("executive_summary", chapter_ids)
        self.assertIn("system_architecture", chapter_ids)
        self.assertIn("retrospective", chapter_ids)

        # Verify include_diagrams on system_architecture
        arch_spec = next(c for c in chapters if c.chapter_id == "system_architecture")
        self.assertTrue(arch_spec.include_diagrams)

        # Verify include_literature on literature_benchmark
        lit_spec = next(c for c in chapters if c.chapter_id == "literature_benchmark")
        self.assertTrue(lit_spec.include_literature)


class TestReportContextHarvester(unittest.TestCase):
    """Unit tests for harvest_chapter_context and token budget clamping."""

    def test_context_clamping_under_1800_tokens(self):
        spec = ChapterSpec(
            chapter_id="system_architecture",
            title="3. System Architecture & Detailed Component Design",
            target_words=1080,
            context_query="Dual-spectral sensor fusion, edge computing, flight control, and mesh telemetry",
            include_diagrams=True,
            include_literature=True,
        )

        context = harvest_chapter_context(
            project_id=TEST_PROJECT_ID,
            spec=spec,
            max_tokens=MAX_CHAPTER_CONTEXT_TOKENS,
        )

        enc = tiktoken.get_encoding("cl100k_base")
        actual_tokens = len(enc.encode(context))

        self.assertLessEqual(
            actual_tokens,
            MAX_CHAPTER_CONTEXT_TOKENS,
            f"Context exceeded token limit! {actual_tokens} > {MAX_CHAPTER_CONTEXT_TOKENS}",
        )

        # Boundary check: must not end in severed word
        trimmed = context.rstrip()
        last_char = trimmed[-1] if trimmed else ""
        self.assertIn(last_char, ".!?)\"]|\n")

    def test_retrospective_chat_context_extraction(self):
        spec = ChapterSpec(
            chapter_id="retrospective",
            title="6. Engineering Retrospective, Hurdles Overcome & Future Directions",
            target_words=450,
            context_query="Engineering hurdles, bottlenecks, unexpected bugs, decisions",
            include_diagrams=False,
            include_literature=False,
        )

        context = harvest_chapter_context(
            project_id=TEST_PROJECT_ID,
            spec=spec,
            max_tokens=MAX_CHAPTER_CONTEXT_TOKENS,
        )

        self.assertTrue(len(context) > 20)
        enc = tiktoken.get_encoding("cl100k_base")
        self.assertLessEqual(len(enc.encode(context)), MAX_CHAPTER_CONTEXT_TOKENS)


class TestReportPipelineEndToEnd(unittest.TestCase):
    """Integration test running run_report_pipeline and validating outputs."""

    def test_run_report_pipeline_execution(self):
        backend_mode = os.getenv("LLM_BACKEND", "cloud")
        print(f"\n[INFO] Running Project Report E2E Pipeline with LLM_BACKEND='{backend_mode}'")

        progress_events = []

        def on_progress(p):
            progress_events.append(p)

        test_pages = max(2, int(os.getenv("TEST_PAGE_COUNT", "2")))
        # Use a lightweight 2-chapter specification for fast live test execution on local CPU
        custom_chapters = [
            ChapterSpec(
                chapter_id="system_architecture",
                title="System Architecture & Detailed Component Design",
                target_words=50,
                context_query="system architecture dual-spectral mesh pipeline",
                include_diagrams=True,
                include_literature=False,
            ),
            ChapterSpec(
                chapter_id="retrospective",
                title="Engineering Retrospective & Limitations",
                target_words=50,
                context_query="engineering hurdles thermal throttling edge computing",
                include_diagrams=False,
                include_literature=False,
            ),
        ]
        config = ReportConfiguration(
            project_id=TEST_PROJECT_ID,
            title="Autonomous Perimeter Surveillance and Dynamic Mesh Drone Network",
            target_page_count=test_pages,  # Lightweight target for fast test execution
            custom_chapters=custom_chapters,
            format="md",
        )

        deliverable_path = asyncio.run(
            run_report_pipeline(
                config=config,
                progress_callback=on_progress,
            )
        )

        self.assertTrue(os.path.exists(deliverable_path))
        self.assertTrue(deliverable_path.endswith(".md"))

        with open(deliverable_path, "r", encoding="utf-8") as f:
            content = f.read()

        # Check required structural elements
        self.assertIn("Table of Contents", content)
        self.assertIn("System Architecture", content)
        self.assertIn("Engineering Retrospective", content)
        self.assertGreater(len(content.split()), 50)

        # Check progress events
        steps = [p.get("step") for p in progress_events]
        self.assertIn("planning", steps)
        self.assertIn("drafting", steps)
        self.assertIn("stitching", steps)
        self.assertIn("ready", steps)


class TestReportsAPIRouter(unittest.TestCase):
    """Integration tests for FastAPI /api/projects/{project_id}/reports routes."""

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def test_plan_endpoint(self):
        resp = self.client.post(
            f"/api/projects/{TEST_PROJECT_ID}/reports/plan",
            json={"target_page_count": 8},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["project_id"], TEST_PROJECT_ID)
        self.assertEqual(data["target_page_count"], 8)
        self.assertEqual(data["total_target_words"], 8 * 450)
        self.assertTrue(len(data["chapters"]) >= 6)

    def test_plan_endpoint_nonexistent_project_returns_404(self):
        resp = self.client.post(
            "/api/projects/non-existent-proj-id-9999/reports/plan",
            json={"target_page_count": 5},
        )
        self.assertEqual(resp.status_code, 404)

    def test_generate_and_progress_flow(self):
        # 1. Enqueue generation with mocked background worker to prevent synchronous test blockage
        with patch("app.api.reports._background_report_worker", new=AsyncMock()):
            gen_resp = self.client.post(
                f"/api/projects/{TEST_PROJECT_ID}/reports/generate",
                json={
                    "project_id": TEST_PROJECT_ID,
                    "title": "API Drone System Report",
                    "target_page_count": 3,
                    "format": "md",
                },
            )
            self.assertEqual(gen_resp.status_code, 202)
            gen_data = gen_resp.json()
            doc_id = gen_data["doc_id"]
            self.assertTrue(doc_id)

            # 2. Check progress endpoint
            prog_resp = self.client.get(
                f"/api/projects/{TEST_PROJECT_ID}/reports/{doc_id}/progress"
            )
            self.assertEqual(prog_resp.status_code, 200)
            prog_data = prog_resp.json()
            self.assertEqual(prog_data["doc_id"], doc_id)
            self.assertIn(prog_data["status"], ("planning", "drafting", "stitching", "ready"))

    def test_progress_unknown_doc_returns_404(self):
        resp = self.client.get(
            f"/api/projects/{TEST_PROJECT_ID}/reports/unknown-doc-id-0000/progress"
        )
        self.assertEqual(resp.status_code, 404)

    def test_download_unknown_doc_returns_404(self):
        resp = self.client.get(
            f"/api/projects/{TEST_PROJECT_ID}/reports/unknown-doc-id-0000/download"
        )
        self.assertEqual(resp.status_code, 404)


if __name__ == "__main__":
    unittest.main()
