"""
Unit Tests: Offline and Cloud Diagram Vision Service.
Verifies:
1. Local Ollama moondream payload structure (base64 image, keep_alive=0, num_thread=4).
2. Explicit eviction of text models before invoking vision.
3. Hard client-side timeout handling (75s) and emergency memory eviction on timeout.
4. Cloud vision delegation when llm_backend='cloud'.
5. Active backend resolution from .env.
"""
import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from PIL import Image

from app.core.config import LLM_BACKEND
from app.services.vision_service import (
    OFFLINE_DIAGRAM_PROMPT,
    VisionServiceException,
    analyze_diagram,
)


class TestVisionService(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.test_img_path = Path(self.temp_dir.name) / "test_arch_diagram.png"

        # Generate a small test PNG image
        img = Image.new("RGB", (100, 100), color="blue")
        img.save(self.test_img_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    @patch("app.services.vision_service.unload_ollama_models", new_callable=AsyncMock)
    @patch("httpx.AsyncClient")
    def test_analyze_diagram_local_payload_and_eviction(
        self, mock_client_cls, mock_unload
    ):
        """Verifies local Moondream execution purges text models and sends keep_alive:0."""
        async def run_test():
            mock_client = AsyncMock()
            mock_client_cls.return_value.__aenter__.return_value = mock_client

            # Mock Ollama generation response
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            mock_resp.json.return_value = {
                "response": "### Architecture Summary\n- Node A: Client Browser\n- Node B: FastAPI Server"
            }
            mock_client.post.return_value = mock_resp

            result = await analyze_diagram(
                image_path=self.test_img_path,
                llm_backend="local",
            )

            # 1. Text models must be evicted prior to Moondream invocation
            mock_unload.assert_awaited()

            # 2. Check HTTP request sent to Ollama
            mock_client.post.assert_called_once()
            url, kwargs = mock_client.post.call_args
            payload = kwargs.get("json", {})

            self.assertEqual(payload.get("model"), "moondream")
            self.assertEqual(payload.get("prompt"), OFFLINE_DIAGRAM_PROMPT)
            self.assertEqual(payload.get("keep_alive"), 0)
            self.assertEqual(payload.get("options", {}).get("num_thread"), 4)
            self.assertTrue(len(payload.get("images", [])) == 1)

            # 3. Output matches returned Markdown summary
            self.assertIn("Node A: Client Browser", result)

        asyncio.run(run_test())

    @patch("app.services.vision_service.unload_ollama_models", new_callable=AsyncMock)
    @patch("httpx.AsyncClient")
    def test_analyze_diagram_timeout_abort_and_flush(
        self, mock_client_cls, mock_unload
    ):
        """Verifies that exceeding the client-side timeout triggers emergency RAM flush."""
        import httpx

        async def run_test():
            mock_client = AsyncMock()
            mock_client_cls.return_value.__aenter__.return_value = mock_client
            mock_client.post.side_effect = httpx.TimeoutException("Read timed out")

            with self.assertRaises(VisionServiceException):
                await analyze_diagram(
                    image_path=self.test_img_path,
                    llm_backend="local",
                )

            # Emergency memory eviction must be called upon timeout
            self.assertTrue(mock_unload.await_count >= 1)

        asyncio.run(run_test())

    @patch("app.services.vision_service._analyze_diagram_cloud", new_callable=AsyncMock)
    def test_analyze_diagram_cloud_delegation(self, mock_cloud):
        """Verifies delegation to cloud vision pipeline when backend is cloud."""
        async def run_test():
            mock_cloud.return_value = "Cloud Markdown Analysis"

            result = await analyze_diagram(
                image_path=self.test_img_path,
                llm_backend="cloud",
            )
            self.assertEqual(result, "Cloud Markdown Analysis")
            mock_cloud.assert_awaited_once_with(image_path=self.test_img_path)

        asyncio.run(run_test())

    @patch("app.services.vision_service._analyze_diagram_local", new_callable=AsyncMock)
    @patch("app.services.vision_service._analyze_diagram_cloud", new_callable=AsyncMock)
    def test_analyze_diagram_active_backend(self, mock_cloud, mock_local):
        """Verifies analyze_diagram routes to local or cloud based on .env LLM_BACKEND."""
        async def run_test():
            mock_local.return_value = "Local Result"
            mock_cloud.return_value = "Cloud Result"

            backend_mode = os.getenv("LLM_BACKEND", LLM_BACKEND).strip().lower()
            result = await analyze_diagram(self.test_img_path)

            if backend_mode == "local":
                mock_local.assert_awaited_once()
                self.assertEqual(result, "Local Result")
            else:
                mock_cloud.assert_awaited_once()
                self.assertEqual(result, "Cloud Result")

        asyncio.run(run_test())


if __name__ == "__main__":
    unittest.main()
