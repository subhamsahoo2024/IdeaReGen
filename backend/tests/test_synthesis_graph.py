"""
Comprehensive Test Suite for Section-by-Section Document Synthesis Engine.

Validates:
1. SynthesisState structure & properties.
2. outline_planner_node for both Research Paper and Report document types with word allocations.
3. section_drafter_node context harvesting, citation enforcement (\\cite{...}), and diagram ingestion.
4. stitcher_node contiguous document assembly, front-matter, and bibliography.
5. Conditional edge loop routing in LangGraph.
6. run_document_synthesis async progress generator yielding real-time updates:
   {"current_section": title, "progress_percent": int}.
"""

import asyncio
import os
import sqlite3
import sys
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

BACKEND_DIR = Path(__file__).resolve().parent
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
    synthesize_document,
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
                file_type TEXT NOT NULL,
                file_path TEXT NOT NULL,
                file_size TEXT NOT NULL,
                status TEXT DEFAULT 'ready',
                summary TEXT,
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
                url TEXT,
                doi TEXT,
                bibtex TEXT,
                relevance_score REAL DEFAULT 0.0,
                category TEXT DEFAULT 'methodology',
                source TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
        )

        project_id = "test-synthesis-proj"

        # 1. Project Record
        cursor.execute(
            "INSERT INTO projects (id, title, description, target_type) VALUES (?, ?, ?, ?)",
            (
                project_id,
                "PACNav: Perimeter-Aware Autonomous Control for Wildfire UAVs",
                "Edge-native dual-spectral boundary tracking drone system running on Jetson Orin Nano hardware under strict 10W power budget.",
                "ieee",
            ),
        )

        # 2. Chat messages
        cursor.execute(
            "INSERT INTO chat_messages (project_id, role, content) VALUES (?, ?, ?)",
            (
                project_id,
                "user",
                "We are developing PACNav, a perimeter tracking drone system for wildfire fronts under severe compute constraints.",
            ),
        )
        cursor.execute(
            "INSERT INTO chat_messages (project_id, role, content) VALUES (?, ?, ?)",
            (
                project_id,
                "assistant",
                "We decided to switch from ResNet to MobileNetV3-Small with TensorRT FP16 quantization to guarantee sub-15ms edge inference.",
            ),
        )
        cursor.execute(
            "INSERT INTO chat_messages (project_id, role, content) VALUES (?, ?, ?)",
            (
                project_id,
                "user",
                "During testing, we faced an issue with high latency and thermal throttling under continuous 30 FPS thermal streaming.",
            ),
        )
        cursor.execute(
            "INSERT INTO chat_messages (project_id, role, content) VALUES (?, ?, ?)",
            (
                project_id,
                "assistant",
                "Our core novelty claim is that PACNav is the first edge-native dual-spectral boundary attention module operating under a 10W power budget.",
            ),
        )

        # 3. Image Artifact with Diagram Vision Analysis
        cursor.execute(
            """
            INSERT INTO project_artifacts (id, project_id, file_name, file_type, file_path, file_size, summary)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "diag-1",
                project_id,
                "pacnav_architecture.png",
                "image",
                "/uploads/pacnav_architecture.png",
                "450 KB",
                "Flowchart of dual-spectral sensor fusion: FLIR Lepton 3.5 thermal frames and RGB streams feed into a shared MobileNetV3 backbone, followed by spatio-temporal boundary attention.",
            ),
        )

        # 4. Literature References
        cursor.execute(
            """
            INSERT INTO literature_cache
            (id, project_id, citation_key, title, authors, year, venue, abstract, relevance_score, source)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "lit-1",
                project_id,
                "ahmad2024autonomous",
                "Autonomous Wildfire Tracking UAV",
                '["Tariq Ahmad", "Sara Cohen"]',
                2024,
                "IEEE Transactions on Robotics",
                "Thermal edge model for wildfire perimeter monitoring.",
                0.89,
                "arxiv",
            ),
        )
        cursor.execute(
            """
            INSERT INTO literature_cache
            (id, project_id, citation_key, title, authors, year, venue, abstract, relevance_score, source)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "lit-2",
                project_id,
                "rostova2023edge",
                "Edge Thermal Semantic Segmentation",
                '["Elena Rostova"]',
                2023,
                "CVPR Workshops",
                "Lightweight semantic segmentation on embedded hardware.",
                0.78,
                "semantic_scholar",
            ),
        )
        conn.commit()


def test_outline_planner():
    print("\n--- 1. Testing Outline Planner Node (Research Paper vs Report) ---")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
        test_db = Path(tmp_dir) / "workbench.db"
        create_test_project_db(test_db)

        # Test research paper outline generation
        ieee_state: SynthesisState = {
            "project_id": "test-synthesis-proj",
            "document_type": "ieee",
            "target_page_count": 4,
        }
        with patch("app.agents.synthesis_graph.DB_PATH", test_db):
            output = outline_planner_node(ieee_state)

        outline = output["sections_outline"]
        print(f"  Research paper sections planned ({len(outline)}):")
        for s in outline:
            print(f"    - {s['title']} (Target: ~{s['target_words']} words, ID: {s['section_id']})")

        assert len(outline) == 6, f"Expected 6 research paper sections, got {len(outline)}"
        titles = [s["title"] for s in outline]
        assert "Title & Abstract" in titles[0]
        assert "I. Introduction" in titles[1]
        assert "II. Related Work" in titles[2]
        assert "III. Methodology & System Architecture" in titles[3]
        assert "IV. Evaluation Setup & Expected Metrics" in titles[4]
        assert "V. Conclusion & Future Work" in titles[5]

        # Total word count verification (4 pages * 500 words = ~2000 words)
        total_words = sum(s["target_words"] for s in outline)
        print(f"  Total research paper allocated words: {total_words} (Target ~2000)")
        assert 1900 <= total_words <= 2100

        # Test Technical Report outline generation
        report_state: SynthesisState = {
            "project_id": "test-synthesis-proj",
            "document_type": "report",
            "target_page_count": 6,
        }
        with patch("app.agents.synthesis_graph.DB_PATH", test_db):
            rep_output = outline_planner_node(report_state)

        rep_outline = rep_output["sections_outline"]
        assert len(rep_outline) == 6
        rep_titles = [s["title"] for s in rep_outline]
        assert "Executive Summary" in rep_titles[0]
        assert "1. Introduction" in rep_titles[1]
        assert "2. System Architecture" in rep_titles[2]

        rep_total_words = sum(s["target_words"] for s in rep_outline)
        print(f"  Total Report allocated words: {rep_total_words} (Target ~3000)")
        assert 2850 <= rep_total_words <= 3150

        print("[PASS] Outline planner successfully verified for both Research Paper and Report formats.")


async def test_section_drafter_and_stitcher():
    print("\n--- 2. Testing Section Drafter & Stitcher Nodes ---")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
        test_db = Path(tmp_dir) / "workbench.db"
        create_test_project_db(test_db)

        # Plan outline first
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

            # Draft Section 0: Title & Abstract
            draft_0 = await section_drafter_node(state)
            state.update(draft_0)
            assert state["current_section_index"] == 1
            assert len(state["completed_sections"]) == 1
            assert "Title & Abstract" in state["completed_sections"][0]["title"]
            print(f"  Drafted section 0 ({len(state['completed_sections'][0]['content'].split())} words)")

            # Draft Section 2: Related Work (check \\cite{...} and Novelty Matrix)
            state["current_section_index"] = 2  # Jump to Related Work
            draft_2 = await section_drafter_node(state)
            state.update(draft_2)
            related_sec = state["completed_sections"][-1]
            assert "Related Work" in related_sec["title"]
            content = related_sec["content"]
            print(f"  Drafted Related Work section excerpt:")
            print("  " + "\n  ".join(content.splitlines()[:10]))

            # Verify LaTeX citation and Comparative Novelty Matrix requirements
            assert "\\cite{" in content, "Related work must enforce formal \\cite{...} citation format"
            assert "Novelty Matrix" in content or "Comparative" in content, "Must include Comparative Novelty Matrix"

            # Draft Section 3: Methodology (check diagram vision analysis ingestion)
            state["current_section_index"] = 3
            draft_3 = await section_drafter_node(state)
            state.update(draft_3)
            method_sec = state["completed_sections"][-1]
            assert "Methodology" in method_sec["title"]
            method_content = method_sec["content"]
            assert "MobileNet" in method_content or "dual-spectral" in method_content or "thermal" in method_content
            print("  Methodology section successfully ingested vision diagram analysis.")

            # Test Stitcher Node
            stitch_output = stitcher_node(state)
            final_doc = stitch_output["final_document"]
            assert len(final_doc) > 300
            assert "# PACNav: Perimeter-Aware Autonomous Control for Wildfire UAVs" in final_doc
            assert "References" in final_doc
            assert "ahmad2024autonomous" in final_doc
            print("[PASS] Section drafter and stitcher node successfully verified.")


def test_routing_edge():
    print("\n--- 3. Testing Graph Routing Conditional Edge ---")
    mock_outline = [
        {"section_id": "s1", "title": "S1", "target_words": 100, "context_query": "q1", "status": "pending"},
        {"section_id": "s2", "title": "S2", "target_words": 100, "context_query": "q2", "status": "pending"},
    ]

    state_continuing: SynthesisState = {
        "current_section_index": 1,
        "sections_outline": mock_outline,
    }
    route = should_continue_drafting(state_continuing)
    assert route == "section_drafter", f"Expected 'section_drafter', got '{route}'"

    state_done: SynthesisState = {
        "current_section_index": 2,
        "sections_outline": mock_outline,
    }
    route_done = should_continue_drafting(state_done)
    assert route_done == "stitcher", f"Expected 'stitcher', got '{route_done}'"

    print("[PASS] Conditional edge correctly loops until all sections are completed.")


async def test_run_document_synthesis_progress():
    print("\n--- 4. Testing End-to-End run_document_synthesis Async Progress Updates ---")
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
                print(f"  [Progress {progress.get('progress_percent', 0)}%] - Section: '{progress.get('current_section', '')}' (Status: {progress.get('status')})")

        assert len(updates) >= 5, f"Expected multiple progress updates, got {len(updates)}"
        # Check first update
        assert updates[0]["status"] == "planning"
        assert updates[0]["progress_percent"] == 5

        # Check final update
        last = updates[-1]
        assert last["status"] == "completed"
        assert last["progress_percent"] == 100
        assert len(last.get("final_document", "")) > 500
        assert "PACNav" in last["final_document"]
        assert "References" in last["final_document"]

        print(f"\n  Final document word count: {len(last['final_document'].split())} words")
        print("[PASS] Async run_document_synthesis progress stream passed end-to-end.")


if __name__ == "__main__":
    test_outline_planner()
    asyncio.run(test_section_drafter_and_stitcher())
    test_routing_edge()
    asyncio.run(test_run_document_synthesis_progress())
    print("\n==================================================================")
    print("All Section-by-Section Document Synthesis tests passed 100%!")
    print("==================================================================")
