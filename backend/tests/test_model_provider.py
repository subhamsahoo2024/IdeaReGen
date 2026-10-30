"""
Unit Tests: Model Provider Abstraction & Dual-Backend Sequential RAM Management.
Verifies:
1. LLM_BACKEND toggle (cloud vs local).
2. Active .env backend resolution (matches live environment).
3. Sequential model eviction via unload_ollama_models(keep_alive=0) and 1.5s delay.
4. ChatOllama configuration parameters (num_ctx=2048, num_thread=4, keep_alive=0).
"""
import asyncio
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import LLM_BACKEND, LOCAL_TEXT_MODEL, OLLAMA_KEEP_ALIVE, OLLAMA_NUM_CTX, OLLAMA_NUM_THREAD
from app.agents.model_provider import (
    determine_primary_and_fallback_providers,
    get_llm,
    get_local_llm,
    sync_unload_ollama_models,
    unload_ollama_models,
)


class TestModelProvider(unittest.TestCase):
    def setUp(self):
        self.orig_backend = os.environ.get("LLM_BACKEND")
        self.orig_provider = os.environ.get("LLM_PROVIDER")

    def tearDown(self):
        if self.orig_backend is not None:
            os.environ["LLM_BACKEND"] = self.orig_backend
        else:
            os.environ.pop("LLM_BACKEND", None)

        if self.orig_provider is not None:
            os.environ["LLM_PROVIDER"] = self.orig_provider
        else:
            os.environ.pop("LLM_PROVIDER", None)

    def test_llm_backend_toggle_local_vs_cloud(self):
        """Verifies primary provider resolution toggles between local and cloud."""
        os.environ["LLM_BACKEND"] = "local"
        primary, fallback = determine_primary_and_fallback_providers()
        self.assertEqual(primary, "local")
        self.assertIsNone(fallback)

        os.environ["LLM_BACKEND"] = "cloud"
        primary, _ = determine_primary_and_fallback_providers()
        self.assertIn(primary, ("groq", "gemini", "none"))

    def test_active_env_backend(self):
        """Verifies get_llm instantiates the appropriate model for the active LLM_BACKEND in .env."""
        backend_mode = os.getenv("LLM_BACKEND", LLM_BACKEND).strip().lower()
        llm = get_llm(streaming=False)

        if backend_mode == "local":
            from langchain_ollama import ChatOllama
            self.assertIsInstance(llm, ChatOllama)
            self.assertEqual(llm.model, LOCAL_TEXT_MODEL)
            self.assertEqual(llm.keep_alive, OLLAMA_KEEP_ALIVE)
        else:
            from langchain_core.language_models.chat_models import BaseChatModel
            self.assertIsInstance(llm, BaseChatModel)

    @patch("httpx.AsyncClient")
    def test_unload_ollama_models_sequential_eviction(self, mock_client_cls):
        """Verifies unload_ollama_models queries /api/ps and sends keep_alive:0 for competing models."""
        async def run_test():
            mock_client = AsyncMock()
            mock_client_cls.return_value.__aenter__.return_value = mock_client

            # Simulate Ollama reporting 'moondream' currently loaded in RAM
            mock_ps_resp = MagicMock()
            mock_ps_resp.status_code = 200
            mock_ps_resp.json.return_value = {
                "models": [{"name": "moondream:latest", "model": "moondream:latest"}]
            }
            mock_client.get.return_value = mock_ps_resp

            # Simulate unload response
            mock_unload_resp = MagicMock()
            mock_unload_resp.status_code = 200
            mock_client.post.return_value = mock_unload_resp

            # Execute eviction with 0 sleep for fast testing
            with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
                unloaded = await unload_ollama_models(except_model="qwen2.5:3b")

                # Check sleep was invoked for OS pagefile reclamation
                mock_sleep.assert_awaited_once_with(1.5)

                # Verify moondream was targeted with keep_alive=0
                post_calls = mock_client.post.call_args_list
                models_evicted = [c[1]["json"]["model"] for c in post_calls if "json" in c[1]]
                self.assertTrue(any("moondream" in m for m in models_evicted))
                for c in post_calls:
                    self.assertEqual(c[1]["json"]["keep_alive"], 0)

        asyncio.run(run_test())

    @patch("httpx.AsyncClient")
    def test_warm_context_skips_eviction_and_pause(self, mock_client_cls):
        """Verifies that if the target model is already loaded and no competing models exist, eviction is skipped."""
        async def run_test():
            mock_client = AsyncMock()
            mock_client_cls.return_value.__aenter__.return_value = mock_client

            mock_ps_resp = MagicMock()
            mock_ps_resp.status_code = 200
            mock_ps_resp.json.return_value = {
                "models": [{"name": "qwen2.5:3b:latest", "model": "qwen2.5:3b:latest"}]
            }
            mock_client.get.return_value = mock_ps_resp

            with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
                unloaded = await unload_ollama_models(except_model="qwen2.5:3b")
                self.assertEqual(unloaded, [])
                mock_client.post.assert_not_called()
                mock_sleep.assert_not_awaited()

        asyncio.run(run_test())

    @patch("app.agents.model_provider.sync_unload_ollama_models")
    def test_get_local_llm_configuration(self, mock_sync_unload):
        """Verifies get_local_llm instantiates ChatOllama with bounded RAM/CPU parameters."""
        mock_sync_unload.return_value = ["moondream"]

        with patch("langchain_ollama.ChatOllama") as mock_chat_ollama:
            mock_instance = MagicMock()
            mock_chat_ollama.return_value = mock_instance

            llm = get_local_llm(
                streaming=True,
                temperature=0.3,
                model_name="qwen2.5:3b",
            )

            # Pre-emptive eviction must occur before returning model
            mock_sync_unload.assert_called_once_with(except_model="qwen2.5:3b")

            # Verify ChatOllama instantiation args
            mock_chat_ollama.assert_called_once()
            _, kwargs = mock_chat_ollama.call_args
            self.assertEqual(kwargs.get("model"), "qwen2.5:3b")
            self.assertEqual(kwargs.get("keep_alive"), OLLAMA_KEEP_ALIVE)
            self.assertEqual(kwargs.get("num_ctx"), 2048)
            self.assertEqual(kwargs.get("num_thread"), 4)

            # Also verify passing explicit keep_alive
            get_local_llm(streaming=False, keep_alive="60s")
            _, kwargs60 = mock_chat_ollama.call_args
            self.assertEqual(kwargs60.get("keep_alive"), "60s")

            get_local_llm(streaming=False, keep_alive=0)
            _, kwargs0 = mock_chat_ollama.call_args
            self.assertEqual(kwargs0.get("keep_alive"), 0)


if __name__ == "__main__":
    unittest.main()
