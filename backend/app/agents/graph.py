"""
LangGraph Workflow Assembly & Async Streaming Generator.
Orchestrates: START -> router_node -> retrieval_node -> response_node -> END.
"""
import logging
from typing import AsyncGenerator, Dict, List

from langgraph.graph import END, START, StateGraph

from app.agents.model_provider import get_fallback_llm, get_llm
from app.agents.nodes import response_node, retrieval_node, router_node
from app.agents.prompts import build_mentor_messages
from app.agents.state import AgentState

logger = logging.getLogger(__name__)


def _extract_chunk_text(chunk) -> str:
    """Safely extracts text token from various LangChain chunk formats."""
    if hasattr(chunk, "content"):
        content = chunk.content
        if isinstance(content, str):
            return content
        elif isinstance(content, list):
            res = ""
            for part in content:
                if isinstance(part, str):
                    res += part
                elif isinstance(part, dict) and "text" in part:
                    res += str(part["text"])
            return res
    elif isinstance(chunk, str):
        return chunk
    return ""


def create_agent_graph():
    """
    Constructs and compiles the continuous agentic copilot LangGraph workflow:
    START -> router_node -> retrieval_node -> response_node -> END
    """
    workflow = StateGraph(AgentState)

    # Register graph nodes
    workflow.add_node("router", router_node)
    workflow.add_node("retrieval", retrieval_node)
    workflow.add_node("response_prep", response_node)

    # Define execution edges
    workflow.add_edge(START, "router")
    workflow.add_edge("router", "retrieval")
    workflow.add_edge("retrieval", "response_prep")
    workflow.add_edge("response_prep", END)

    return workflow.compile()


# Compiled LangGraph workflow singleton
agent_graph = create_agent_graph()


async def run_agent_stream(
    project_id: str,
    chat_history: List[Dict[str, str]],
    current_message: str,
) -> AsyncGenerator[str, None]:
    """
    Executes the copilot graph and streams tokens via llm.astream().
    Supports seamless automatic fallback if the primary provider encounters network or key issues.
    """
    initial_state: AgentState = {
        "project_id": project_id,
        "messages": chat_history,
        "current_query": current_message,
        "retrieved_context": [],
        "intent": "general",
    }

    # Execute workflow graph (router -> hierarchical retrieval -> prompt assembly)
    logger.info(f"Invoking agent workflow graph for project '{project_id}'")
    final_state = await agent_graph.ainvoke(initial_state)

    assembled_messages = final_state.get("assembled_messages")
    if not assembled_messages:
        assembled_messages = build_mentor_messages(
            history=final_state.get("messages", chat_history),
            current_query=final_state.get("current_query", current_message),
            retrieved_context=final_state.get("retrieved_context", []),
        )

    tokens_streamed = 0
    primary_failed = False
    primary_error = None

    # 1. Attempt primary LLM streaming
    try:
        primary_llm = get_llm(streaming=True)
        async for chunk in primary_llm.astream(assembled_messages):
            token_str = _extract_chunk_text(chunk)
            if token_str:
                tokens_streamed += 1
                yield token_str
    except Exception as exc:
        logger.warning(f"Primary LLM streaming failed ({exc}). Checking fallback provider...")
        primary_failed = True
        primary_error = exc

    # 2. If primary failed before generating any tokens, try secondary fallback LLM
    if primary_failed and tokens_streamed == 0:
        fallback_llm = get_fallback_llm(streaming=True)
        if fallback_llm:
            try:
                logger.info("Streaming response using fallback LLM provider...")
                async for chunk in fallback_llm.astream(assembled_messages):
                    token_str = _extract_chunk_text(chunk)
                    if token_str:
                        tokens_streamed += 1
                        yield token_str
            except Exception as fb_exc:
                logger.error(f"Fallback LLM also failed: {fb_exc}")
                yield f"\n\n*(Error: Cloud LLM providers failed to complete request: {fb_exc}. Please check API keys in backend/.env)*"
        else:
            yield f"\n\n*(Error: AI Mentor provider failed: {primary_error}. Please check API keys in backend/.env)*"

