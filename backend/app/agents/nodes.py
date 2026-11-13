"""
Specialized LangGraph Nodes for IdeaReGen - Ideate, Research, Generate.
Includes Intent Routing, Two-Stage Hierarchical Vector Retrieval, Autonomous Tool Execution, and Prompt Assembly.
"""
import asyncio
import json
import logging
import re
from typing import Any, Dict, List

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.prebuilt import ToolNode

from app.agents.model_provider import (
    ACADEMIC_TOOLS,
    get_fallback_llm,
    get_fallback_llm_with_tools,
    get_llm,
    get_llm_with_tools,
)
from app.agents.prompts import (
    LITERATURE_QUERY_PROMPT,
    ROUTER_SYSTEM_PROMPT,
    build_mentor_messages,
    build_novelty_messages,
)
from app.agents.state import AgentState, IntentType, current_project_id_var
from app.services.academic_search import (
    save_literature_references,
    score_and_filter_papers,
    search_arxiv,
    search_semantic_scholar,
)

logger = logging.getLogger(__name__)

# Valid intents including literature_review
VALID_INTENTS = {
    "context_qa",
    "ideation",
    "methodology_guidance",
    "literature_review",
    "document_generation",
    "stop_document_generation",
    "general",
}


def _heuristic_classify_intent(query: str) -> IntentType:
    """
    Fast rule-based intent classifier as an instant heuristic or fallback.
    """
    q = query.lower().strip()

    # Stop / cancel document generation patterns (check before document generation!)
    stop_gen_patterns = [
        r"\b(stop|cancel|abort|halt|terminate|kill)\b.*?\b(generation|generating|report|paper|manuscript|document|deliverable|drafting|synthesis)\b",
        r"\b(stop generation|cancel generation|abort generation|halt generation|stop document|cancel document|stop paper|cancel paper)\b",
    ]
    for pattern in stop_gen_patterns:
        if re.search(pattern, q):
            return "stop_document_generation"

    # Document generation patterns
    doc_gen_patterns = [
        r"\b(generate|create|build|draft|synthesize|compile|write|make)\b.*?\b(report|paper|manuscript|deliverable|ieee|document)\b",
        r"\b(document generation|generate document|generate report|generate paper|generate research paper)\b",
        r"\b(draft paper|draft report|write paper|write report|create document)\b",
    ]
    for pattern in doc_gen_patterns:
        if re.search(pattern, q):
            return "document_generation"

    # Literature review patterns
    lit_patterns = [
        r"\b(literature|papers|paper|arxiv|semantic scholar|state of the art|sota|prior art|related work|related works|existing research|existing work|academic research|publications|citations|citation|benchmarking|bibliography)\b",
        r"\b(find papers|search papers|survey|has anyone done|who wrote|what papers|recent advances in)\b",
    ]
    for pattern in lit_patterns:
        if re.search(pattern, q):
            return "literature_review"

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
      - 'literature_review': Inquiring about published papers, related works, SOTA, or citations.
      - 'context_qa': Inquiring about uploaded files, documents, or diagrams.
      - 'ideation': Brainstorming ideas, finding novelty, evaluating uniqueness.
      - 'methodology_guidance': Designing system workflows, data pipelines, or project steps.
      - 'general': Standard conversation or clarification.

    Returns:
      {'intent': detected_intent}
    """
    current_query = (state.get("current_query") or "").strip()
    if not current_query:
        return {"intent": "general"}

    # Quick check for pure conversational greetings
    if current_query.lower() in {"hi", "hello", "hey", "good morning", "good evening", "thanks", "thank you"}:
        return {"intent": "general"}

    # Fast heuristic check first (runs in < 1 ms)
    heuristic = _heuristic_classify_intent(current_query)
    if heuristic in {"literature_review", "context_qa", "ideation", "methodology_guidance"}:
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

        for candidate in ["literature_review", "context_qa", "ideation", "methodology_guidance", "general"]:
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

    If intent is 'context_qa', 'ideation', 'methodology_guidance', or 'literature_review':
      - Calls vector_store_service.query_project_hierarchical with final_parent_k=2
      - Enforces a hard cap of 6,000 characters total across all retrieved context
      - Truncates the final chunk cleanly at the last period (.) if cap is exceeded
    Otherwise:
      - Returns empty retrieved_context
    """
    intent = state.get("intent", "general")
    project_id = state.get("project_id", "")
    query = (state.get("current_query") or "").strip()

    if intent in {"context_qa", "ideation", "methodology_guidance", "literature_review"} and project_id and query:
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

            # 1. Anchor with 2-Hop verified Knowledge Graph connections & provenance
            try:
                from app.services.graph_service import ProjectGraphService
                graph_svc = ProjectGraphService(project_id)
                graph_context = graph_svc.query_subgraph_context(query)
                if graph_context:
                    formatted_contexts.append(graph_context)
                    total_chars += len(graph_context)
            except Exception as g_exc:
                logger.debug(f"Knowledge graph subgraph query skipped for '{project_id}': {g_exc}")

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


