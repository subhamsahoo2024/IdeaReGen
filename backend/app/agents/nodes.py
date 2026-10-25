"""
Specialized LangGraph Nodes for Continuous Academic Copilot.
Includes Intent Routing, Two-Stage Hierarchical Vector Retrieval, and Prompt Assembly.
"""
import logging
import re
from typing import Any, Dict, List

from langchain_core.messages import HumanMessage, SystemMessage

from app.agents.model_provider import get_llm
from app.agents.prompts import (
    ROUTER_SYSTEM_PROMPT,
    build_mentor_messages,
)
from app.agents.state import AgentState, IntentType

logger = logging.getLogger(__name__)

# Valid intents
VALID_INTENTS = {"context_qa", "ideation", "methodology_guidance", "general"}


def _heuristic_classify_intent(query: str) -> IntentType:
    """
    Fast rule-based intent classifier as an instant heuristic or fallback.
    """
    q = query.lower().strip()

    # Context QA patterns
    context_patterns = [
        r"\b(uploaded|document|documents|file|files|pdf|docx|notes|diagram|diagrams|sketch|image|spec|architecture diagram|figure|table)\b",
        r"\b(in my doc|in the doc|in the file|according to|what does the|from the upload|attached)\b",
    ]
    for pattern in context_patterns:
        if re.search(pattern, q):
            return "context_qa"

    # Ideation patterns
    ideation_patterns = [
        r"\b(brainstorm|idea|ideas|novel|novelty|innovation|unique|uniqueness|differentiator|gap|gaps)\b",
        r"\b(problem statement|topic|topics|pitch|compare|contrast|concept|explore|hypothesis|what if)\b",
    ]
    for pattern in ideation_patterns:
        if re.search(pattern, q):
            return "ideation"

    # Methodology guidance patterns
    methodology_patterns = [
        r"\b(methodology|pipeline|workflow|system design|system model|steps|approach|framework)\b",
        r"\b(evaluation|metrics|metric|algorithm|dataset|datasets|train|training|benchmark|milestone|milestones|architecture)\b",
    ]
    for pattern in methodology_patterns:
        if re.search(pattern, q):
            return "methodology_guidance"

    return "general"


async def router_node(state: AgentState) -> Dict[str, Any]:
    """
    Inspects state['current_query'] and recent conversation context.
    Categorizes intent into:
      - 'context_qa': Inquiring about uploaded files, documents, or diagrams.
      - 'ideation': Brainstorming ideas, finding novelty, evaluating uniqueness.
      - 'methodology_guidance': Designing system workflows, data pipelines, or project steps.
      - 'general': Standard conversation or clarification.

    Returns:
      {'intent': detected_intent}
    """
    import asyncio

    current_query = (state.get("current_query") or "").strip()
    if not current_query:
        return {"intent": "general"}

    # Quick check for pure conversational greetings
    if current_query.lower() in {"hi", "hello", "hey", "good morning", "good evening", "thanks", "thank you"}:
        return {"intent": "general"}

    # Fast heuristic check first (runs in < 1 ms)
    heuristic = _heuristic_classify_intent(current_query)
    if heuristic in {"context_qa", "ideation", "methodology_guidance"}:
        logger.info(f"Fast router heuristic classified query as intent: '{heuristic}'")
        return {"intent": heuristic}

    detected_intent: str = heuristic

    # Optional fast LLM verification with strict 2-second timeout
    try:
        classifier_llm = get_llm(streaming=False, temperature=0.0)
        messages = [
            SystemMessage(content=ROUTER_SYSTEM_PROMPT),
            HumanMessage(
                content=f"Conversation Context:\n{state.get('messages', [])[-2:]}\n\nUser Query: {current_query}"
            ),
        ]
        response = await asyncio.wait_for(classifier_llm.ainvoke(messages), timeout=2.0)
        content = (response.content if isinstance(response.content, str) else str(response.content)).strip().lower()

        for candidate in ["context_qa", "ideation", "methodology_guidance", "general"]:
            if candidate in content:
                detected_intent = candidate
                break

    except Exception as exc:
        logger.debug(f"LLM routing skipped or timed out ({exc}). Using heuristic: '{heuristic}'")
        detected_intent = heuristic

    if detected_intent not in VALID_INTENTS:
        detected_intent = "general"

    logger.info(f"Router classified query '{current_query[:60]}...' as intent: '{detected_intent}'")
    return {"intent": detected_intent}


# Hard character cap for total retrieved context (~1,500 tokens) to prevent rate limits
MAX_RETRIEVAL_CONTEXT_CHARS = 6000


