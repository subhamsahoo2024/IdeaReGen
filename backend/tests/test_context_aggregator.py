"""
Comprehensive Test Suite for Context Harvesting and Aggregation Layer.
Tests:
1. Chronology Extraction (extract_project_evolution):
   - Filtering short greetings & confirmations (< 15 chars).
   - Extraction of problem statement, architecture decisions, hurdles, and novelty claims.
2. Artifact & Diagram Context Fetcher (get_diagram_contexts):
   - Querying image artifacts and extracting vision analysis summaries.
3. Literature & Citation Context Fetcher (get_project_literature):
   - Extracting verified papers with citation keys, authors, year, abstract, and relevance score.
4. Token-Budgeted Section Context Builder (build_section_context):
   - Querying hierarchical vector storage.
   - Appending relevant diagram and chronology contexts.
   - Clamping strictly under max_tokens at clean sentence boundaries.
"""

import os
import sys
import tempfile
import sqlite3
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.db.models import ChatMessage, ProjectArtifact, LiteratureReference
from app.services.context_aggregator import (
    extract_project_evolution,
    get_diagram_contexts,
    get_project_literature,
    build_section_context,
    count_tokens,
    clamp_to_token_budget,
    ContextAggregator,
)


def create_test_db(db_path: Path):
    """Initializes SQLite tables for testing context harvesting."""
    with sqlite3.connect(str(db_path)) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                description TEXT,
                target_type TEXT DEFAULT 'report',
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
                venue TEXT,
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
        conn.commit()


