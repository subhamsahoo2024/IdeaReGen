"""
Unit tests for ProjectGraphService:
- Sandboxed isolated graph loading & saving
- Deterministic ID normalization
- Extraction upsert with provenance accumulation
- Candidate vs. Confirmed status governance
- 2-Hop subgraph retrieval
- React Flow serialization
"""
import shutil
import unittest
from pathlib import Path

from app.core.config import PROJECTS_DIR
from app.schemas.graph import (
    ExtractedEntity,
    ExtractedRelation,
    GraphExtractionPayload,
)
from app.services.graph_service import ProjectGraphService


class TestProjectGraphService(unittest.TestCase):
    def setUp(self):
        self.project_id = "test-graph-project-001"
        self.service = ProjectGraphService(self.project_id)
        # Ensure clean state
        if self.service.graph_path.exists():
            self.service.graph_path.unlink()

    def tearDown(self):
        project_dir = PROJECTS_DIR / self.project_id
        if project_dir.exists():
            shutil.rmtree(project_dir, ignore_errors=True)

    def test_normalize_id(self):
        norm = self.service._normalize_id("Technology", "YOLOv8-Nano (v1)")
        self.assertEqual(norm, "technology:yolov8_nano_v1")

        norm2 = self.service._normalize_id("Requirement", "  Offline   Operation  ")
        self.assertEqual(norm2, "requirement:offline_operation")

    def test_load_and_save_empty_graph(self):
        G = self.service.load_graph()
        self.assertEqual(G.number_of_nodes(), 0)
        self.assertTrue(self.service.graph_path.exists())

    def test_upsert_extraction_and_provenance(self):
        payload = GraphExtractionPayload(
            entities=[
                ExtractedEntity(
                    label="YOLOv8",
                    category="Technology",
                    reason_or_detail="Selected for mobile edge inference",
                ),
                ExtractedEntity(
                    label="Offline Inference",
                    category="Requirement",
                    reason_or_detail="Must execute without internet access",
                ),
            ],
            relations=[
                ExtractedRelation(
                    source_label="YOLOv8",
                    source_category="Technology",
                    relation="SATISFIES",
                    target_label="Offline Inference",
                    target_category="Requirement",
                )
            ],
        )

        # First ingestion from PDF page 3
        res = self.service.upsert_extraction(
            extraction=payload,
            source_name="system_spec.pdf",
            page_number=3,
            status="confirmed",
        )
        self.assertEqual(res["added_entities"], 2)
        self.assertEqual(res["added_relations"], 1)

        G = self.service.load_graph()
        tech_id = "technology:yolov8"
        self.assertTrue(G.has_node(tech_id))
        self.assertEqual(G.nodes[tech_id]["sources"], [{"source": "system_spec.pdf", "page": 3}])
        self.assertEqual(G.nodes[tech_id]["status"], "confirmed")

        # Second ingestion with the same entity on page 7 (should accumulate provenance without duplicating)
        payload2 = GraphExtractionPayload(
            entities=[
                ExtractedEntity(
                    label="YOLOv8",
                    category="Technology",
                )
            ],
            relations=[],
        )
        self.service.upsert_extraction(
            extraction=payload2,
            source_name="system_spec.pdf",
            page_number=7,
            status="confirmed",
        )

        G2 = self.service.load_graph()
        sources = G2.nodes[tech_id]["sources"]
        self.assertEqual(len(sources), 2)
        self.assertIn({"source": "system_spec.pdf", "page": 3}, sources)
        self.assertIn({"source": "system_spec.pdf", "page": 7}, sources)

    def test_candidate_node_governance(self):
        # AI proposal in chat staged as candidate
        payload = GraphExtractionPayload(
            entities=[
                ExtractedEntity(
                    label="SQLite + ChromaDB",
                    category="Decision",
                    reason_or_detail="AI suggested local storage combo",
                )
            ],
            relations=[],
        )
        self.service.upsert_extraction(
            extraction=payload,
            source_name="conversation",
            page_number=None,
            status="candidate",
        )

        node_id = "decision:sqlite_chromadb"
        G = self.service.load_graph()
        self.assertEqual(G.nodes[node_id]["status"], "candidate")

        # 1. Approve candidate decision
        updated = self.service.update_node_status(
            node_id=node_id,
            approved=True,
            updated_label="SQLite and ChromaDB Vector Architecture",
        )
        self.assertTrue(updated)
        G_approved = self.service.load_graph()
        self.assertEqual(G_approved.nodes[node_id]["status"], "confirmed")
        self.assertEqual(G_approved.nodes[node_id]["label"], "SQLite and ChromaDB Vector Architecture")

        # 2. Reject candidate decision (deletes node)
        deleted = self.service.update_node_status(node_id=node_id, approved=False)
        self.assertTrue(deleted)
        G_deleted = self.service.load_graph()
        self.assertFalse(G_deleted.has_node(node_id))

    def test_2_hop_subgraph_retrieval(self):
        # Build 2-hop connected graph: Tech -> Solves -> Idea -> Requires -> Requirement
        payload = GraphExtractionPayload(
            entities=[
                ExtractedEntity(label="Edge TPU", category="Technology"),
                ExtractedEntity(label="Agricultural Drone", category="ProjectIdea"),
                ExtractedEntity(label="Low Power Budget", category="Requirement"),
            ],
            relations=[
                ExtractedRelation(
                    source_label="Edge TPU",
                    source_category="Technology",
                    relation="SOLVES",
                    target_label="Agricultural Drone",
                    target_category="ProjectIdea",
                ),
                ExtractedRelation(
                    source_label="Agricultural Drone",
                    source_category="ProjectIdea",
                    relation="REQUIRES",
                    target_label="Low Power Budget",
                    target_category="Requirement",
                ),
            ],
        )
        self.service.upsert_extraction(
            extraction=payload,
            source_name="spec.pdf",
            page_number=1,
            status="confirmed",
        )

        # Query matching 'drone'
        ctx = self.service.query_subgraph_context("What drone hardware is used?", max_hops=2)
        self.assertIn("Verified Project Knowledge Graph Connections:", ctx)
        self.assertIn("Edge TPU", ctx)
        self.assertIn("Agricultural Drone", ctx)
        self.assertIn("Low Power Budget", ctx)
        self.assertIn("Source: spec.pdf, p.1", ctx)

    def test_to_react_flow(self):
        payload = GraphExtractionPayload(
            entities=[
                ExtractedEntity(label="PyTorch", category="Technology", reason_or_detail="Core framework"),
            ],
            relations=[],
        )
        self.service.upsert_extraction(payload, "note.txt", None, status="confirmed")

        rf = self.service.to_react_flow()
        self.assertIn("nodes", rf)
        self.assertIn("edges", rf)
        self.assertEqual(len(rf["nodes"]), 1)
        node = rf["nodes"][0]
        self.assertEqual(node["type"], "knowledgeNode")
        self.assertEqual(node["data"]["label"], "PyTorch")
        self.assertEqual(node["data"]["category"], "Technology")
        self.assertEqual(node["data"]["status"], "confirmed")


if __name__ == "__main__":
    unittest.main()

