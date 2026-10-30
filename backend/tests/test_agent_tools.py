"""
Unit test suite for LangGraph autonomous literature search setup:
1. Validates @tool definitions for search_arxiv and search_semantic_scholar
2. Validates router intent detection for 'literature_review'
3. Validates prompt anti-hallucination instructions
4. Validates LangGraph workflow compilation and conditional edge routing
5. Validates dynamic tool binding on the active backend (Ollama or Cloud)
"""
import os
import sys
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from langchain_core.messages import AIMessage, HumanMessage

from app.core.config import LLM_BACKEND
from app.agents.model_provider import (
    ACADEMIC_TOOLS,
    get_llm_with_tools,
    search_arxiv,
    search_semantic_scholar,
)
from app.agents.nodes import (
    VALID_INTENTS,
    _heuristic_classify_intent,
    route_after_agent,
    tool_node,
)
from app.agents.prompts import (
    ACADEMIC_MENTOR_SYSTEM_PROMPT,
    ROUTER_SYSTEM_PROMPT,
)
from app.agents.graph import create_agent_graph


class TestAgentToolsAndToolBinding(unittest.TestCase):
    def test_tool_definitions(self):
        self.assertEqual(search_arxiv.name, "search_arxiv")
        self.assertEqual(search_semantic_scholar.name, "search_semantic_scholar")
        self.assertEqual(len(ACADEMIC_TOOLS), 2)
        self.assertIn(search_arxiv, ACADEMIC_TOOLS)
        self.assertIn(search_semantic_scholar, ACADEMIC_TOOLS)

    def test_intent_detection(self):
        self.assertIn("literature_review", VALID_INTENTS)
        self.assertIn("literature_review", ROUTER_SYSTEM_PROMPT)

        queries = [
            "What are the recent papers on multimodal RAG on arXiv?",
            "Can you do a literature review of diffusion models?",
            "What is the state of the art in graph neural networks?",
            "Show me related works and papers for my project.",
            "Find papers published on semantic search.",
            "Has anyone done research on CPU-based vector embeddings?",
        ]
        for q in queries:
            detected = _heuristic_classify_intent(q)
            self.assertEqual(detected, "literature_review", f"Failed for query '{q}'")

    def test_anti_hallucination_prompt(self):
        expected_phrase = (
            "When asked about existing research, related works, or project novelty, YOU MUST use "
            "the provided search tools to fetch real papers. NEVER invent, guess, or hallucinate "
            "authors, titles, or DOIs. If the tools return no results, explicitly state that you "
            "found no related works. When benchmarking the user's project novelty, contrast the "
            "tool results directly against the {retrieved_context}."
        )
        self.assertIn(expected_phrase, ACADEMIC_MENTOR_SYSTEM_PROMPT)

    def test_graph_and_conditional_edges(self):
        graph = create_agent_graph()
        self.assertIsNotNone(graph)

        ai_msg_with_tools = AIMessage(
            content="",
            tool_calls=[{"name": "search_arxiv", "args": {"query": "transformer attention"}, "id": "call_123"}]
        )
        state_with_tools = {"messages": [HumanMessage(content="search papers"), ai_msg_with_tools]}
        self.assertEqual(route_after_agent(state_with_tools), "tool_node")

        ai_msg_no_tools = AIMessage(content="Hello! How can I help you today?")
        state_no_tools = {"messages": [HumanMessage(content="hello"), ai_msg_no_tools]}
        self.assertEqual(route_after_agent(state_no_tools), "response_node")

    def test_active_backend_tool_binding(self):
        """Verifies that the active backend model supports tool binding."""
        backend_mode = os.getenv("LLM_BACKEND", LLM_BACKEND).strip().lower()
        llm_with_tools = get_llm_with_tools(tools=ACADEMIC_TOOLS, streaming=False)
        self.assertIsNotNone(llm_with_tools)
        self.assertTrue(hasattr(llm_with_tools, "invoke") or hasattr(llm_with_tools, "ainvoke"))


if __name__ == "__main__":
    unittest.main()