# ─── LangGraph ToolNode Instance ─────────────────────────────────────────────

# Executes bound academic search tools (search_arxiv, search_semantic_scholar)
tool_node = ToolNode(ACADEMIC_TOOLS, messages_key="messages")


def _extract_search_query(current_query: str, state: AgentState) -> str:
    """
    Extracts a focused search keyword query from the user prompt or active project.
    """
    clean_q = re.sub(r"[^\w\s-]", "", current_query).strip()
    stopwords_pattern = r"^(find|search|show|get|retrieve|look for|give me)?\s*(related|academic|recent)?\s*(papers|paper|literature|research|citations|works)?\s*(about|on|for|regarding)?"
    cleaned = re.sub(stopwords_pattern, "", clean_q, flags=re.IGNORECASE).strip()

    if len(cleaned) >= 3:
        return cleaned

    # Fallback to project title/description if query was generic (e.g. chip click)
    project_id = state.get("project_id", "")
    if project_id:
        try:
            from app.core.config import DB_PATH
            import sqlite3
            with sqlite3.connect(str(DB_PATH)) as conn:
                cur = conn.cursor()
                cur.execute("SELECT title, description FROM projects WHERE id = ?", (project_id,))
                row = cur.fetchone()
                if row:
                    title, desc = row
                    return title or desc or "academic innovation"
        except Exception:
            pass

    # Or from retrieved context
    retrieved = state.get("retrieved_context", [])
    if retrieved:
        first_chunk = retrieved[0]
        text = first_chunk.get("text", "")
        words = [w for w in text.split() if len(w) > 3][:6]
        if words:
            return " ".join(words)

    return clean_q or "academic innovation"


