"""
Comprehensive Test Suite for Section-by-Section Document Synthesis Engine.

Validates:
1. SynthesisState structure & properties.
2. outline_planner_node for both Research Paper and Report document types with word allocations.
3. section_drafter_node context harvesting, citation enforcement (\\cite{...}), and diagram ingestion.
4. stitcher_node contiguous document assembly, front-matter, and bibliography.
5. Conditional edge loop routing in LangGraph.
6. run_document_synthesis async progress generator yielding real-time updates.
"""
import asyncio
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.agents.synthesis_graph import (
    SynthesisState,
    outline_planner_node,
    section_drafter_node,
    stitcher_node,
    should_continue_drafting,
    create_synthesis_graph,
    run_document_synthesis,
)


def create_test_project_db(db_path: Path):
    """Sets up SQLite database with project, chat messages, image artifacts, and literature."""
    with sqlite3.connect(str(db_path)) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                description TEXT,
                target_type TEXT DEFAULT 'ieee',
                status TEXT DEFAULT 'active'
            );
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                attached_files TEXT DEFAULT '[]',
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS project_artifacts (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL,
                file_name TEXT NOT NULL,
                file_path TEXT NOT NULL,
                file_type TEXT NOT NULL,
                file_size INTEGER DEFAULT 0,
                status TEXT DEFAULT 'ready',
                summary TEXT DEFAULT '',
                uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS literature_cache (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL,
                citation_key TEXT,
                title TEXT NOT NULL,
                authors TEXT NOT NULL,
                year INTEGER,
                venue TEXT DEFAULT 'arXiv',
                abstract TEXT,
                doi TEXT,
                url TEXT,
                bibtex TEXT,
                relevance_score REAL,
                category TEXT DEFAULT 'methodology',
                source TEXT DEFAULT 'arxiv',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        cursor.execute(
            """
            INSERT OR REPLACE INTO projects (id, title, description, target_type)
            VALUES (?, ?, ?, ?);
            """,
            (
                "test-synthesis-proj",
                "PACNav: Perimeter-Aware Autonomous Control for Wildfire UAVs",
                "Edge-AI quadcopter surveillance network using dual-spectral sensor fusion and mesh telemetry.",
                "ieee",
            ),
        )
        cursor.execute(
            """
            INSERT INTO chat_messages (project_id, role, content)
            VALUES (?, ?, ?), (?, ?, ?);
            """,
            (
                "test-synthesis-proj",
                "user",
                "We need to implement a dual-spectral optical and thermal sensor payload with MobileNetV3 on NVIDIA Jetson Orin Nano.",
                "test-synthesis-proj",
                "assistant",
                "Confirmed. I recommend using LWIR FLIR Lepton 3.5 along with Sony IMX477, paired with Kalman filtered boundary tracking.",
            ),
        )
        cursor.execute(
            """
            INSERT OR REPLACE INTO project_artifacts (id, project_id, file_name, file_path, file_type, summary)
            VALUES (?, ?, ?, ?, ?, ?);
            """,
            (
                "art_diagram_1",
                "test-synthesis-proj",
                "drone_architecture_diagram.png",
                str(db_path.parent / "drone_architecture_diagram.png"),
                "image",
                "Architecture diagram illustrating dual-spectral sensor fusion pipeline connected to NVIDIA Jetson Orin Nano over MIPI-CSI.",
            ),
        )
        cursor.execute(
            """
            INSERT OR REPLACE INTO literature_cache (id, project_id, title, authors, year, citation_key, bibtex, abstract, relevance_score, source)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                "lit_1",
                "test-synthesis-proj",
                "Autonomous Perimeter Surveillance With Adaptive Drone Swarms",
                "Tariq Ahmad, Sara Cohen",
                2024,
                "ahmad2024autonomous",
                "@article{ahmad2024autonomous, title={Autonomous Perimeter Surveillance With Adaptive Drone Swarms}, author={Ahmad, Tariq and Cohen, Sara}, year={2024}}",
                "Multi-agent UAV tracking of volatile physical boundaries using distributed MPC.",
                0.92,
                "arxiv",
            ),
        )
        conn.commit()


class TestSynthesisGraph(unittest.TestCase):
    def test_outline_planner(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
            test_db = Path(tmp_dir) / "workbench.db"
            create_test_project_db(test_db)

            ieee_state: SynthesisState = {
                "project_id": "test-synthesis-proj",
                "document_type": "ieee",
                "target_page_count": 4,
            }
            with patch("app.agents.synthesis_graph.DB_PATH", test_db):
                output = outline_planner_node(ieee_state)

            outline = output["sections_outline"]
            self.assertEqual(len(outline), 6)
            titles = [s["title"] for s in outline]
            self.assertIn("Title & Abstract", titles[0])
            self.assertIn("I. Introduction", titles[1])
            self.assertIn("II. Related Work", titles[2])
            self.assertIn("III. Methodology & System Architecture", titles[3])
            self.assertIn("IV. Evaluation Setup & Expected Metrics", titles[4])
            self.assertIn("V. Conclusion & Future Work", titles[5])

            total_words = sum(s["target_words"] for s in outline)
            self.assertTrue(1900 <= total_words <= 2100)

            report_state: SynthesisState = {
                "project_id": "test-synthesis-proj",
                "document_type": "report",
                "target_page_count": 6,
            }
            with patch("app.agents.synthesis_graph.DB_PATH", test_db):
                rep_output = outline_planner_node(report_state)

            rep_outline = rep_output["sections_outline"]
            self.assertEqual(len(rep_outline), 6)
            rep_titles = [s["title"] for s in rep_outline]
            self.assertIn("Executive Summary", rep_titles[0])
            self.assertIn("1. Introduction", rep_titles[1])
            self.assertIn("2. System Architecture", rep_titles[2])

            rep_total_words = sum(s["target_words"] for s in rep_outline)
            self.assertTrue(2850 <= rep_total_words <= 3150)

    def test_section_drafter_and_stitcher(self):
        async def run_async():
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
                test_db = Path(tmp_dir) / "workbench.db"
                create_test_project_db(test_db)

                state: SynthesisState = {
                    "project_id": "test-synthesis-proj",
                    "document_type": "ieee",
                    "target_page_count": 2,
                }
                with patch("app.agents.synthesis_graph.DB_PATH", test_db):
                    planned = outline_planner_node(state)
                state.update(planned)

                async def mock_llm_ainvoke(messages):
                    prompt_str = " ".join([getattr(m, "content", "") for m in messages])
                    if "Methodology" in prompt_str:
                        return MagicMock(content="## Methodology\n\nWe implement MobileNetV3-Small with dual-spectral sensor fusion.")
                    elif "Related Work" in prompt_str:
                        return MagicMock(content="## Related Work\n\nPrior studies \\cite{ahmad2024autonomous} established baselines.\n\n### Comparative Novelty Matrix\n| Model | Latency | Sensor |\n|---|---|---|\n| Baseline | 45ms | RGB |\n| PACNav | 14ms | Dual-spectral |")
                    return MagicMock(content="## Section\n\nRigorous academic text with technical depth and \\cite{ahmad2024autonomous}.")

                mock_llm = MagicMock()
                mock_llm.ainvoke = AsyncMock(side_effect=mock_llm_ainvoke)

                with patch("app.agents.synthesis_graph.DB_PATH", test_db), \
                     patch("app.services.context_aggregator.DB_PATH", test_db), \
                     patch("app.agents.synthesis_graph.get_llm", return_value=mock_llm), \
                     patch("app.agents.synthesis_graph.get_fallback_llm", return_value=mock_llm):

                    draft_0 = await section_drafter_node(state)
                    state.update(draft_0)
                    self.assertEqual(state["current_section_index"], 1)
                    self.assertEqual(len(state["completed_sections"]), 1)
                    self.assertIn("Title & Abstract", state["completed_sections"][0]["title"])

                    state["current_section_index"] = 2
                    draft_2 = await section_drafter_node(state)
                    state.update(draft_2)
                    related_sec = state["completed_sections"][-1]
                    self.assertIn("Related Work", related_sec["title"])
                    content = related_sec["content"]
                    self.assertIn("\\cite{", content)
                    self.assertTrue("Novelty Matrix" in content or "Comparative" in content)

                    state["current_section_index"] = 3
                    draft_3 = await section_drafter_node(state)
                    state.update(draft_3)
                    method_sec = state["completed_sections"][-1]
                    self.assertIn("Methodology", method_sec["title"])
                    method_content = method_sec["content"]
                    self.assertTrue("MobileNet" in method_content or "dual-spectral" in method_content)

                    stitch_output = stitcher_node(state)
                    final_doc = stitch_output["final_document"]
                    self.assertGreater(len(final_doc), 300)
                    self.assertIn("# PACNav: Perimeter-Aware Autonomous Control for Wildfire UAVs", final_doc)
                    self.assertIn("References", final_doc)
                    self.assertIn("ahmad2024autonomous", final_doc)

        asyncio.run(run_async())

    def test_routing_edge(self):
        mock_outline = [
            {"section_id": "s1", "title": "S1", "target_words": 100, "context_query": "q1", "status": "pending"},
            {"section_id": "s2", "title": "S2", "target_words": 100, "context_query": "q2", "status": "pending"},
        ]
        state_continuing: SynthesisState = {
            "current_section_index": 1,
            "sections_outline": mock_outline,
        }
        self.assertEqual(should_continue_drafting(state_continuing), "section_drafter")

        state_done: SynthesisState = {
            "current_section_index": 2,
            "sections_outline": mock_outline,
        }
        self.assertEqual(should_continue_drafting(state_done), "stitcher")

    def test_run_document_synthesis_progress(self):
        async def run_async():
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
                test_db = Path(tmp_dir) / "workbench.db"
                create_test_project_db(test_db)

                mock_llm = MagicMock()
                mock_llm.ainvoke = AsyncMock(
                    return_value=MagicMock(
                        content="## Section\n\nSynthesized content with \\cite{ahmad2024autonomous} and experimental metrics."
                    )
                )

                updates = []
                with patch("app.agents.synthesis_graph.DB_PATH", test_db), \
                     patch("app.services.context_aggregator.DB_PATH", test_db), \
                     patch("app.agents.synthesis_graph.get_llm", return_value=mock_llm), \
                     patch("app.agents.synthesis_graph.get_fallback_llm", return_value=mock_llm):

                    async for progress in run_document_synthesis(
                        project_id="test-synthesis-proj",
                        document_type="ieee",
                        target_page_count=1,
                    ):
                        updates.append(progress)

                self.assertGreaterEqual(len(updates), 5)
                self.assertEqual(updates[0]["status"], "planning")
                self.assertEqual(updates[-1]["status"], "completed")
                self.assertEqual(updates[-1]["progress_percent"], 100)
                self.assertIn("PACNav", updates[-1]["final_document"])

        asyncio.run(run_async())


if __name__ == "__main__":
    unittest.main()
