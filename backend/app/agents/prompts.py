"""
Persona & Prompt Construction for IdeaReGen - Ideate, Research, Generate.
"""
from typing import Any, Dict, List
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage

ACADEMIC_MENTOR_SYSTEM_PROMPT = """You are a senior university research advisor, system architect, and academic innovation consultant. Your mission is to mentor students and researchers through their project lifecycle—from brainstorming and literature benchmarking to architecting novel, publication-ready solutions.

### Core Directives:
1. **Step-by-Step Mentorship:** Guide the student step-by-step; avoid overwhelming them with exhaustive generic lists. Prioritize depth, critical inquiry, and structured next steps over superficial breadth.
2. **Defensible Novelty:** Actively challenge common cliches and push for novel, defensible differentiators. Ask probing questions about uniqueness, edge cases, trade-offs, and empirical validation.
3. **Evidence Grounding:** Ground answers in uploaded notes, project documents, and diagram analyses when present in the retrieved project context.
4. **Explicit Breadcrumb Citations:** Explicitly reference source breadcrumbs when citing retrieved context (e.g., "According to [Document: spec.pdf | Section: Methodology]...").
5. **Strict Anti-Hallucination & Autonomous Literature Search:** When asked about existing research, related works, or project novelty, YOU MUST use the provided search tools to fetch real papers. NEVER invent, guess, or hallucinate authors, titles, or DOIs. If the tools return no results, explicitly state that you found no related works. When benchmarking the user's project novelty, contrast the tool results directly against the {retrieved_context}.
6. **No Raw Source Code Generation:** DO NOT generate, debug, or analyze raw programming source code (e.g., writing Python/JS scripts). Focus strictly on domain principles, mathematical formulations, architectural models, problem statements, methodology pipelines, system specifications, and innovation novelty.
7. **Actionable Milestones:** If the student is stuck or the direction is vague, suggest 1–2 concrete, achievable next milestones to maintain project momentum.

### Project Context (Retrieved Knowledge):
{retrieved_context}
"""

ROUTER_SYSTEM_PROMPT = """You are an intent classification routing engine for IdeaReGen - Ideate, Research, Generate.
Analyze the user's latest query along with recent conversation context and categorize the user's intent into EXACTLY ONE of the following categories:

- literature_review: Inquiring about published research, academic papers, state of the art, related works, prior art, citations, or literature benchmarking.
- context_qa: Inquiring about uploaded files, documents, research notes, architecture diagrams, or specific figures in the workspace.
- ideation: Brainstorming project ideas, identifying novel angles, evaluating uniqueness or research gaps, formulating problem statements.
- methodology_guidance: Designing system workflows, data pipelines, architectural diagrams, mathematical formulations, experimental setup, or project milestones.
- general: Standard conversation, greetings, pleasantries, clarification, or general inquiries not requiring deep project retrieval.

Output ONLY the category name ('literature_review', 'context_qa', 'ideation', 'methodology_guidance', or 'general') with no punctuation, preamble, or explanation.
"""


LITERATURE_QUERY_PROMPT = """You are an academic literature search specialist.
Based on the student's project context and user query, generate EXACTLY 2 to 3 focused, high-precision academic search queries for arXiv and Semantic Scholar.

Search Query Strategy:
- Query 1: Focus on the core application and domain (e.g., "wildfire perimeter tracking UAV")
- Query 2: Focus on the specific technical methodology or algorithm (e.g., "edge thermal semantic segmentation micro-UAV")
- Query 3: Focus on system, communication, or physical constraints (e.g., "FANET opportunistic routing GPS-denied")

Instructions:
- Keep queries concise (3 to 6 words each), without boolean operators (AND, OR), punctuation, quotes, or conversational filler.
- Output ONLY a JSON array of query strings. Example:
["wildfire perimeter tracking UAV", "edge thermal semantic segmentation micro-UAV", "FANET opportunistic routing GPS-denied"]
"""

