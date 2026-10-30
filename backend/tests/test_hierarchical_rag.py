"""
Unit tests for Hierarchical (Parent-Child) RAG and Layout-Aware Ingestion Pipeline.

Verifies:
1. Layout-aware text and Markdown table extraction.
2. Breadcrumb hierarchy construction and prepend formatting on child chunks.
3. Memory-safe batching and parent document store persistence.
4. Two-stage hierarchical retrieval with parent expansion and deduplication.
5. Atomic deletion across ChromaDB and SQLite parent store.
"""

import os
import shutil
import tempfile
import unittest
import uuid
from pathlib import Path

# Set test environment to isolated temporary directory
test_temp_dir = tempfile.mkdtemp(prefix="agentic_rag_test_")
os.environ["CHROMA_DIR"] = str(Path(test_temp_dir) / "chroma_db")

from app.services.chunking import (
    ChildChunk,
    HierarchicalChunkResult,
    ParentChunk,
    build_breadcrumb_header,
    chunk_section_hierarchical,
    hierarchical_chunk_document,
    slice_text_overlapping,
)
from app.services.document_parser import (
    DocumentSection,
    ParsedDocument,
    extract_markdown_document,
    format_table_as_markdown,
    parse_structured_document,
)
from app.services.vector_store import (
    add_documents,
    add_hierarchical_documents,
    delete_artifact_chunks,
    get_parent_chunk,
    query_project,
    query_project_hierarchical,
    save_parent_chunks,
)