async def agent_reasoning_node(state: AgentState) -> Dict[str, Any]:
    """
    Evaluates query intent and calls the LLM with tool binding if the student asks
    about literature, related works, novelty benchmarking, or prior art.
    Supports primary provider (Gemini) -> fallback provider (Groq) -> autonomous search fallback.
    """
    project_id = state.get("project_id", "")
    if project_id:
        current_project_id_var.set(project_id)

    raw_history = state.get("messages", [])
    history = raw_history[-6:] if raw_history else []
    current_query = state.get("current_query", "")
    retrieved_context = state.get("retrieved_context", [])

    base_messages = build_mentor_messages(
        history=history,
        current_query=current_query,
        retrieved_context=retrieved_context,
    )

    intent = state.get("intent", "general")
    q_lower = current_query.lower()

    should_evaluate_tools = (
        intent in {"literature_review", "ideation"}
        or any(
            kw in q_lower
            for kw in [
                "paper",
                "papers",
                "arxiv",
                "semantic scholar",
                "related work",
                "sota",
                "state of the art",
                "prior art",
                "literature",
                "novelty",
                "who proposed",
                "who invented",
                "citation",
                "citations",
                "benchmarking",
            ]
        )
    )

    if should_evaluate_tools:
        tool_call_successful = False

        # 1. Attempt Primary LLM with tools (e.g. Gemini)
        try:
            logger.info(f"Checking primary LLM with academic tools (intent='{intent}')...")
            primary_llm = get_llm_with_tools(streaming=False, temperature=0.3)
            ai_msg = await asyncio.wait_for(primary_llm.ainvoke(base_messages), timeout=12.0)

            if hasattr(ai_msg, "tool_calls") and ai_msg.tool_calls:
                logger.info(
                    f"Primary LLM decided to call academic tools: "
                    f"{[tc.get('name') for tc in ai_msg.tool_calls]}"
                )
                tool_call_successful = True
                return {"messages": base_messages + [ai_msg]}
        except Exception as primary_exc:
            logger.warning(f"Primary LLM tool reasoning failed ({primary_exc}). Falling back to secondary LLM (Groq)...")

        # 2. Attempt Fallback LLM with tools (Groq)
        if not tool_call_successful:
            try:
                fallback_llm = get_fallback_llm_with_tools(streaming=False, temperature=0.3)
                if fallback_llm:
                    logger.info("Invoking fallback LLM (Groq) with tools for academic search check...")
                    ai_msg = await asyncio.wait_for(fallback_llm.ainvoke(base_messages), timeout=15.0)

                    if hasattr(ai_msg, "tool_calls") and ai_msg.tool_calls:
                        logger.info(
                            f"Fallback LLM (Groq) decided to call academic search tools: "
                            f"{[tc.get('name') for tc in ai_msg.tool_calls]}"
                        )
                        tool_call_successful = True
                        return {"messages": base_messages + [ai_msg]}
            except Exception as fb_exc:
                logger.warning(f"Fallback LLM (Groq) tool reasoning failed: {fb_exc}")

        # 3. Autonomous direct search fallback:
        # If the user explicitly asked for papers (e.g. 'literature_review' intent or 'find papers' query)
        # and neither LLM triggered a tool call (due to failure or model quirks):
        # Directly search arXiv and Semantic Scholar and cache the papers!
        is_explicit_lit_request = intent == "literature_review" or any(
            kw in q_lower
            for kw in [
                "find paper",
                "find papers",
                "search paper",
                "search papers",
                "related paper",
                "related papers",
                "related work",
                "academic paper",
                "academic papers",
                "literature",
            ]
        )
        if is_explicit_lit_request:
            logger.info("Executing autonomous direct academic search fallback...")
            search_query = _extract_search_query(current_query, state)
            try:
                from app.services.academic_search import (
                    search_arxiv as direct_arxiv,
                    search_semantic_scholar as direct_s2,
                    save_references as direct_save,
                )
                papers_arxiv = direct_arxiv(query=search_query, max_results=4)
                papers_s2 = direct_s2(query=search_query, max_results=4)
                all_found = papers_arxiv + papers_s2

                if project_id and all_found:
                    try:
                        direct_save(project_id, all_found)
                    except Exception as s_exc:
                        logger.warning(f"Failed to auto-cache direct search papers: {s_exc}")

                tool_output_lines = [f"Discovered {len(all_found)} peer-reviewed papers for query '{search_query}':"]
                for i, p in enumerate(all_found, 1):
                    authors_str = ", ".join(p.get("authors", [])) or "Unknown Authors"
                    tool_output_lines.append(
                        f"Paper [{i}]:\n"
                        f"  Title: {p.get('title')}\n"
                        f"  Authors: {authors_str}\n"
                        f"  Year: {p.get('year') or p.get('published_year')}\n"
                        f"  URL: {p.get('url')}\n"
                        f"  DOI: {p.get('doi') or 'N/A'}\n"
                        f"  Abstract: {p.get('abstract')}\n"
                        f"  BibTeX: {p.get('bibtex')}"
                    )
                combined_results = "\n\n".join(tool_output_lines) if all_found else f"No papers found for query: '{search_query}'."

                import uuid
                call_id = f"call_{uuid.uuid4().hex[:8]}"
                synthetic_ai = AIMessage(
                    content="",
                    tool_calls=[{
                        "name": "search_arxiv",
                        "args": {"query": search_query},
                        "id": call_id,
                    }],
                )
                synthetic_tool = ToolMessage(
                    content=combined_results,
                    tool_call_id=call_id,
                    name="search_arxiv",
                )
                logger.info(f"Direct academic search successful ({len(all_found)} papers). Forwarding to response generation.")
                return {
                    "messages": base_messages + [synthetic_ai, synthetic_tool],
                    "assembled_messages": base_messages + [synthetic_ai, synthetic_tool],
                }
            except Exception as direct_exc:
                logger.error(f"Autonomous academic search fallback failed: {direct_exc}")

    return {
        "messages": base_messages,
        "assembled_messages": base_messages,
    }


