"""
Agent State Definition for Continuous Academic & Innovation Copilot.
"""
from typing import Any, Dict, List, Literal, Optional, TypedDict

IntentType = Literal["ideation", "context_qa", "methodology_guidance", "general"]


class AgentState(TypedDict, total=False):
    """
    TypedDict representing the state of the academic agentic copilot graph.

    Attributes:
        project_id: Isolated project UUID.
        messages: Full or truncated conversation history list: [{"role": "user"|"assistant", "content": str}].
        current_query: Current user query prompt.
        retrieved_context: Structured parent-chunk excerpts with breadcrumb attributions.
        intent: Detected intent: 'ideation' | 'context_qa' | 'methodology_guidance' | 'general'.
        assembled_messages: Optional list of assembled LangChain messages ready for LLM generation.
    """
    project_id: str
    messages: List[Dict[str, str]]
    current_query: str
    retrieved_context: List[str]
    intent: str
    assembled_messages: Optional[List[Any]]
