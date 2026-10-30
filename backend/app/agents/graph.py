"""
LangGraph Workflow Assembly & Async Streaming Generator.
Orchestrates: START -> router_node -> retrieval_node -> response_node -> END.
"""
import logging
from typing import Any, AsyncGenerator, Dict, List

from langchain_core.messages import HumanMessage
from langgraph.graph import END, START, StateGraph

from app.agents.model_provider import (
    get_fallback_llm,
    get_fallback_llm_with_tools,
    get_llm,
    get_llm_with_tools,
)
from app.agents.nodes import (
    academic_retrieval_node,
    agent_reasoning_node,
    document_generation_node,
    literature_query_node,
    novelty_benchmarking_node,
    response_node,
    retrieval_node,
    route_after_agent,
    router_node,
    stop_document_generation_node,
    tool_node,
)
from app.agents.prompts import build_mentor_messages
from app.agents.state import AgentState, current_project_id_var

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


def route_after_retrieval(state: AgentState) -> str:
    """
    Routes to dedicated Phase 4 literature review & novelty benchmarking pipeline
    if intent is 'literature_review'; to document generation if 'document_generation';
    otherwise routes to standard agent_reasoning.
    """
    intent = state.get("intent", "general")
    if intent == "literature_review":
        return "literature_query"
    if intent == "document_generation":
        return "document_generation"
    if intent == "stop_document_generation":
        return "stop_document_generation"
    return "agent_reasoning"


def create_agent_graph():
    """
    Constructs and compiles the continuous agentic copilot LangGraph workflow:
    START -> router -> retrieval
                           │
                 (intent == 'literature_review'?)
                  /                           \
                 v                             v
           literature_query              agent_reasoning
                 │                             │
                 v                    (has tool calls?)
           academic_retrieval           /              \
                 │                     v                v
                 v                 tool_node      response_node
           novelty_benchmarking        │                ^
                 │                     └────────────────┘
                 └─────────────────────────────┘
                               │
                              END
    """
    workflow = StateGraph(AgentState)

    # Register graph nodes
    workflow.add_node("router", router_node)
    workflow.add_node("retrieval", retrieval_node)
    workflow.add_node("literature_query", literature_query_node)
    workflow.add_node("academic_retrieval", academic_retrieval_node)
    workflow.add_node("novelty_benchmarking", novelty_benchmarking_node)
    workflow.add_node("document_generation", document_generation_node)
    workflow.add_node("stop_document_generation", stop_document_generation_node)
    workflow.add_node("agent_reasoning", agent_reasoning_node)
    workflow.add_node("tool_node", tool_node)
    workflow.add_node("response_node", response_node)

    # Initial routing & hierarchical retrieval
    workflow.add_edge(START, "router")
    workflow.add_edge("router", "retrieval")

    # Conditional branching after retrieval:
    workflow.add_conditional_edges(
        "retrieval",
        route_after_retrieval,
        {
            "literature_query": "literature_query",
            "document_generation": "document_generation",
            "stop_document_generation": "stop_document_generation",
            "agent_reasoning": "agent_reasoning",
        },
    )

    # Document Generation Edge
    workflow.add_edge("document_generation", "response_node")
    workflow.add_edge("stop_document_generation", "response_node")

    # Phase 4 Literature Review & Novelty Benchmarking Pipeline
    workflow.add_edge("literature_query", "academic_retrieval")
    workflow.add_edge("academic_retrieval", "novelty_benchmarking")
    workflow.add_edge("novelty_benchmarking", "response_node")

    # Standard Agent Reasoning Pipeline (with tool execution support)
    workflow.add_conditional_edges(
        "agent_reasoning",
        route_after_agent,
        {
            "tool_node": "tool_node",
            "response_node": "response_node",
        },
    )
    workflow.add_edge("tool_node", "response_node")
    workflow.add_edge("response_node", END)

    return workflow.compile()


# Compiled LangGraph workflow singleton
agent_graph = create_agent_graph()