def route_after_agent(state: AgentState) -> str:
    """
    Conditional routing edge function:
    Inspects the last message in state['messages']. If tool_calls are present,
    routes to 'tool_node'; otherwise, routes directly to 'response_node'.
    """
    msgs = state.get("messages", [])
    if msgs:
        last_msg = msgs[-1]
        if hasattr(last_msg, "tool_calls") and last_msg.tool_calls:
            return "tool_node"
    return "response_node"


# ─── Phase 4: Autonomous Literature Review Nodes ──────────────────────────────

async def literature_query_node(state: AgentState) -> Dict[str, Any]:
    """
    Phase 4 Node 1: Prompts the LLM to inspect project context and generate
    2-3 structured academic search queries:
      - Query 1: Focus on core application + domain (e.g., 'wildfire perimeter tracking UAV')
      - Query 2: Focus on specific technical methodology (e.g., 'edge thermal semantic segmentation micro-UAV')
      - Query 3: Focus on communication/system constraints (e.g., 'FANET opportunistic routing GPS-denied')
    """
    project_id = state.get("project_id", "")
    if project_id:
        current_project_id_var.set(project_id)

    current_query = (state.get("current_query") or "").strip()
    retrieved_context = state.get("retrieved_context", [])
    context_str = "\n".join(retrieved_context[:3]) if retrieved_context else "No prior documents uploaded."

    prompt_content = (
        f"{LITERATURE_QUERY_PROMPT}\n\n"
        f"Project Context & Architecture Excerpts:\n{context_str}\n\n"
        f"User Query / Focus:\n{current_query}\n\n"
        f"Generate the 2-3 academic search queries as a JSON array of strings:"
    )

    queries: List[str] = []
    # 1. Attempt primary LLM query generation
    try:
        llm = get_llm(streaming=False, temperature=0.2)
        resp = await asyncio.wait_for(
            llm.ainvoke([HumanMessage(content=prompt_content)]),
            timeout=8.0,
        )
        content = resp.content if isinstance(resp.content, str) else str(resp.content)
        match = re.search(r"\[[\s\S]*?\]", content)
        if match:
            parsed = json.loads(match.group(0))
            if isinstance(parsed, list):
                queries = [re.sub(r"[^\w\s-]", "", str(q)).strip() for q in parsed if str(q).strip()]
    except Exception as exc:
        logger.warning(f"Primary LLM query generation failed ({exc}). Trying fallback...")
        try:
            fb_llm = get_fallback_llm(streaming=False, temperature=0.2)
            if fb_llm:
                resp = await asyncio.wait_for(
                    fb_llm.ainvoke([HumanMessage(content=prompt_content)]),
                    timeout=8.0,
                )
                content = resp.content if isinstance(resp.content, str) else str(resp.content)
                match = re.search(r"\[[\s\S]*?\]", content)
                if match:
                    parsed = json.loads(match.group(0))
                    if isinstance(parsed, list):
                        queries = [re.sub(r"[^\w\s-]", "", str(q)).strip() for q in parsed if str(q).strip()]
        except Exception as fb_exc:
            logger.warning(f"Fallback LLM query generation failed: {fb_exc}")

    # Heuristic fallback if LLM returned fewer than 2 queries
    if len(queries) < 2:
        extracted = _extract_search_query(current_query, state)
        heuristic_queries = [
            extracted,
            f"{extracted} methodology",
            f"{extracted} architecture constraints",
        ]
        seen = set(queries)
        for hq in heuristic_queries:
            if hq not in seen:
                queries.append(hq)
                seen.add(hq)

    queries = queries[:3]
    logger.info(f"Generated {len(queries)} structured literature queries: {queries}")
    return {"search_queries": queries}


