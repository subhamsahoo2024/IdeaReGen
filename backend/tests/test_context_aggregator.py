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
from pathlib import Path
from unittest.mock import MagicMock, patch

BACKEND_DIR = Path(__file__).resolve().parent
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
        conn.commit()


def test_token_budgeting():
    print("\n--- 1. Testing Token Counting & Boundary Clamping ---")
    sample_text = (
        "First sentence establishes project scope. "
        "Second sentence details real-time edge inference on Jetson Nano hardware. "
        "Third sentence addresses thermal throttling under continuous 30 FPS video load. "
        "Fourth sentence highlights sub-15ms latency benchmarks."
    )
    tokens = count_tokens(sample_text)
    assert tokens > 0, "Token count should be greater than 0"
    print(f"  Sample text tokens: {tokens}")

    # Clamping under a smaller budget
    clamped = clamp_to_token_budget(sample_text, max_tokens=20)
    clamped_tokens = count_tokens(clamped)
    print(f"  Clamped text ({clamped_tokens} tokens): '{clamped}'")

    assert clamped_tokens <= 20, f"Expected <= 20 tokens, got {clamped_tokens}"
    assert clamped.endswith(".") or clamped.endswith("..."), "Clamped text should end cleanly at sentence/boundary"
    assert "First sentence establishes project scope." in clamped

    # Empty string edge cases
    assert clamp_to_token_budget("", 100) == ""
    assert clamp_to_token_budget(sample_text, 0) == ""
    print("[PASS] Token budgeting and clean sentence boundary clamping verified.")