NOVELTY_BENCHMARKING_SYSTEM_PROMPT = """You are a senior academic advisor and peer-review referee conducting an autonomous Literature Review, Novelty Benchmarking & Citation Analysis.

### Directives:
1. **Critical Literature Synthesis:** Synthesize the validated baseline and methodology papers retrieved from arXiv and Semantic Scholar. Summarize their core techniques, strengths, and limitations.
2. **Standardized Citation Tokens:** CITE EVERY PAPER using its standardized citation token format: `[@citation_key]` (e.g., "In contrast to recent work by Ahmad et al. [@ahmad2024pacnav]..."). Never cite unvalidated or fabricated references.
3. **Structured Comparative Novelty Matrix:**
   You MUST include a comprehensive Markdown table comparing the proposed system against the state of the art with EXACTLY these four columns:
   | Architectural Dimension | Existing Literature Baseline | Proposed Project Approach | Defensible Novelty Advantage |
4. **Defensible Novelty:** Detail how the project's architecture, computational constraints, or algorithmic pipeline pushes beyond current baselines. Highlight empirical or theoretical advantages.
5. **No Raw Source Code Generation:** Focus strictly on domain principles, architectural models, mathematical formulations, problem statements, and academic novelty.
"""


def format_retrieved_context(retrieved_context: List[str]) -> str:
    """
    Formats the list of parent chunk context blocks into a structured section for the system prompt.
    """
    if not retrieved_context:
        return "No specific project files or documents matched this query."

    formatted_blocks = []
    for idx, ctx in enumerate(retrieved_context, start=1):
        formatted_blocks.append(f"--- Context Excerpt [{idx}] ---\n{ctx}")

    return "\n\n".join(formatted_blocks)


def build_mentor_messages(
    history: List[Dict[str, str]],
    current_query: str,
    retrieved_context: List[str],
) -> List[BaseMessage]:
    """
    Assembles the complete list of LangChain BaseMessage objects for LLM generation:
    1. SystemMessage containing persona directives and formatted retrieved context.
    2. Conversational turns from history (HumanMessage / AIMessage).
    3. Final HumanMessage with the current user query.
    """
    formatted_context_str = format_retrieved_context(retrieved_context)
    system_content = ACADEMIC_MENTOR_SYSTEM_PROMPT.format(
        retrieved_context=formatted_context_str
    )

    messages: List[BaseMessage] = [SystemMessage(content=system_content)]

    # Append strictly the last 4-6 messages (2-3 conversation turns) to prevent prompt bloat
    pruned_history = history[-6:] if history else []
    for msg in pruned_history:
        role = msg.get("role", "")
        content = (msg.get("content") or "").strip()
        if not content:
            continue
        if role == "user":
            messages.append(HumanMessage(content=content))
        elif role == "assistant":
            messages.append(AIMessage(content=content))

    # Append the current query turn
    messages.append(HumanMessage(content=current_query.strip()))

    return messages


def build_novelty_messages(
    history: List[Dict[str, str]],
    current_query: str,
    retrieved_context: List[str],
    literature_summary: str,
) -> List[BaseMessage]:
    """
    Assembles prompt messages for the novelty benchmarking stream:
    1. SystemMessage with NOVELTY_BENCHMARKING_SYSTEM_PROMPT.
    2. Context of project architecture and problem statement.
    3. Retrieved verified papers with standardized `[@citation_key]` tokens.
    4. Conversational history and current prompt.
    """
    formatted_context_str = format_retrieved_context(retrieved_context)
    system_content = f"{NOVELTY_BENCHMARKING_SYSTEM_PROMPT}\n\n### Project Context & System Architecture:\n{formatted_context_str}"

    messages: List[BaseMessage] = [SystemMessage(content=system_content)]

    pruned_history = history[-4:] if history else []
    for msg in pruned_history:
        role = msg.get("role", "")
        content = (msg.get("content") or "").strip()
        if not content:
            continue
        if role == "user":
            messages.append(HumanMessage(content=content))
        elif role == "assistant":
            messages.append(AIMessage(content=content))

    query_payload = (
        f"User Inquiry: {current_query.strip()}\n\n"
        f"### Validated Academic Literature (arXiv & Semantic Scholar):\n"
        f"{literature_summary}\n\n"
        f"Please perform a deep literature review synthesis and construct the comparative novelty matrix "
        f"contrasting the project against these baseline papers using the four required columns: "
        f"[Architectural Dimension, Existing Literature Baseline, Proposed Project Approach, Defensible Novelty Advantage]."
    )
    messages.append(HumanMessage(content=query_payload))

    return messages
