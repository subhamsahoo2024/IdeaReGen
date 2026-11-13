"""
Integration tests for Knowledge Graph FastAPI endpoints:
- GET /api/projects/{project_id}/graph
- POST /api/projects/{project_id}/graph/extract
- PATCH /api/projects/{project_id}/graph/nodes/{node_id}
- DELETE /api/projects/{project_id}/graph/nodes/{node_id}
"""
import shutil
import unittest
from starlette.testclient import TestClient

from app.core.config import PROJECTS_DIR
from app.main import app
from app.schemas.graph import ExtractedEntity, ExtractedRelation, GraphExtractionPayload
from app.services.graph_service import ProjectGraphService


class TestKnowledgeGraphAPI(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.project_id = "test-graph-api-proj-999"
        self.service = ProjectGraphService(self.project_id)
        if self.service.graph_path.exists():
            self.service.graph_path.unlink()

    def tearDown(self):
        proj_dir = PROJECTS_DIR / self.project_id
        if proj_dir.exists():
            shutil.rmtree(proj_dir, ignore_errors=True)

    def test_get_empty_graph(self):
        resp = self.client.get(f"/api/projects/{self.project_id}/graph")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn("nodes", data)
        self.assertIn("edges", data)
        self.assertEqual(len(data["nodes"]), 0)

    def test_node_lifecycle_and_confirmation(self):
        # 1. Upsert an initial candidate decision node via service
        payload = GraphExtractionPayload(
            entities=[
                ExtractedEntity(
                    label="FastAPI + Starlette",
                    category="Decision",
                    reason_or_detail="Asynchronous desktop shell backend",
                )
            ],
            relations=[],
        )
        self.service.upsert_extraction(
            payload,
            source_name="conversation",
            page_number=None,
            status="candidate",
        )

        # Verify GET endpoint returns node with candidate status
        resp = self.client.get(f"/api/projects/{self.project_id}/graph")
        self.assertEqual(resp.status_code, 200)
        nodes = resp.json()["nodes"]
        self.assertEqual(len(nodes), 1)
        node_id = nodes[0]["id"]
        self.assertEqual(nodes[0]["data"]["status"], "candidate")

        # 2. Confirm candidate decision via PATCH endpoint
        patch_resp = self.client.patch(
            f"/api/projects/{self.project_id}/graph/nodes/{node_id}",
            json={"approved": True, "updated_label": "FastAPI Async Architecture"},
        )
        self.assertEqual(patch_resp.status_code, 200)
        self.assertTrue(patch_resp.json()["approved"])

        # Check updated status
        resp_after = self.client.get(f"/api/projects/{self.project_id}/graph")
        updated_nodes = resp_after.json()["nodes"]
        self.assertEqual(updated_nodes[0]["data"]["status"], "confirmed")
        self.assertEqual(updated_nodes[0]["data"]["label"], "FastAPI Async Architecture")

        # 3. Delete node via DELETE endpoint
        del_resp = self.client.delete(f"/api/projects/{self.project_id}/graph/nodes/{node_id}")
        self.assertEqual(del_resp.status_code, 200)

        # Check that graph is now empty
        resp_empty = self.client.get(f"/api/projects/{self.project_id}/graph")
        self.assertEqual(len(resp_empty.json()["nodes"]), 0)

    def test_rebuild_project_graph_endpoint(self):
        resp = self.client.post(f"/api/projects/{self.project_id}/graph/rebuild?clear_existing=true")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["status"], "completed")
        self.assertEqual(data["project_id"], self.project_id)
        self.assertIn("artifacts_processed", data)
        self.assertIn("total_nodes", data)


if __name__ == "__main__":
    unittest.main()

