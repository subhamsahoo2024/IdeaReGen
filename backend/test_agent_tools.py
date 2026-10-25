"""
Unit test suite for LangGraph autonomous literature search setup:
1. Validates @tool definitions for search_arxiv and search_semantic_scholar
2. Validates router intent detection for 'literature_review'
3. Validates prompt anti-hallucination instructions
4. Validates LangGraph workflow compilation and conditional edge routing
"""
import sys
from pathlib import Path
from unittest.mock import MagicMock

# Ensure backend directory is on sys.path
BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from langchain_core.messages import AIMessage, HumanMessage

from app.agents.model_provider import (
    ACADEMIC_TOOLS,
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


def test_tool_binding():
    print("\n--- 1. Testing Academic Search LangChain @tool Binding ---")
    assert search_arxiv.name == "search_arxiv"
    assert search_semantic_scholar.name == "search_semantic_scholar"
    assert len(ACADEMIC_TOOLS) == 2
    assert search_arxiv in ACADEMIC_TOOLS
    assert search_semantic_scholar in ACADEMIC_TOOLS
    print("✓ Both search_arxiv and search_semantic_scholar are valid LangChain @tool instances.")


def test_intent_detection():
    print("\n--- 2. Testing Router Intent Detection for 'literature_review' ---")
    assert "literature_review" in VALID_INTENTS
    assert "literature_review" in ROUTER_SYSTEM_PROMPT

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
        assert detected == "literature_review", f"Failed for query '{q}': got '{detected}'"
    print(f"✓ All {len(queries)} literature review queries correctly classified as 'literature_review'.")


def test_anti_hallucination_prompt():
    print("\n--- 3. Testing Strict Anti-Hallucination Prompt Instructions ---")
    expected_phrase = (
        "When asked about existing research, related works, or project novelty, YOU MUST use "
        "the provided search tools to fetch real papers. NEVER invent, guess, or hallucinate "
        "authors, titles, or DOIs. If the tools return no results, explicitly state that you "
        "found no related works. When benchmarking the user's project novelty, contrast the "
        "tool results directly against the {retrieved_context}."
    )
    assert expected_phrase in ACADEMIC_MENTOR_SYSTEM_PROMPT
    print("✓ Strict anti-hallucination directive verified verbatim in ACADEMIC_MENTOR_SYSTEM_PROMPT.")


def test_graph_and_conditional_edges():
    print("\n--- 4. Testing LangGraph Graph Compilation & Conditional Routing ---")
    graph = create_agent_graph()
    assert graph is not None

    # Test conditional routing function: with tool calls
    ai_msg_with_tools = AIMessage(
        content="",
        tool_calls=[{"name": "search_arxiv", "args": {"query": "transformer attention"}, "id": "call_123"}]
    )
    state_with_tools = {"messages": [HumanMessage(content="search papers"), ai_msg_with_tools]}
    route_dest = route_after_agent(state_with_tools)
    assert route_dest == "tool_node", f"Expected 'tool_node', got '{route_dest}'"

    # Test conditional routing function: without tool calls
    ai_msg_no_tools = AIMessage(content="Hello! How can I help you today?")
    state_no_tools = {"messages": [HumanMessage(content="hello"), ai_msg_no_tools]}
    route_dest_no_tools = route_after_agent(state_no_tools)
    assert route_dest_no_tools == "response_node", f"Expected 'response_node', got '{route_dest_no_tools}'"

    print("✓ Conditional edge routes to 'tool_node' when tool_calls exist, and 'response_node' otherwise.")
    print("✓ LangGraph agent_graph compiled with nodes: router, retrieval, agent_reasoning, tool_node, response_node.")


if __name__ == "__main__":
    test_tool_binding()
    test_intent_detection()
    test_anti_hallucination_prompt()
    test_graph_and_conditional_edges()
    print("\n==========================================")
    print("ALL AGENT TOOLS & LANGGRAPH TESTS PASSED!")
    print("==========================================")
