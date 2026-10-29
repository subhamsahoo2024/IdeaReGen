"""
LLM Provider Abstraction for IdeaReGen - Ideate, Research, Generate.
Supports Google Gemini (via langchain-google-genai) and Groq (via langchain-groq)
with fast timeouts, active model sanitization, and automatic fallback.
"""
import logging
import os
from typing import Any, Dict, List, Optional, Sequence, Tuple

from langchain_core.language_models.chat_models import BaseChatModel

from app.core.config import (
    GEMINI_API_KEY,
    GEMINI_CHAT_MODEL,
    GROQ_API_KEY,
    GROQ_MODEL,
)

logger = logging.getLogger(__name__)


def _is_valid_gemini_key(key: str) -> bool:
    k = key.strip()
    return bool(k and not k.startswith("your_") and len(k) > 10)


def _is_valid_groq_key(key: str) -> bool:
    k = key.strip()
    return bool(k and not k.startswith("your_") and k.startswith("gsk_"))


def _resolve_gemini_model(model_name: Optional[str] = None) -> str:
    if model_name:
        return model_name
    env_model = (os.getenv("GEMINI_CHAT_MODEL") or GEMINI_CHAT_MODEL or "").strip()
    return env_model or "gemini-3.8-flash"


def _resolve_groq_model(model_name: Optional[str] = None) -> str:
    if model_name:
        return model_name
    env_model = (os.getenv("GROQ_MODEL") or GROQ_MODEL or "").strip()
    return env_model or "openai/gpt-oss-120b"


def determine_primary_and_fallback_providers(
    explicit_provider: Optional[str] = None,
) -> Tuple[str, Optional[str]]:
    """
    Determines primary and secondary LLM providers based on environment keys.
    """
    env_provider = (os.getenv("LLM_PROVIDER") or "").strip().lower()
    chosen = explicit_provider or env_provider

    gemini_key = (os.getenv("GEMINI_API_KEY") or GEMINI_API_KEY or "").strip()
    groq_key = (os.getenv("GROQ_API_KEY") or GROQ_API_KEY or "").strip()

    has_groq = _is_valid_groq_key(groq_key)
    has_gemini = bool(gemini_key and not gemini_key.startswith("your_"))

    if chosen == "groq" and has_groq:
        return "groq", ("gemini" if has_gemini else None)
    if chosen == "gemini" and has_gemini:
        return "gemini", ("groq" if has_groq else None)

    # Auto-detect best provider:
    # If Groq key is present and valid, and Gemini key does not start with AIzaSy,
    # prioritize Groq to avoid Google 400/404 errors.
    if has_groq and not _is_valid_gemini_key(gemini_key):
        return "groq", ("gemini" if has_gemini else None)

    if has_gemini:
        return "gemini", ("groq" if has_groq else None)

    if has_groq:
        return "groq", None

    return "none", None


def get_llm(
    streaming: bool = True,
    temperature: float = 0.5,
    provider: Optional[str] = None,
    model_name: Optional[str] = None,
) -> BaseChatModel:
    """
    Returns an instantiated LangChain chat model for the primary provider.
    Enforces max_retries=1 and timeout=12.0 so errors fail fast without blocking.
    """
    clamped_temp = max(0.4, min(0.6, float(temperature)))
    primary_prov, _ = determine_primary_and_fallback_providers(provider)

    gemini_key = (os.getenv("GEMINI_API_KEY") or GEMINI_API_KEY or "").strip()
    groq_key = (os.getenv("GROQ_API_KEY") or GROQ_API_KEY or "").strip()

    if primary_prov == "groq" or (groq_key and primary_prov != "gemini"):
        resolved_model = _resolve_groq_model(model_name)
        try:
            from langchain_groq import ChatGroq

            logger.info(
                f"Initializing Groq Chat model: '{resolved_model}' (temp={clamped_temp}, streaming={streaming})"
            )
            return ChatGroq(
                model_name=resolved_model,
                groq_api_key=groq_key,
                temperature=clamped_temp,
                streaming=streaming,
                max_retries=1,
                timeout=15.0,
            )
        except Exception as exc:
            logger.error(f"Failed to initialize ChatGroq ('{resolved_model}'): {exc}")
            if primary_prov != "groq":
                pass
            else:
                raise

    if primary_prov == "gemini" or gemini_key:
        resolved_model = _resolve_gemini_model(model_name)
        os.environ.setdefault("GEMINI_API_KEY", gemini_key)
        try:
            from langchain_google_genai import ChatGoogleGenerativeAI

            logger.info(
                f"Initializing Google Gemini Chat model: '{resolved_model}' (temp={clamped_temp}, streaming={streaming})"
            )
            try:
                return ChatGoogleGenerativeAI(
                    model=resolved_model,
                    api_key=gemini_key,
                    temperature=clamped_temp,
                    streaming=streaming,
                    max_retries=1,
                    timeout=12.0,
                )
            except TypeError:
                return ChatGoogleGenerativeAI(
                    model=resolved_model,
                    google_api_key=gemini_key,
                    temperature=clamped_temp,
                    streaming=streaming,
                    max_retries=1,
                    timeout=12.0,
                )
        except Exception as exc:
            logger.warning(
                f"Failed to initialize ChatGoogleGenerativeAI ('{resolved_model}'): {exc}"
            )
            if groq_key and primary_prov != "groq":
                logger.info("Auto-switching to Groq provider due to Gemini initialization failure...")
                return get_llm(
                    streaming=streaming,
                    temperature=temperature,
                    provider="groq",
                    model_name=model_name,
                )
            raise

    raise RuntimeError(
        "No active LLM provider configured. Please provide a valid GROQ_API_KEY or GEMINI_API_KEY in backend/.env"
    )