class TestHierarchicalRAG(unittest.TestCase):

    def setUp(self):
        self.project_id = f"test_proj_{uuid.uuid4().hex[:8]}"
        self.artifact_id = f"art_{uuid.uuid4().hex[:8]}"
        self.file_name = "distributed_consensus.pdf"

    def tearDown(self):
        pass

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(test_temp_dir, ignore_errors=True)

    def test_markdown_table_formatting(self):
        """Verify matrix of table cells formats cleanly into Markdown without word soup."""
        rows = [
            ["Model", "Accuracy", "Latency (ms)"],
            ["Qwen 2.5 3B", "84.2%", "42"],
            ["Moondream 2", "78.9%", "68"],
        ]
        md = format_table_as_markdown(rows)

        self.assertIn("| Model | Accuracy | Latency (ms) |", md)
        self.assertIn("| --- | --- | --- |", md)
        self.assertIn("| Qwen 2.5 3B | 84.2% | 42 |", md)

    def test_markdown_breadcrumb_extraction(self):
        """Verify layout parser tracks heading hierarchies into breadcrumb paths."""
        md_text = (
            "# 1. Introduction\n\n"
            "Overview of the distributed system.\n\n"
            "## 1.1 Consensus Protocol\n\n"
            "Details on Raft and Paxos implementations.\n\n"
            "# 2. Evaluation\n\n"
            "Benchmarking results on multi-core CPU nodes.\n"
        )
        temp_md_file = Path(test_temp_dir) / f"{uuid.uuid4().hex}.md"
        temp_md_file.write_text(md_text, encoding="utf-8")

        parsed = extract_markdown_document(temp_md_file)
        sections = parsed.sections

        self.assertGreaterEqual(len(sections), 3)
        self.assertEqual(sections[0].title, "1. Introduction")
        self.assertEqual(sections[0].breadcrumb, "1. Introduction")

        self.assertEqual(sections[1].title, "1.1 Consensus Protocol")
        self.assertEqual(sections[1].breadcrumb, "1. Introduction > 1.1 Consensus Protocol")

        self.assertEqual(sections[2].title, "2. Evaluation")
        self.assertEqual(sections[2].breadcrumb, "2. Evaluation")

    def test_breadcrumbs_prepended_to_child_chunks(self):
        """Verify breadcrumbs are accurately formatted and prepended to all child chunks."""
        header = build_breadcrumb_header('research_paper.pdf', "Methodology > Byzantine Fault Tolerance")
        self.assertEqual(
            header,
            "[Document: research_paper.pdf | Section: Methodology > Byzantine Fault Tolerance]"
        )

        section_content = (
            "The consensus protocol requires at least 2f + 1 nodes to tolerate f Byzantine failures. "
            "Nodes exchange cryptographically signed vote messages across peer connections. "
            "Once a quorum of votes is reached, the leader commits the state machine block."
        )

        res = chunk_section_hierarchical(
            section_title="Byzantine Fault Tolerance",
            breadcrumb="Methodology > Byzantine Fault Tolerance",
            section_content=section_content,
            artifact_id=self.artifact_id,
            file_name='research_paper.pdf',
            parent_target_size=4000,
            child_target_size=200,
            child_overlap=50,
        )

        self.assertGreaterEqual(len(res.parents), 1)
        self.assertGreaterEqual(len(res.children), 1)

        for child in res.children:
            self.assertTrue(child.embedded_text.startswith(header))
            self.assertEqual(child.parent_id, res.parents[0].id)
            self.assertEqual(child.metadata["artifact_id"], self.artifact_id)
            self.assertEqual(child.metadata["breadcrumb"], "Methodology > Byzantine Fault Tolerance")
            self.assertEqual(child.metadata["parent_id"], res.parents[0].id)

    def test_parent_store_and_hierarchical_retrieval(self):
        """
        Verify:
        1. Parent chunks are saved and retrieved by parent_id from SQLite store.
        2. Child vector hits expand to contiguous parent chunk text.
        3. Identical parent hits from overlapping children are deduplicated.
        """
        sections = [
            {
                "title": "3. Distributed Architecture",
                "breadcrumb": "Architecture > Peer-to-Peer Telemetry",
                "content": (
                    "This section details the peer-to-peer telemetry networking layer. "
                    "Each drone broadcasts heartbeat state packets over 802.11s mesh interfaces. "
                    "Packet headers contain sequence numbers, GPS coordinates, and battery capacity. "
                    "Neighbor discovery executes via periodic beacon announcements at 10 Hz."
                ),
            },
            {
                "title": "4. Failure Recovery",
                "breadcrumb": "Architecture > Failure Recovery",
                "content": (
                    "When a node ceases heartbeat broadcasts for over 500 milliseconds, "
                    "the cluster initiates an automated election protocol to elect a substitute coordinator."
                ),
            },
        ]

        # 1. Chunk document hierarchically
        chunk_res = hierarchical_chunk_document(
            sections=sections,
            artifact_id=self.artifact_id,
            file_name=self.file_name,
            parent_target_size=2000,
            child_target_size=250,
            child_overlap=50,
        )

        self.assertEqual(len(chunk_res.parents), 2)
        self.assertGreaterEqual(len(chunk_res.children), 2)

        # 2. Add to parent store and ChromaDB
        p_count, c_count = add_hierarchical_documents(self.project_id, chunk_res)
        self.assertEqual(p_count, 2)
        self.assertGreaterEqual(c_count, 2)

        # 3. Direct lookup in parent store
        p0 = chunk_res.parents[0]
        stored_p0 = get_parent_chunk(self.project_id, p0.id)
        self.assertIsNotNone(stored_p0)
        self.assertEqual(stored_p0["content"], p0.content)
        self.assertEqual(stored_p0["breadcrumb"], p0.breadcrumb)

        # 4. Two-stage hierarchical retrieval query
        results = query_project_hierarchical(
            project_id=self.project_id,
            query="drone heartbeat mesh telemetry beacon announcements",
            initial_recall_k=5,
            final_parent_k=3,
        )

        self.assertGreaterEqual(len(results), 1)
        top_match = results[0]
        # Verify parent expansion
        self.assertIn("peer-to-peer telemetry networking layer", top_match["text"])
        self.assertEqual(top_match["parent_id"], p0.id)
        self.assertEqual(top_match["breadcrumb"], "Architecture > Peer-to-Peer Telemetry")
        self.assertIn("matched_child", top_match)
        self.assertIn("score", top_match)

        # 5. Verify deduplication: no duplicate parent_ids in results
        parent_ids = [r["parent_id"] for r in results]
        self.assertEqual(len(parent_ids), len(set(parent_ids)))

    def test_atomic_deletion(self):
        """Verify deleting an artifact purges both Chroma child vectors and SQLite parent chunks."""
        sections = [{
            "title": "Quantum Error Correction",
            "breadcrumb": "Quantum > Surface Codes",
            "content": "Surface codes provide fault tolerance using 2D square lattices of physical qubits.",
        }]
        chunk_res = hierarchical_chunk_document(
            sections=sections,
            artifact_id=self.artifact_id,
            file_name="quantum.pdf",
        )
        add_hierarchical_documents(self.project_id, chunk_res)

        p_id = chunk_res.parents[0].id
        self.assertIsNotNone(get_parent_chunk(self.project_id, p_id))

        # Atomic purge
        delete_artifact_chunks(self.project_id, self.artifact_id)

        # Verify parent chunk deleted
        self.assertIsNone(get_parent_chunk(self.project_id, p_id))

        # Verify child vectors deleted
        chroma_matches = query_project(self.project_id, "surface codes lattice", n_results=5)
        self.assertEqual(len(chroma_matches), 0)


if __name__ == "__main__":
    unittest.main()