class TestContextAggregator(unittest.TestCase):
    """Unit and integration tests for context harvesting & aggregation."""

    def test_token_budgeting(self):
        """Test token counting and clean sentence boundary clamping."""
        sample_text = (
            "First sentence establishes project scope. "
            "Second sentence details real-time edge inference on Jetson Nano hardware. "
            "Third sentence addresses thermal throttling under continuous 30 FPS video load. "
            "Fourth sentence highlights sub-15ms latency benchmarks."
        )
        tokens = count_tokens(sample_text)
        self.assertGreater(tokens, 0, "Token count should be greater than 0")

        clamped = clamp_to_token_budget(sample_text, max_tokens=20)
        clamped_tokens = count_tokens(clamped)

        self.assertLessEqual(clamped_tokens, 20)
        self.assertTrue(clamped.endswith(".") or clamped.endswith("..."), "Clamped text should end cleanly at sentence/boundary")
        self.assertIn("First sentence establishes project scope.", clamped)

        # Empty string edge cases
        self.assertEqual(clamp_to_token_budget("", 100), "")
        self.assertEqual(clamp_to_token_budget(sample_text, 0), "")

    def test_chronology_extraction(self):
        """Test chronology parsing, greeting filters, and milestone categorizations."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
            test_db = Path(tmp_dir) / "test_workbench.db"
            create_test_db(test_db)

            project_id = "test-proj-chrono"

            test_msgs = [
                ("user", "Hi"),
                ("assistant", "Hello! How can I help you today?"),
                ("user", "Thanks a lot!"),
                ("user", "We are developing PACNav, a perimeter-aware drone navigation system that tackles autonomous wildfire boundary tracking under severe computational constraints."),
                ("assistant", "Sounds great. For the backbone, we have decided to switch from ResNet-50 to MobileNetV3-Small to maintain sub-15ms edge inference latency."),
                ("assistant", "We also agreed on using TensorRT FP16 quantization instead of INT8 to preserve contour precision."),
                ("user", "During initial trials, we faced an issue with high latency and Jetson Nano thermal throttling under continuous camera streaming."),
                ("user", "Also, sensor thermal noise in dense smoke caused high false positive rates in boundary detection."),
                ("assistant", "Our key novelty claim is that PACNav is the first edge-native dual-spectral boundary attention module operating under a 10W power budget."),
                ("user", "Okay, got it!"),
            ]

            with sqlite3.connect(str(test_db)) as conn:
                cursor = conn.cursor()
                for role, content in test_msgs:
                    cursor.execute(
                        "INSERT INTO chat_messages (project_id, role, content) VALUES (?, ?, ?)",
                        (project_id, role, content),
                    )
                conn.commit()

            evolution = extract_project_evolution(project_id, db_path=test_db)

            self.assertIsInstance(evolution, dict)
            self.assertIn("problem_statement", evolution)
            self.assertIn("decisions", evolution)
            self.assertIn("hurdles_faced", evolution)
            self.assertIn("novelty_claims", evolution)

            self.assertTrue("PACNav" in evolution["problem_statement"] or "wildfire" in evolution["problem_statement"])
            self.assertGreaterEqual(len(evolution["decisions"]), 1)
            decisions_str = " ".join(evolution["decisions"]).lower()
            self.assertTrue("mobilenet" in decisions_str or "tensorrt" in decisions_str)

            self.assertGreaterEqual(len(evolution["hurdles_faced"]), 1)
            hurdles_str = " ".join(evolution["hurdles_faced"]).lower()
            self.assertTrue("thermal" in hurdles_str or "latency" in hurdles_str or "noise" in hurdles_str)

            self.assertGreaterEqual(len(evolution["novelty_claims"]), 1)
            novelty_str = " ".join(evolution["novelty_claims"]).lower()
            self.assertTrue("novelty" in novelty_str or "edge-native" in novelty_str or "dual-spectral" in novelty_str)

    def test_diagram_contexts(self):
        """Test artifact & diagram context fetcher isolating image summaries."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
            test_db = Path(tmp_dir) / "test_workbench.db"
            create_test_db(test_db)

            project_id = "test-proj-diagram"

            with sqlite3.connect(str(test_db)) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    """
                    INSERT INTO project_artifacts (id, project_id, file_name, file_type, file_path, file_size, summary)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        "art-1",
                        project_id,
                        "pipeline_architecture.png",
                        "image",
                        "/path/to/pipeline_architecture.png",
                        "450 KB",
                        "Flowchart illustrating the dual-spectral fusion pipeline: thermal input and RGB video feed into MobileNetV3 backbone, followed by spatio-temporal boundary attention.",
                    ),
                )
                cursor.execute(
                    """
                    INSERT INTO project_artifacts (id, project_id, file_name, file_type, file_path, file_size, summary)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        "art-2",
                        project_id,
                        "hardware_deployment.jpg",
                        "image",
                        "/path/to/hardware_deployment.jpg",
                        "1.2 MB",
                        "Hardware block diagram showing Nvidia Jetson Orin Nano connected to FLIR Lepton 3.5 thermal sensor via SPI.",
                    ),
                )
                cursor.execute(
                    """
                    INSERT INTO project_artifacts (id, project_id, file_name, file_type, file_path, file_size, summary)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        "art-3",
                        project_id,
                        "specifications.pdf",
                        "pdf",
                        "/path/to/specifications.pdf",
                        "2.1 MB",
                        "Technical document detailing drone specifications.",
                    ),
                )
                conn.commit()

            diagrams = get_diagram_contexts(project_id, db_path=test_db)
            self.assertEqual(len(diagrams), 2)
            self.assertTrue(any("dual-spectral fusion pipeline" in d for d in diagrams))
            self.assertTrue(any("Nvidia Jetson Orin Nano" in d for d in diagrams))
            self.assertFalse(any("Technical document detailing drone specifications" in d for d in diagrams))

    def test_literature_fetching(self):
        """Test literature & citation context fetcher returning structured references."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
            test_db = Path(tmp_dir) / "test_workbench.db"
            create_test_db(test_db)

            project_id = "test-proj-lit"

            with sqlite3.connect(str(test_db)) as conn:
                cursor = conn.cursor()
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
                        "Autonomous tracking using thermal edge models.",
                        0.88,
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
                        "CVPR",
                        "Lightweight segmentation on mobile hardware.",
                        0.74,
                        "semantic_scholar",
                    ),
                )
                conn.commit()

            literature = get_project_literature(project_id, db_path=test_db)
            self.assertEqual(len(literature), 2)
            top_paper = literature[0]
            self.assertEqual(top_paper["citation_key"], "ahmad2024autonomous")
            self.assertEqual(top_paper["title"], "Autonomous Wildfire Tracking UAV")
            self.assertEqual(top_paper["authors"], ["Tariq Ahmad", "Sara Cohen"])
            self.assertEqual(top_paper["year"], 2024)
            self.assertEqual(top_paper["relevance_score"], 0.88)
            self.assertIn("Autonomous tracking", top_paper["abstract"])

    def test_build_section_context(self):
        """Test section context building aggregating RAG, diagrams, chronology with token clamping."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
            test_db = Path(tmp_dir) / "test_workbench.db"
            create_test_db(test_db)

            project_id = "test-proj-section"

            with sqlite3.connect(str(test_db)) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "INSERT INTO chat_messages (project_id, role, content) VALUES (?, ?, ?)",
                    (project_id, "user", "We are developing PACNav, a perimeter tracking drone system for wildfire fronts."),
                )
                cursor.execute(
                    "INSERT INTO chat_messages (project_id, role, content) VALUES (?, ?, ?)",
                    (project_id, "assistant", "We decided to implement MobileNetV3-Small with TensorRT FP16 quantization."),
                )
                cursor.execute(
                    "INSERT INTO chat_messages (project_id, role, content) VALUES (?, ?, ?)",
                    (project_id, "user", "We ran into an issue with thermal throttling on the Jetson Orin Nano under continuous 30 FPS load."),
                )
                cursor.execute(
                    """
                    INSERT INTO project_artifacts (id, project_id, file_name, file_type, file_path, file_size, summary)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        "art-diag-1",
                        project_id,
                        "architecture_flow.png",
                        "image",
                        "/uploads/architecture_flow.png",
                        "300 KB",
                        "Architecture pipeline diagram: thermal frames flow to MobileNet backbone and boundary tracker.",
                    ),
                )
                cursor.execute(
                    """
                    INSERT INTO literature_cache
                    (id, project_id, citation_key, title, authors, year, abstract, relevance_score, source)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        "lit-sec-1",
                        project_id,
                        "ahmad2024pacnav",
                        "PACNav Wildfire Perimeter Tracking",
                        '["T. Ahmad"]',
                        2024,
                        "Real-time edge tracking benchmark.",
                        0.92,
                        "arxiv",
                    ),
                )
                conn.commit()

            mock_chunks = [
                {
                    "breadcrumb": "System Architecture > Edge Pipeline",
                    "file_name": "system_design.pdf",
                    "text": "The edge computing unit processes 30 frames per second using FP16 quantization. "
                            "Sensors include an uncooled thermal LWIR Lepton camera running over SPI.",
                    "score": 0.89,
                },
                {
                    "breadcrumb": "Hardware Bill of Materials > Compute",
                    "file_name": "hardware_specs.txt",
                    "text": "Nvidia Jetson Orin Nano 8GB operating at 15W MAXN power profile.",
                    "score": 0.82,
                },
            ]

            with patch("app.services.context_aggregator.vector_store_service.query_project_hierarchical", return_value=mock_chunks):
                context = build_section_context(
                    project_id=project_id,
                    section_name="System Architecture & Methodology",
                    query="edge inference architecture hardware",
                    max_tokens=600,
                    db_path=test_db,
                )

                token_count = count_tokens(context)
                self.assertLessEqual(token_count, 600)
                self.assertIn("=== CONTEXT FOR SECTION: SYSTEM ARCHITECTURE & METHODOLOGY ===", context)
                self.assertIn("Verified Document & Artifact Excerpts", context)
                self.assertIn("System Architecture & Diagram Analyses", context)
                self.assertIn("Architecture pipeline diagram", context)
                self.assertIn("Project Evolution & Milestones", context)

                tight_context = build_section_context(
                    project_id=project_id,
                    section_name="Introduction",
                    query="PACNav wildfire",
                    max_tokens=50,
                    db_path=test_db,
                )
                tight_tokens = count_tokens(tight_context)
                self.assertLessEqual(tight_tokens, 50)
                self.assertTrue(tight_context.endswith(".") or tight_context.endswith("..."))


if __name__ == "__main__":
    unittest.main()