async def academic_retrieval_node(state: AgentState) -> Dict[str, Any]:
    """
    Phase 4 Node 2: Executes generated queries across arXiv and Semantic Scholar,
    deduplicates candidates, scores and filters them against the project context,
    persists accepted papers in SQLite, and formats summaries with [@citation_key].
    """
    project_id = state.get("project_id", "")
    if project_id:
        current_project_id_var.set(project_id)

    search_queries = state.get("search_queries") or []
    if not search_queries:
        search_queries = [_extract_search_query(state.get("current_query", ""), state)]

    logger.info(f"Executing academic retrieval across arXiv and Semantic Scholar for queries: {search_queries}")

    all_raw_papers: List[Dict[str, Any]] = []
    for q in search_queries:
        clean_q = q.strip()
        if not clean_q:
            continue
        try:
            arxiv_res = await asyncio.to_thread(search_arxiv, clean_q, 3)
            all_raw_papers.extend(arxiv_res)
        except Exception as a_exc:
            logger.warning(f"arXiv search error for query '{clean_q}': {a_exc}")

        try:
            s2_res = await asyncio.to_thread(search_semantic_scholar, clean_q, 3)
            all_raw_papers.extend(s2_res)
        except Exception as s2_exc:
            logger.warning(f"Semantic Scholar search error for query '{clean_q}': {s2_exc}")

    # Deduplicate candidates across queries by normalized title
    deduped: List[Dict[str, Any]] = []
    seen_titles = set()
    for p in all_raw_papers:
        title = (p.get("title") or "").strip()
        norm_t = re.sub(r"[^a-z0-9]", "", title.lower())
        if norm_t and norm_t not in seen_titles:
            seen_titles.add(norm_t)
            deduped.append(p)

    logger.info(f"Retrieved {len(deduped)} unique candidate papers across all queries.")

    # Build project context for embedding-based relevance scoring
    retrieved_context = state.get("retrieved_context", [])
    problem_statement = "\n".join(retrieved_context) if retrieved_context else state.get("current_query", "")

    # Score and filter papers using local CPU embedding similarity
    scored_papers = score_and_filter_papers(problem_statement, deduped, threshold=0.65)
    logger.info(f"Filtered {len(scored_papers)} validated papers (threshold >= 0.65).")

    # Persist validated papers to SQLite literature_cache
    if project_id and scored_papers:
        try:
            save_literature_references(project_id, scored_papers)
            logger.info(f"Persisted {len(scored_papers)} papers to SQLite for project '{project_id}'")
        except Exception as db_exc:
            logger.warning(f"Failed to persist literature references to SQLite: {db_exc}")

    # Build formatted paper summaries containing standardized citation tokens [@citation_key]
    summary_blocks: List[str] = []
    for idx, p in enumerate(scored_papers[:6], start=1):
        cite_key = p.get("citation_key") or f"ref{idx}"
        authors_list = p.get("authors") or []
        authors_str = ", ".join(authors_list[:3])
        if len(authors_list) > 3:
            authors_str += " et al."
        if not authors_str:
            authors_str = "Unknown Authors"

        year_str = str(p.get("year") or p.get("published_year") or "N/A")
        venue_str = p.get("venue") or "arXiv"
        category_str = p.get("category", "methodology").upper()
        score_val = p.get("relevance_score", 0.0)
        abstract = p.get("abstract") or "No abstract available."
        abstract_snippet = abstract[:350] + ("..." if len(abstract) > 350 else "")

        summary_blocks.append(
            f"Paper [{idx}] - Token: `[@{cite_key}]`\n"
            f"  Title: {p.get('title')}\n"
            f"  Authors: {authors_str} ({year_str})\n"
            f"  Venue: {venue_str} | Classification: [{category_str}] | Relevance Score: {score_val:.2f}\n"
            f"  URL: {p.get('url') or 'N/A'}\n"
            f"  DOI: {p.get('doi') or 'N/A'}\n"
            f"  Abstract Excerpt: {abstract_snippet}"
        )

    formatted_summary = (
        "\n\n".join(summary_blocks)
        if summary_blocks
        else "No relevant peer-reviewed literature found matching the search criteria."
    )

    return {
        "retrieved_papers": scored_papers,
        "literature_summary": formatted_summary,
    }


