"""
Agent State Definition for IdeaReGen - Ideate, Research, Generate.
"""
import contextvars
from typing import Any, Dict, List, Literal, Optional, TypedDict

IntentType = Literal[
    "ideation",
    "context_qa",
    "methodology_guidance",
    "literature_review",
    "document_generation",
    "stop_document_generation",
    "general",
]

# Context variable to make active project_id accessible to LangChain tools during execution
current_project_id_var: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "current_project_id", default=None
)


class AgentState(TypedDict, total=False):
    """
    TypedDict representing the state of the academic agentic copilot graph.

    Attributes:
        project_id: Isolated project UUID.
        messages: Conversation turns or LangChain BaseMessages.
        current_query: Current user query prompt.
        retrieved_context: Structured parent-chunk excerpts with breadcrumb attributions.
        intent: Detected intent: 'ideation' | 'context_qa' | 'methodology_guidance' | 'literature_review' | 'general'.
        assembled_messages: Optional list of assembled LangChain messages ready for LLM generation.
    """
    project_id: str
    messages: List[Any]
    current_query: str
    retrieved_context: List[str]
    intent: str
    assembled_messages: Optional[List[Any]]
    search_queries: Optional[List[str]]
    retrieved_papers: Optional[List[Dict[str, Any]]]
    novelty_matrix: Optional[str]
    literature_summary: Optional[str]