def _format_messages_for_llm(messages: List[Any]) -> List[Any]:
    """
    Ensures message stream compatibility across providers.
    If messages contain ToolMessages or tool_calls, converts them into clean text context
    so fallback models (e.g. Groq) without active tool bindings can stream the analysis smoothly.
    """
    has_tool_msg = any(
        type(m).__name__ == "ToolMessage" or hasattr(m, "tool_call_id") or (hasattr(m, "tool_calls") and m.tool_calls)
        for m in messages
    )
    if not has_tool_msg:
        return messages

    formatted: List[Any] = []
    tool_contents: List[str] = []

    for m in messages:
        if type(m).__name__ == "ToolMessage" or hasattr(m, "tool_call_id"):
            content = getattr(m, "content", "")
            if content:
                tool_contents.append(str(content))
        elif hasattr(m, "tool_calls") and m.tool_calls:
            if getattr(m, "content", ""):
                formatted.append(HumanMessage(content=str(m.content)))
        else:
            formatted.append(m)

    if tool_contents:
        tool_block = (
            "\n\n[Discovered Academic Literature Results from arXiv & Semantic Scholar]:\n"
            + "\n\n".join(tool_contents)
            + "\n\nPlease summarize and evaluate these discovered papers for the user, highlighting their authors, years, methodologies, and direct novelty relevance to the user's project."
        )
        formatted.append(HumanMessage(content=tool_block))

    return formatted if formatted else messages


async def run_agent_stream(
    project_id: str,
    chat_history: List[Dict[str, str]],
    current_message: str,
) -> AsyncGenerator[str, None]:
    """
    Executes the copilot graph and streams tokens via llm.astream().
    Supports seamless automatic fallback to Groq if the primary provider (Gemini) fails.
    """
    current_project_id_var.set(project_id)

    initial_state: AgentState = {
        "project_id": project_id,
        "messages": chat_history,
        "current_query": current_message,
        "retrieved_context": [],
        "intent": "general",
    }

    # Execute workflow graph (router -> hierarchical retrieval -> agent reasoning -> tools -> response prep)
    final_state: Dict[str, Any] = {}
    try:
        logger.info(f"Invoking agent workflow graph for project '{project_id}'")
        final_state = await agent_graph.ainvoke(initial_state)
    except Exception as graph_err:
        logger.error(f"Agent workflow graph execution error: {graph_err}. Proceeding with prompt assembly...")

    # If a direct response was prepared (e.g. prompt-driven document generation)
    direct_response = final_state.get("direct_response")
    if direct_response:
        words = direct_response.split(" ")
        for i, w in enumerate(words):
            yield w + (" " if i < len(words) - 1 else "")
            await asyncio.sleep(0.015)
        return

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

    # 1. Attempt primary LLM streaming (Gemini)
    try:
        primary_llm = get_llm(streaming=True)
        async for chunk in primary_llm.astream(assembled_messages):
            token_str = _extract_chunk_text(chunk)
            if token_str:
                tokens_streamed += 1
                yield token_str
    except Exception as exc:
        logger.warning(f"Primary LLM streaming failed ({exc}). Switching to Groq fallback...")
        primary_failed = True
        primary_error = exc

    # 2. If primary failed before generating any tokens, try secondary fallback LLM (Groq)
    if primary_failed and tokens_streamed == 0:
        fallback_llm = get_fallback_llm(streaming=True)
        if fallback_llm:
            try:
                logger.info("Streaming response using fallback LLM provider (Groq)...")
                # Format messages to ensure complete compatibility with Groq
                groq_messages = _format_messages_for_llm(assembled_messages)
                async for chunk in fallback_llm.astream(groq_messages):
                    token_str = _extract_chunk_text(chunk)
                    if token_str:
                        tokens_streamed += 1
                        yield token_str
            except Exception as fb_exc:
                logger.error(f"Fallback LLM (Groq) also failed: {fb_exc}")
                yield f"\n\n*(Error: Cloud LLM providers failed to complete request: {fb_exc}. Please check API keys in backend/.env)*"
        else:
            yield f"\n\n*(Error: AI Mentor provider failed: {primary_error}. Please check API keys in backend/.env)*"


