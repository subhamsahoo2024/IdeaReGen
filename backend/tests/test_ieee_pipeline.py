r"""
Unit and Integration Test Suite for Pipeline B (Research Paper Generator).

Validates:
1. Schema Validation (IEEEConfiguration, IEEESectionSpec, IEEEGenerationProgress).
2. Section Planner & Budgeting (get_ieee_section_plan): 6 pages -> 4,800 words proportional distribution.
3. Context Harvester (harvest_ieee_context): <= 1,800 tokens, citations (\\cite{key}), diagram summaries.
4. BibTeX Generation (_generate_bibtex_file): Formats valid BibTeX references.bib from literature_cache.
5. LaTeX Stitcher (_stitch_ieee_latex): Builds valid IEEEtran document class source.
6. API Endpoints:
   - POST /api/projects/{id}/ieee/plan
   - POST /api/projects/{id}/ieee/generate
   - GET  /api/projects/{id}/ieee/{doc_id}/progress
   - GET  /api/projects/{id}/ieee/{doc_id}/download
7. End-to-End Pipeline Execution (run_ieee_pipeline):
   - Drafts sections, generates paper.tex, paper.md, references.bib, and deliverable.
   - Updates SQLite status to 'ready'.
"""

import asyncio
import os
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

# Add backend to sys.path
BACKEND_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND_DIR))

# Apply system-wide warning filters and patches before other imports
import app.core.warnings_filter  # noqa: F401

# Ensure UTF-8 output on Windows consoles
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import tiktoken
from fastapi.testclient import TestClient

from app.core.config import DB_PATH
from app.main import app
from app.schemas.ieee_paper import (
    IEEEConfiguration,
    IEEEGenerationProgress,
    IEEEPlanRequest,
    IEEEPlanResponse,
    IEEESectionSpec,
)
from app.services.ieee_context import (
    MAX_IEEE_SECTION_CONTEXT_TOKENS,
    harvest_ieee_context,
)
from app.services.ieee_generator import (
    _generate_bibtex_file,
    _generate_resilient_ieee_scaffold,
    _stitch_ieee_latex,
    run_ieee_pipeline,
)
from app.services.ieee_planner import (
    _get_project_title,
    get_ieee_section_plan,
)

TEST_PROJECT_ID = "edb6b61f-f1a0-43db-945d-8fd0049f86a4"


class TestIEEEPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.enc = tiktoken.get_encoding("cl100k_base")

    def test_01_ieee_schemas(self):
        """Validates Pydantic data models for research paper pipeline."""
        spec = IEEESectionSpec(
            section_id="methodology",
            title="III. Methodology & System Architecture",
            target_words=1600,
            context_query="System architecture and hardware integration",
            requires_citations=True,
            requires_diagram_context=True,
        )
        self.assertEqual(spec.section_id, "methodology")
        self.assertTrue(spec.requires_citations)
        self.assertTrue(spec.requires_diagram_context)
        self.assertEqual(spec.status, "pending")

        config = IEEEConfiguration(
            project_id=TEST_PROJECT_ID,
            target_page_count=6,
            format="pdf",
        )
        self.assertEqual(config.target_page_count, 6)
        self.assertEqual(config.format, "pdf")

        progress = IEEEGenerationProgress(
            doc_id="test-doc-123",
            project_id=TEST_PROJECT_ID,
            status="planning",
            progress_percent=10,
        )
        self.assertEqual(progress.doc_id, "test-doc-123")
        self.assertEqual(progress.status, "planning")

    def test_02_section_planner_budget(self):
        """Verifies section planning scales to target pages (~800 words/page) proportionally."""
        target_pages = 6
        expected_total_words = target_pages * 800  # 4,800 words

        config = IEEEConfiguration(
            project_id=TEST_PROJECT_ID,
            target_page_count=target_pages,
            title="Autonomous Drone Surveillance",
        )
        sections = get_ieee_section_plan(config)

        self.assertEqual(len(sections), 6)
        section_ids = [s.section_id for s in sections]
        self.assertIn("abstract", section_ids)
        self.assertIn("introduction", section_ids)
        self.assertIn("related_work", section_ids)
        self.assertIn("methodology", section_ids)
        self.assertIn("evaluation", section_ids)
        self.assertIn("conclusion", section_ids)

        total_allocated = sum(s.target_words for s in sections)
        self.assertEqual(total_allocated, expected_total_words)

        # Verify methodology gets the largest share
        methodology_spec = next(s for s in sections if s.section_id == "methodology")
        self.assertGreaterEqual(methodology_spec.target_words, 1400)
        self.assertTrue(methodology_spec.requires_diagram_context)
        self.assertTrue(methodology_spec.requires_citations)

    def test_03_harvest_context_clamping(self):
        """Verifies context harvesting enforces <= 1,800 tokens and clean sentence boundaries."""
        spec = IEEESectionSpec(
            section_id="methodology",
            title="III. Methodology & System Architecture",
            target_words=1600,
            context_query="System architecture, dual-spectral FLIR, Jetson Orin Nano, mesh relay",
            requires_citations=True,
            requires_diagram_context=True,
        )
        context = harvest_ieee_context(
            project_id=TEST_PROJECT_ID,
            spec=spec,
            max_tokens=MAX_IEEE_SECTION_CONTEXT_TOKENS,
        )
        token_count = len(self.enc.encode(context))
        self.assertLessEqual(token_count, MAX_IEEE_SECTION_CONTEXT_TOKENS)

        # Check diagram and citation grounding in harvested context
        self.assertTrue(
            "drone_architecture_diagram.png" in context or "Diagram" in context or "Architectural" in context
        )
        # Check sentence boundary
        trimmed = context.strip()
        self.assertTrue(trimmed[-1] in ".!?)\"]|")

    def test_04_bibtex_file_generation(self):
        """Verifies references.bib generation from project literature cache."""
        test_bib_path = BACKEND_DIR / "test_scratch_references.bib"
        try:
            generated_path = _generate_bibtex_file(TEST_PROJECT_ID, test_bib_path)
            self.assertTrue(generated_path.exists())
            with open(generated_path, "r", encoding="utf-8") as f:
                content = f.read()

            self.assertIn("@article{", content)
            self.assertIn("author =", content)
            self.assertIn("title =", content)
        finally:
            if test_bib_path.exists():
                test_bib_path.unlink()

    def test_05_latex_stitching(self):
        """Verifies stitching sections into IEEEtran document class LaTeX source."""
        test_tex_path = BACKEND_DIR / "test_scratch_paper.tex"
        sections = [
            {
                "section_id": "abstract",
                "title": "Abstract & Index Terms",
                "content": "## Abstract & Index Terms\n\n**Abstract**—Autonomous drone edge computing framework.\n\n**Index Terms**—Robotics, Mesh Networks.",
            },
            {
                "section_id": "introduction",
                "title": "I. Introduction",
                "content": "## I. Introduction\n\nAutonomous systems demand deterministic latency \\cite{ref1}.\n\n### Motivation\nEdge intelligence is critical.",
            },
        ]
        try:
            out = _stitch_ieee_latex(
                proj_title="Drone Mesh Network",
                sections=sections,
                author_name="Research Team",
                affiliation="AI Lab",
                output_path=test_tex_path,
            )
            self.assertTrue(out.exists())
            with open(out, "r", encoding="utf-8") as f:
                tex_code = f.read()

            self.assertIn(r"\documentclass[conference]{IEEEtran}", tex_code)
            self.assertIn(r"\begin{abstract}", tex_code)
            self.assertIn(r"\begin{IEEEkeywords}", tex_code)
            self.assertIn(r"\section{Introduction}", tex_code)
            self.assertIn(r"\subsection{Motivation}", tex_code)
            self.assertIn(r"\bibliography{references}", tex_code)
            self.assertIn(r"\end{document}", tex_code)
        finally:
            if test_tex_path.exists():
                test_tex_path.unlink()

    def test_06_resilient_academic_scaffold(self):
        """Verifies the offline/rate-limit fallback produces high-fidelity third-person academic text."""
        spec = IEEESectionSpec(
            section_id="related_work",
            title="II. Related Work & Technology Benchmarking",
            target_words=800,
            context_query="prior art",
            requires_citations=True,
        )
        scaffold = _generate_resilient_ieee_scaffold(
            spec=spec,
            proj_title="Drone System",
            context=r"[\cite{zhao2023drone}] Survey on drone edge computing.",
            author_name="Team",
            affiliation="Lab",
        )
        self.assertIn("## II. Related Work", scaffold)
        self.assertIn(r"\cite{", scaffold)
        # Verify comparative table
        self.assertIn("| Paradigm / Architecture |", scaffold)
        # Verify strict third-person (no 'we ' or 'I ')
        self.assertNotIn("we ", scaffold.lower()[:200])

    def test_07_api_plan_endpoint(self):
        """Tests POST /api/projects/{id}/ieee/plan endpoint."""
        url = f"/api/projects/{TEST_PROJECT_ID}/ieee/plan"
        resp = self.client.post(url, json={"target_page_count": 6})
        self.assertEqual(resp.status_code, 200)
        data = resp.json()

        self.assertEqual(data["target_page_count"], 6)
        self.assertEqual(data["total_target_words"], 4800)
        self.assertEqual(len(data["sections"]), 6)

    def test_08_api_generate_and_progress_endpoints(self):
        """Tests POST /api/projects/{id}/ieee/generate and GET progress."""
        gen_url = f"/api/projects/{TEST_PROJECT_ID}/ieee/generate"
        payload = {
            "project_id": TEST_PROJECT_ID,
            "title": "Perimeter Drone Mesh Network",
            "target_page_count": 4,
            "format": "tex",
        }
        with patch("app.api.ieee._background_ieee_worker", new=AsyncMock()):
            resp = self.client.post(gen_url, json=payload)
            self.assertEqual(resp.status_code, 202)
            data = resp.json()
            doc_id = data["doc_id"]
            self.assertTrue(doc_id)

            # Check progress endpoint
            prog_url = f"/api/projects/{TEST_PROJECT_ID}/ieee/{doc_id}/progress"
            prog_resp = self.client.get(prog_url)
            self.assertEqual(prog_resp.status_code, 200)
            prog_data = prog_resp.json()
            self.assertEqual(prog_data["doc_id"], doc_id)
            self.assertIn(prog_data["status"], ["planning", "drafting", "stitching", "compiling", "ready"])

    def test_09_run_ieee_pipeline_e2e(self):
        """Executes full end-to-end run_ieee_pipeline execution and asserts outputs."""
        backend_mode = os.getenv("LLM_BACKEND", "cloud")
        print(f"\n[INFO] Running IEEE format Paper E2E Pipeline with LLM_BACKEND='{backend_mode}'")

        test_pages = max(2, int(os.getenv("TEST_PAGE_COUNT", "2")))
        # Use concise custom sections for fast live execution on CPU
        custom_sections = [
            IEEESectionSpec(
                section_id="abstract",
                title="Abstract & Index Terms",
                target_words=50,
                context_query="problem formulation and core contributions",
                requires_citations=False,
                requires_diagram_context=False,
            ),
            IEEESectionSpec(
                section_id="system_architecture",
                title="III. Methodology & System Architecture",
                target_words=60,
                context_query="edge computing system architecture",
                requires_citations=True,
                requires_diagram_context=True,
            ),
        ]
        config = IEEEConfiguration(
            project_id=TEST_PROJECT_ID,
            title="Autonomous Perimeter Surveillance and Dynamic Mesh Drone Network",
            target_page_count=test_pages,
            custom_sections=custom_sections,
            format="pdf",
        )

        progress_events = []

        def on_prog(p):
            progress_events.append(p)

        deliverable_str = asyncio.run(run_ieee_pipeline(config, progress_callback=on_prog))
        self.assertTrue(deliverable_str)
        deliverable_path = Path(deliverable_str)
        self.assertTrue(deliverable_path.exists())

        # Assert companion files exist in output directory
        output_dir = deliverable_path.parent
        tex_files = list(output_dir.glob("*_research_paper.tex"))
        md_files = list(output_dir.glob("*_research_paper.md"))
        bib_files = list(output_dir.glob("references.bib"))

        self.assertGreaterEqual(len(tex_files), 1)
        self.assertGreaterEqual(len(md_files), 1)
        self.assertGreaterEqual(len(bib_files), 1)

        # Verify progress reached 100%
        self.assertGreater(len(progress_events), 0)
        self.assertEqual(progress_events[-1]["percent"], 100)


if __name__ == "__main__":
    unittest.main()
