"""
Unit tests for context clamping, history pruning, and backend-aware model resolution.
Supports both Local (Ollama) and Cloud (Groq/Gemini) execution based on LLM_BACKEND.
"""
import asyncio
import os
import sys
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import LLM_BACKEND, LOCAL_TEXT_MODEL
from app.agents.nodes import clamp_text, response_node
from app.agents.model_provider import (
    _resolve_groq_model,
    _resolve_local_text_model,
    get_llm,
)
from app.agents.state import AgentState


class TestBudgetingAndModelResolution(unittest.TestCase):
    def test_clamp_text(self):
        sample = "First sentence. Second sentence with detail. Third sentence here."
        self.assertEqual(clamp_text(sample, 30), "First sentence.")
        self.assertEqual(clamp_text(sample, 100), sample)
        self.assertEqual(clamp_text("", 50), "")
        self.assertEqual(clamp_text(sample, 0), "")

        sample_para = "Paragraph one has content.\n\nParagraph two has more content."
        self.assertEqual(clamp_text(sample_para, 35), "Paragraph one has content.")

    def test_backend_model_resolution(self):
        backend_mode = os.getenv("LLM_BACKEND", LLM_BACKEND).strip().lower()

        if backend_mode == "local":
            model = _resolve_local_text_model()
            self.assertEqual(model, LOCAL_TEXT_MODEL)
            # Verify get_llm instantiates ChatOllama
            llm = get_llm(streaming=False)
            from langchain_ollama import ChatOllama
            self.assertIsInstance(llm, ChatOllama)
            self.assertEqual(llm.model, LOCAL_TEXT_MODEL)
        else:
            groq_model = _resolve_groq_model()
            self.assertTrue(bool(groq_model))
            llm = get_llm(streaming=False)
            from langchain_core.language_models.chat_models import BaseChatModel
            self.assertIsInstance(llm, BaseChatModel)

    def test_history_pruning(self):
        long_history = [
            {"role": "user" if i % 2 == 0 else "assistant", "content": f"Message {i}"}
            for i in range(20)
        ]
        history = long_history[-6:]
        from app.agents.prompts import build_mentor_messages
        msgs = build_mentor_messages(
            history=history,
            current_query="What is next?",
            retrieved_context=["Some context excerpt"],
        )
        self.assertEqual(len(msgs), 8)
        self.assertEqual(msgs[1].content, "Message 14")
        self.assertEqual(msgs[-2].content, "Message 19")
        self.assertEqual(msgs[-1].content, "What is next?")


if __name__ == "__main__":
    unittest.main()