async def novelty_benchmarking_node(state: AgentState) -> Dict[str, Any]:
    """
    Phase 4 Node 3: Benchmarks project architecture alongside top retrieved baseline papers.
    Constructs assembled messages for the LLM stream to synthesize the comparative review
    and the structured 4-column markdown comparison matrix:
    [Architectural Dimension, Existing Literature Baseline, Proposed Project Approach, Defensible Novelty Advantage]
    """
    raw_history = state.get("messages", [])
    history = raw_history[-4:] if raw_history else []
    current_query = state.get("current_query", "")
    retrieved_context = state.get("retrieved_context", [])
    literature_summary = state.get("literature_summary", "")

    assembled_messages = build_novelty_messages(
        history=history,
        current_query=current_query,
        retrieved_context=retrieved_context,
        literature_summary=literature_summary,
    )

    logger.info("Assembled novelty benchmarking messages for stream execution.")
    return {
        "assembled_messages": assembled_messages,
        "literature_summary": literature_summary,
    }


async def document_generation_node(state: AgentState) -> Dict[str, Any]:
    """
    Handles autonomous document generation triggered via chat copilot prompts.
    Parses document type, format, length, creates GeneratedDocument, spawns
    run_document_generation_worker in the background, and prepares direct assistant feedback.
    """
    import asyncio
    import uuid
    import time
    from app.core.storage import ensure_project_storage, sanitize_filename, safe_resolve_path
    from app.db.database import async_session_factory
    from app.db.models import GeneratedDocument, Project
    from app.api.documents import _DOCUMENT_PROGRESS, run_document_generation_worker

    project_id = state.get("project_id", "")
    query = (state.get("current_query") or "").strip()
    q = query.lower()

    # Determine doc_type
    doc_type = "report"
    if any(k in q for k in ["ieee", "research paper", "paper", "conference paper", "journal"]):
        doc_type = "ieee"
    elif "report" in q:
        doc_type = "report"
    else:
        if project_id:
            try:
                async with async_session_factory() as session:
                    p = await session.get(Project, project_id)
                    if p and p.target_type == "ieee":
                        doc_type = "ieee"
            except Exception:
                pass

    # Determine format
    doc_format = "pdf"
    if "docx" in q or "word" in q:
        doc_format = "docx"

    # Determine target page count
    page_count = 6
    page_match = re.search(r"(\d+)[\s\-_]*(?:page|pages|pg|pgs)", q)
    if page_match:
        try:
            page_count = max(2, min(20, int(page_match.group(1))))
        except Exception:
            page_count = 6

    # Determine title
    title_match = re.search(r"['\"]([^'\"]+)['\"]", query)
    if title_match:
        base_title = title_match.group(1).strip()
    else:
        prefix = "Research_Paper" if doc_type == "ieee" else "Project_Report"
        base_title = f"{prefix}_{int(time.time())}"

    safe_title = sanitize_filename(base_title)
    doc_id = str(uuid.uuid4())

    _, output_dir = ensure_project_storage(project_id)
    filename = f"{safe_title}.{doc_format}"
    file_path = safe_resolve_path(output_dir, filename)

    # Insert initial record into SQLite
    try:
        async with async_session_factory() as session:
            new_doc = GeneratedDocument(
                id=doc_id,
                project_id=project_id,
                title=safe_title,
                doc_type=doc_type,
                format=doc_format,
                page_count=page_count,
                file_path=str(file_path),
                status="generating",
            )
            session.add(new_doc)
            await session.commit()
    except Exception as exc:
        logger.error(f"Failed to persist initial GeneratedDocument: {exc}")

    # Set in-memory tracker
    _DOCUMENT_PROGRESS[doc_id] = {
        "document_id": doc_id,
        "status": "generating",
        "current_section": "Queued from Copilot consultation...",
        "progress_percent": 5,
        "error": None,
    }

    # Dispatch background worker
    asyncio.create_task(
        run_document_generation_worker(
            project_id=project_id,
            doc_id=doc_id,
            doc_type=doc_type,
            doc_format=doc_format,
            page_count=page_count,
            safe_title=safe_title,
            output_file_path=file_path,
        )
    )

    doc_label = "Two-Column IEEE Research Paper" if doc_type == "ieee" else "Comprehensive Project Report"
    direct_msg = (
        f"🚀 **Autonomous Document Generation Initiated!**\n\n"
        f"I have triggered the complete synthesis pipeline for your project deliverable:\n\n"
        f"- **Title:** `{safe_title.replace('_', ' ')}`\n"
        f"- **Document Type:** {doc_label}\n"
        f"- **Format:** {doc_format.upper()} (with companion DOCX, LaTeX & BibTeX)\n"
        f"- **Target Length:** ~{page_count} pages\n\n"
        f"The drafting worker is now running in the background. You can observe the real-time section drafting and compilation progress directly in the **Right Panel**. Once compilation is complete, you can preview the document or download it immediately!"
    )

    return {
        "intent": "document_generation",
        "direct_response": direct_msg,
    }