def clamp_text(text: str, max_chars: int) -> str:
    """
    Truncates text at sentence or paragraph boundaries without exceeding max_chars,
    preventing half-word or half-token cuts.
    """
    if not text or max_chars <= 0:
        return ""
    if len(text) <= max_chars:
        return text

    candidate = text[:max_chars]

    # 1. Check for paragraph boundary
    last_para = candidate.rfind("\n\n")
    if last_para != -1 and last_para >= int(max_chars * 0.4):
        return candidate[:last_para].rstrip()

    # 2. Check for sentence endings (. ? !)
    last_period = max(candidate.rfind(". "), candidate.rfind(".\n"), candidate.rfind("."))
    last_q = max(candidate.rfind("? "), candidate.rfind("?\n"), candidate.rfind("?"))
    last_ex = max(candidate.rfind("! "), candidate.rfind("!\n"), candidate.rfind("!"))
    best_punct = max(last_period, last_q, last_ex)

    if best_punct != -1 and best_punct >= int(max_chars * 0.25):
        return candidate[: best_punct + 1].rstrip()

    # 3. Fallback to line break
    last_newline = candidate.rfind("\n")
    if last_newline != -1 and last_newline >= int(max_chars * 0.3):
        return candidate[:last_newline].rstrip()

    # 4. Fallback to word boundary
    last_space = candidate.rfind(" ")
    if last_space != -1 and last_space >= int(max_chars * 0.3):
        return candidate[:last_space].rstrip() + "..."

    return candidate.rstrip()


async def retrieval_node(state: AgentState) -> Dict[str, Any]:
    """
    Executes two-tier hierarchical retrieval when query demands project knowledge.

    If intent is 'context_qa', 'ideation', or 'methodology_guidance':
      - Calls vector_store_service.query_project_hierarchical with final_parent_k=2
      - Enforces a hard cap of 6,000 characters total across all retrieved context
      - Truncates the final chunk cleanly at the last period (.) if cap is exceeded
    Otherwise:
      - Returns empty retrieved_context
    """
    intent = state.get("intent", "general")
    project_id = state.get("project_id", "")
    query = (state.get("current_query") or "").strip()

    if intent in {"context_qa", "ideation", "methodology_guidance"} and project_id and query:
        try:
            from app.services.vector_store import vector_store_service

            logger.info(
                f"Executing budgeted hierarchical retrieval for project '{project_id}' "
                f"(intent='{intent}', query='{query[:50]}...')"
            )

            # Budgeted retrieval: initial recall of 15 children, top 2 contiguous parent sections
            expanded_parents = vector_store_service.query_project_hierarchical(
                project_id=project_id,
                query=query,
                initial_recall_k=15,  # Broad child vector recall
                final_parent_k=2,     # Top 2 parent sections to prevent token bloat
            )

            formatted_contexts: List[str] = []
            total_chars = 0

            for p in expanded_parents:
                file_name = p.get("file_name") or "Unknown Document"
                breadcrumb = p.get("breadcrumb") or "General"
                text = (p.get("text") or "").strip()
                if not text:
                    continue

                header = f"[Document: {file_name} | Path: {breadcrumb}]\n"
                remaining_budget = MAX_RETRIEVAL_CONTEXT_CHARS - total_chars

                # If remaining budget cannot fit even header + minimal sentence (~50 chars), stop
                if remaining_budget <= len(header) + 50:
                    break

                full_entry = f"{header}{text}"

                if len(full_entry) <= remaining_budget:
                    formatted_contexts.append(full_entry)
                    total_chars += len(full_entry)
                else:
                    # Exceeds 6,000 chars hard cap: truncate final chunk cleanly at last period
                    allowed_text_chars = remaining_budget - len(header)
                    clamped_text = clamp_text(text, allowed_text_chars)
                    if clamped_text:
                        truncated_entry = f"{header}{clamped_text}"
                        formatted_contexts.append(truncated_entry)
                        total_chars += len(truncated_entry)
                    break

            logger.info(
                f"Retrieved {len(formatted_contexts)} parent chunks ({total_chars}/{MAX_RETRIEVAL_CONTEXT_CHARS} chars) "
                f"for project '{project_id}'"
            )
            return {"retrieved_context": formatted_contexts}

        except Exception as exc:
            logger.error(f"Hierarchical retrieval error for project '{project_id}': {exc}")
            return {"retrieved_context": []}

    return {"retrieved_context": []}


async def response_node(state: AgentState) -> Dict[str, Any]:
    """
    Assembles the prompt using ACADEMIC_MENTOR_SYSTEM_PROMPT, {retrieved_context},
    strictly pruned past conversation turns (last 4 to 6 messages / 2-3 turns),
    and {current_query}.

    Returns state ready for token streaming.
    """
    raw_history = state.get("messages", [])
    # Strictly limit chat history to the last 6 messages (3 conversation turns)
    history = raw_history[-6:] if raw_history else []
    current_query = state.get("current_query", "")
    retrieved_context = state.get("retrieved_context", [])

    assembled_messages = build_mentor_messages(
        history=history,
        current_query=current_query,
        retrieved_context=retrieved_context,
    )

    return {
        "assembled_messages": assembled_messages,
    }
