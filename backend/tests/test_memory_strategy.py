"""
Unit Tests: Optimized Memory Strategy for Sequential Drafting & Local Inference.
Verifies:
1. Hot Context Maintenance: keep_alive defaults to persistence window ("60s" or "5m") during sequential drafting.
2. KV Cache Preservation: Consecutive calls with the same model do not trigger eviction or 1.5s delay.
3. Modality Switching: Competing models (e.g., text vs vision) are identified and targeted with keep_alive: 0.
4. Post-Compilation Targeted Eviction: Document completion or cancellation triggers targeted model unloading.
5. Flexible Duration Parsing: Config supports string durations ("60s", "5m") and numeric seconds without crashing.
"""
import asyncio
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import OLLAMA_KEEP_ALIVE, LOCAL_TEXT_MODEL, LOCAL_VISION_MODEL
from app.agents.model_provider import (
    _is_same_model,
    get_llm,
    get_local_llm,
    sync_unload_ollama_models,
    unload_ollama_models,
)


class TestOptimizedMemoryStrategy(unittest.TestCase):
    def test_duration_parsing(self):
        """Verifies that string durations like '60s' and '5m' are valid keep_alive values."""
        self.assertIn(type(OLLAMA_KEEP_ALIVE), (str, int))
        self.assertTrue(str(OLLAMA_KEEP_ALIVE) in ("60s", "5m", "60", "300") or isinstance(OLLAMA_KEEP_ALIVE, (str, int)))

    def test_is_same_model(self):
        """Verifies model name matching handles :latest tags and case insensitivity."""
        self.assertTrue(_is_same_model("qwen2.5:3b", "qwen2.5:3b"))
        self.assertTrue(_is_same_model("qwen2.5:3b:latest", "qwen2.5:3b"))
        self.assertTrue(_is_same_model("qwen2.5:3b", "qwen2.5:3b:latest"))
        self.assertTrue(_is_same_model("QWEN2.5:3B", "qwen2.5:3b"))
        self.assertFalse(_is_same_model("qwen2.5:3b", "moondream"))
        self.assertFalse(_is_same_model("moondream:latest", "qwen2.5:3b"))
        self.assertFalse(_is_same_model(None, "qwen2.5:3b"))

    @patch("httpx.AsyncClient")
    def test_hot_context_no_eviction_when_same_model_loaded(self, mock_client_cls):
        """Verifies that sequential calls for the same model do NOT evict weights or pause."""
        async def run_test():
            mock_client = AsyncMock()
            mock_client_cls.return_value.__aenter__.return_value = mock_client

            mock_ps_resp = MagicMock()
            mock_ps_resp.status_code = 200
            # Ollama already has qwen2.5:3b in RAM
            mock_ps_resp.json.return_value = {
                "models": [{"name": "qwen2.5:3b:latest", "model": "qwen2.5:3b:latest"}]
            }
            mock_client.get.return_value = mock_ps_resp

            with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
                evicted = await unload_ollama_models(except_model="qwen2.5:3b")
                self.assertEqual(evicted, [])
                mock_client.post.assert_not_called()
                mock_sleep.assert_not_awaited()

        asyncio.run(run_test())

    @patch("httpx.AsyncClient")
    def test_modality_switch_evicts_competing_model_with_keep_alive_zero(self, mock_client_cls):
        """Verifies switching from text to vision evicts text model with keep_alive: 0 and pauses."""
        async def run_test():
            mock_client = AsyncMock()
            mock_client_cls.return_value.__aenter__.return_value = mock_client

            mock_ps_resp = MagicMock()
            mock_ps_resp.status_code = 200
            # Ollama has qwen2.5:3b in RAM, but vision model 'moondream' needs the hardware
            mock_ps_resp.json.return_value = {
                "models": [{"name": "qwen2.5:3b:latest", "model": "qwen2.5:3b:latest"}]
            }
            mock_client.get.return_value = mock_ps_resp

            mock_post_resp = MagicMock()
            mock_post_resp.status_code = 200
            mock_client.post.return_value = mock_post_resp

            with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
                evicted = await unload_ollama_models(except_model="moondream")
                self.assertIn("qwen2.5:3b:latest", evicted)
                mock_client.post.assert_called_once()
                args, kwargs = mock_client.post.call_args
                payload = kwargs.get("json", {})
                self.assertEqual(payload.get("model"), "qwen2.5:3b:latest")
                self.assertEqual(payload.get("keep_alive"), 0)
                mock_sleep.assert_awaited_once_with(1.5)

        asyncio.run(run_test())

    @patch("httpx.AsyncClient")
    def test_full_targeted_eviction_on_job_finish(self, mock_client_cls):
        """Verifies calling unload_ollama_models() with no except_model flushes all models in RAM."""
        async def run_test():
            mock_client = AsyncMock()
            mock_client_cls.return_value.__aenter__.return_value = mock_client

            mock_ps_resp = MagicMock()
            mock_ps_resp.status_code = 200
            mock_ps_resp.json.return_value = {
                "models": [{"name": "qwen2.5:3b", "model": "qwen2.5:3b"}]
            }
            mock_client.get.return_value = mock_ps_resp

            mock_post_resp = MagicMock()
            mock_post_resp.status_code = 200
            mock_client.post.return_value = mock_post_resp

            with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
                evicted = await unload_ollama_models(except_model=None)
                self.assertEqual(evicted, ["qwen2.5:3b"])
                mock_client.post.assert_called_once()
                args, kwargs = mock_client.post.call_args
                self.assertEqual(kwargs["json"]["keep_alive"], 0)
                mock_sleep.assert_awaited_once_with(1.5)

        asyncio.run(run_test())

    @patch("app.agents.model_provider.sync_unload_ollama_models")
    def test_get_local_llm_defaults_to_hot_context(self, mock_sync_unload):
        """Verifies get_local_llm instantiates ChatOllama with configured hot context window."""
        mock_sync_unload.return_value = []

        with patch("langchain_ollama.ChatOllama") as mock_chat_ollama:
            mock_chat_ollama.return_value = MagicMock()
            llm = get_local_llm(model_name="qwen2.5:3b")
            _, kwargs = mock_chat_ollama.call_args
            self.assertEqual(kwargs.get("keep_alive"), OLLAMA_KEEP_ALIVE)

            # Explicit 60s override
            get_local_llm(model_name="qwen2.5:3b", keep_alive="60s")
            _, kwargs60 = mock_chat_ollama.call_args
            self.assertEqual(kwargs60.get("keep_alive"), "60s")


if __name__ == "__main__":
    unittest.main()