def get_fallback_llm(
    streaming: bool = True,
    temperature: float = 0.5,
) -> Optional[BaseChatModel]:
    """
    Returns an alternative LLM provider model if available for fallback.
    """
    primary_prov, fallback_prov = determine_primary_and_fallback_providers()
    if not fallback_prov:
        groq_key = (os.getenv("GROQ_API_KEY") or GROQ_API_KEY or "").strip()
        if _is_valid_groq_key(groq_key) and primary_prov != "groq":
            fallback_prov = "groq"
        else:
            return None

    try:
        return get_llm(
            streaming=streaming,
            temperature=temperature,
            provider=fallback_prov,
        )
    except Exception as exc:
        logger.warning(f"Could not initialize fallback LLM ({fallback_prov}): {exc}")
        return None


# ─── Academic Literature Discovery Tools ─────────────────────────────────────

from langchain_core.tools import tool
from app.services.academic_search import (
    search_arxiv as academic_search_arxiv,
    search_semantic_scholar as academic_search_semantic_scholar,
    save_references,
)
from app.agents.state import current_project_id_var


@tool
def search_arxiv(query: str, max_results: int = 5) -> str:
    """Search arXiv academic repository for peer-reviewed research papers and preprints.
    Extracts verified Title, Authors, Published Year, Abstract, URL, and DOI.
    Args:
        query: Academic keywords, methodology terms, or topic to search.
        max_results: Maximum number of papers to retrieve (default: 5).
    """
    papers = academic_search_arxiv(query=query, max_results=max_results)
    if not papers:
        return f"No papers found on arXiv for query: '{query}'."

    # Automatically persist to project literature cache if active project ID is in context
    pid = current_project_id_var.get(None)
    if pid:
        try:
            save_references(pid, papers)
        except Exception as exc:
            logger.warning(f"Failed to auto-cache arXiv papers to SQLite: {exc}")

    entries = []
    for i, p in enumerate(papers, 1):
        authors = ", ".join(p.get("authors", [])) or "Unknown Authors"
        entries.append(
            f"Paper [{i}]:\n"
            f"  Title: {p.get('title')}\n"
            f"  Authors: {authors}\n"
            f"  Year: {p.get('year') or p.get('published_year')}\n"
            f"  URL: {p.get('url')}\n"
            f"  DOI: {p.get('doi') or 'N/A'}\n"
            f"  Abstract: {p.get('abstract')}\n"
            f"  BibTeX: {p.get('bibtex')}"
        )
    return "\n\n".join(entries)


@tool
def search_semantic_scholar(query: str, max_results: int = 5) -> str:
    """Search Semantic Scholar Graph API for academic publications, citations, and related works.
    Extracts verified Title, Authors, Abstract, Year, URL, DOI, and BibTeX citations.
    Args:
        query: Academic keywords, paper title, or research topic to search.
        max_results: Maximum number of papers to retrieve (default: 5).
    """
    papers = academic_search_semantic_scholar(query=query, max_results=max_results)
    if not papers:
        return f"No papers found on Semantic Scholar for query: '{query}'."

    # Automatically persist to project literature cache if active project ID is in context
    pid = current_project_id_var.get(None)
    if pid:
        try:
            save_references(pid, papers)
        except Exception as exc:
            logger.warning(f"Failed to auto-cache Semantic Scholar papers to SQLite: {exc}")

    entries = []
    for i, p in enumerate(papers, 1):
        authors = ", ".join(p.get("authors", [])) or "Unknown Authors"
        entries.append(
            f"Paper [{i}]:\n"
            f"  Title: {p.get('title')}\n"
            f"  Authors: {authors}\n"
            f"  Year: {p.get('year') or p.get('published_year')}\n"
            f"  URL: {p.get('url')}\n"
            f"  DOI: {p.get('doi') or 'N/A'}\n"
            f"  Abstract: {p.get('abstract')}\n"
            f"  BibTeX: {p.get('bibtex')}"
        )
    return "\n\n".join(entries)


ACADEMIC_TOOLS = [search_arxiv, search_semantic_scholar]


def get_llm_with_tools(
    tools: Optional[List[Any]] = None,
    streaming: bool = False,
    temperature: float = 0.4,
    provider: Optional[str] = None,
    model_name: Optional[str] = None,
) -> BaseChatModel:
    """
    Instantiates the chat model and binds academic search tools:
    llm_with_tools = llm.bind_tools([search_arxiv, search_semantic_scholar])
    """
    llm = get_llm(
        streaming=streaming,
        temperature=temperature,
        provider=provider,
        model_name=model_name,
    )
    bound_tools = tools if tools is not None else ACADEMIC_TOOLS
    return llm.bind_tools(bound_tools)


def get_fallback_llm_with_tools(
    tools: Optional[List[Any]] = None,
    streaming: bool = False,
    temperature: float = 0.4,
) -> Optional[BaseChatModel]:
    """
    Returns a fallback chat model bound with academic search tools if available.
    """
    fb = get_fallback_llm(streaming=streaming, temperature=temperature)
    if not fb:
        return None
    bound_tools = tools if tools is not None else ACADEMIC_TOOLS
    try:
        return fb.bind_tools(bound_tools)
    except Exception as exc:
        logger.warning(f"Fallback LLM does not support tool binding ({exc}). Returning raw fallback LLM.")
        return fb