async def stop_document_generation_node(state: AgentState) -> Dict[str, Any]:
    """
    Halts active document generation for the project, wipes incomplete files,
    purges the database record, and provides an immediate confirmation in chat.
    """
    project_id = state.get("project_id", "")
    from app.api.documents import stop_project_generating_documents

    stopped_titles = await stop_project_generating_documents(project_id)
    if stopped_titles:
        titles_str = ", ".join([f"**'{t}'**" for t in stopped_titles])
        msg = (
            f"🛑 **Document Generation Stopped**\n\n"
            f"Active generation for {titles_str} was immediately halted.\n\n"
            f"- **Storage Preserved**: All unfinished deliverable files (.pdf, .docx, .tex, .md) and temporary logs were deleted.\n"
            f"- **Database Updated**: In-progress generation records and cache states were removed.\n\n"
            f"You can start a new generation from the Right Panel or simply ask me whenever you are ready!"
        )
    else:
        msg = "ℹ️ No active document or paper generation is currently running for this project."

    return {
        "intent": "stop_document_generation",
        "direct_response": msg,
    }


async def response_node(state: AgentState) -> Dict[str, Any]:
    if state.get("direct_response"):
        return {
            "assembled_messages": [],
            "direct_response": state["direct_response"],
        }
    """
    Finalizes the assembled prompt messages for streaming.
    If novelty_benchmarking_node set assembled_messages, preserve it.
    If tool_node executed, state['messages'] includes the ToolMessages containing
    verified paper results from arXiv and Semantic Scholar.
    """
    if state.get("assembled_messages"):
        return {"assembled_messages": state["assembled_messages"]}

    msgs = state.get("messages", [])
    if msgs:
        return {"assembled_messages": msgs}

    raw_history = state.get("messages", [])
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