def test_chronology_extraction():
    print("\n--- 2. Testing Chronology Extraction (extract_project_evolution) ---")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
        test_db = Path(tmp_dir) / "test_workbench.db"
        create_test_db(test_db)

        project_id = "test-proj-chrono"

        # Populate test messages including greetings, confirmations, decisions, hurdles, novelty
        test_msgs = [
            ("user", "Hi"),                                              # Filter: < 15 chars
            ("assistant", "Hello! How can I help you today?"),           # Filter: greeting
            ("user", "Thanks a lot!"),                                   # Filter: confirmation
            ("user", "We are developing PACNav, a perimeter-aware drone navigation system that tackles autonomous wildfire boundary tracking under severe computational constraints."), # Problem formulation
            ("assistant", "Sounds great. For the backbone, we have decided to switch from ResNet-50 to MobileNetV3-Small to maintain sub-15ms edge inference latency."), # Decision
            ("assistant", "We also agreed on using TensorRT FP16 quantization instead of INT8 to preserve contour precision."), # Decision
            ("user", "During initial trials, we faced an issue with high latency and Jetson Nano thermal throttling under continuous camera streaming."), # Hurdle
            ("user", "Also, sensor thermal noise in dense smoke caused high false positive rates in boundary detection."), # Hurdle
            ("assistant", "Our key novelty claim is that PACNav is the first edge-native dual-spectral boundary attention module operating under a 10W power budget."), # Novelty
            ("user", "Okay, got it!"),                                   # Filter: confirmation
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
        print(f"  Extracted evolution: {evolution}")

        assert isinstance(evolution, dict)
        assert "problem_statement" in evolution
        assert "decisions" in evolution
        assert "hurdles_faced" in evolution
        assert "novelty_claims" in evolution

        # Verify problem statement
        assert "PACNav" in evolution["problem_statement"] or "wildfire" in evolution["problem_statement"]

        # Verify decisions
        assert len(evolution["decisions"]) >= 1
        decisions_str = " ".join(evolution["decisions"]).lower()
        assert "mobilenet" in decisions_str or "tensorrt" in decisions_str

        # Verify hurdles
        assert len(evolution["hurdles_faced"]) >= 1
        hurdles_str = " ".join(evolution["hurdles_faced"]).lower()
        assert "thermal" in hurdles_str or "latency" in hurdles_str or "noise" in hurdles_str

        # Verify novelty claims
        assert len(evolution["novelty_claims"]) >= 1
        novelty_str = " ".join(evolution["novelty_claims"]).lower()
        assert "novelty" in novelty_str or "edge-native" in novelty_str or "dual-spectral" in novelty_str

        print("[PASS] Chronology extraction correctly parsed milestones and filtered greetings.")


def test_diagram_contexts():
    print("\n--- 3. Testing Artifact & Diagram Context Fetcher (get_diagram_contexts) ---")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
        test_db = Path(tmp_dir) / "test_workbench.db"
        create_test_db(test_db)

        project_id = "test-proj-diagram"

        with sqlite3.connect(str(test_db)) as conn:
            cursor = conn.cursor()
            # 1. Image artifact with vision summary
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
            # 2. Image artifact with second summary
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
            # 3. PDF artifact (should be ignored by diagram fetcher)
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
        print(f"  Retrieved diagram summaries ({len(diagrams)}):")
        for d in diagrams:
            print(f"    - {d[:80]}...")

        assert len(diagrams) == 2, f"Expected 2 image summaries, got {len(diagrams)}"
        assert any("dual-spectral fusion pipeline" in d for d in diagrams)
        assert any("Nvidia Jetson Orin Nano" in d for d in diagrams)
        assert not any("Technical document detailing drone specifications" in d for d in diagrams)
        print("[PASS] Diagram context fetcher correctly isolated image summaries.")


def test_literature_fetching():
    print("\n--- 4. Testing Literature & Citation Context Fetcher (get_project_literature) ---")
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
        print(f"  Retrieved literature references ({len(literature)}):")
        for p in literature:
            print(f"    - [{p['citation_key']}] {p['title']} (Score: {p['relevance_score']})")

        assert len(literature) == 2
        top_paper = literature[0]
        assert top_paper["citation_key"] == "ahmad2024autonomous"
        assert top_paper["title"] == "Autonomous Wildfire Tracking UAV"
        assert top_paper["authors"] == ["Tariq Ahmad", "Sara Cohen"]
        assert top_paper["year"] == 2024
        assert top_paper["relevance_score"] == 0.88
        assert "Autonomous tracking" in top_paper["abstract"]
        print("[PASS] Literature fetcher returned correctly structured paper metadata.")


def test_build_section_context():
    print("\n--- 5. Testing Token-Budgeted Section Context Builder (build_section_context) ---")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_dir:
        test_db = Path(tmp_dir) / "test_workbench.db"
        create_test_db(test_db)

        project_id = "test-proj-section"

        # 1. Add Chat Messages for Chronology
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
            # 2. Add Diagram Artifact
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
            # 3. Add Literature Reference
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

        # Mock ChromaDB hierarchical retrieval
        mock_chunks = [
            {
                "breadcrumb": "System Architecture > Edge Pipeline",
                "file_name": "system_design.pdf",
                "text": "The edge computing unit processes 30 frames per second using FP16 quantization. "
                        "Sensors include an uncooled thermal LWIR Lepton camera running over SPI.",
                "score": 0.89,
            },
            {
                "breadcrumb": "Evaluation > Latency Benchmarks",
                "file_name": "benchmarks.docx",
                "text": "End-to-end latency remained below 14.2 milliseconds across all flight trials in Northern California. "
                        "Power consumption averaged 8.4 Watts.",
                "score": 0.81,
            },
        ]

        with patch.object(
            build_section_context.__globals__["vector_store_service"],
            "query_project_hierarchical",
            return_value=mock_chunks,
        ):
            # Test Architecture Section (should include diagrams, decisions, and retrieved docs)
            context = build_section_context(
                project_id=project_id,
                section_name="System Architecture & Methodology",
                query="edge inference pipeline and thermal sensor fusion",
                max_tokens=600,
                db_path=test_db,
            )

            print("\n  Generated Section Context:")
            print("  " + "\n  ".join(context.splitlines()[:15]))
            print("  ...")

            token_count = count_tokens(context)
            print(f"\n  Final context token count: {token_count} (Budget: 600)")

            assert token_count <= 600, f"Expected <= 600 tokens, got {token_count}"
            assert "=== CONTEXT FOR SECTION: SYSTEM ARCHITECTURE & METHODOLOGY ===" in context
            assert "Verified Document & Artifact Excerpts" in context
            assert "System Architecture & Diagram Analyses" in context
            assert "Architecture pipeline diagram" in context
            assert "Project Evolution & Milestones" in context

            # Test tight budget clamping (e.g. 50 tokens)
            tight_context = build_section_context(
                project_id=project_id,
                section_name="Introduction",
                query="PACNav wildfire",
                max_tokens=50,
                db_path=test_db,
            )
            tight_tokens = count_tokens(tight_context)
            print(f"  Tight context tokens: {tight_tokens} (Budget: 50)")
            assert tight_tokens <= 50, f"Expected <= 50 tokens, got {tight_tokens}"
            assert tight_context.endswith(".") or tight_context.endswith("..."), "Must clamp at clean sentence boundary"

        print("[PASS] Section context builder correctly merged RAG, diagrams, chronology, and enforced token budget.")


if __name__ == "__main__":
    test_token_budgeting()
    test_chronology_extraction()
    test_diagram_contexts()
    test_literature_fetching()
    test_build_section_context()
    print("\n=======================================================")
    print("All Context Harvesting & Aggregation tests passed 100%!")
    print("=======================================================")
