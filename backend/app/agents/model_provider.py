"""
LLM Provider Abstraction for IdeaReGen - Ideate, Research, Generate.
Supports:
1. Local Ollama Execution: qwen2.5:3b / phi3:mini with strict sequential RAM management (keep_alive=0,
   explicit unload calls, 1.5s OS memory flush pause, context capped at 2048, threads capped at 4).
2. Cloud APIs: Google Gemini (via langchain-google-genai) and Groq (via langchain-groq) with fast timeouts
   and automatic fallback.
"""
import asyncio
import logging
import os
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

import httpx
import requests
from langchain_core.language_models.chat_models import BaseChatModel

from app.core.config import (
    GEMINI_API_KEY,
    GEMINI_CHAT_MODEL,
    GROQ_API_KEY,
    GROQ_MODEL,
    LLM_BACKEND,
    LOCAL_TEXT_MODEL,
    LOCAL_VISION_MODEL,
    OLLAMA_BASE_URL,
    OLLAMA_KEEP_ALIVE,
    OLLAMA_NUM_CTX,
    OLLAMA_NUM_THREAD,
    OLLAMA_VISION_MODEL,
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


def _resolve_local_text_model(model_name: Optional[str] = None) -> str:
    if model_name:
        return model_name
    env_model = (os.getenv("LOCAL_TEXT_MODEL") or os.getenv("OLLAMA_CHAT_MODEL") or LOCAL_TEXT_MODEL or "").strip()
    return env_model or "qwen2.5:3b"


# ─── Strict Sequential RAM & Hot Context Management (16GB Optimization) ────────

def _is_same_model(name_a: Optional[str], name_b: Optional[str]) -> bool:
    """Checks whether two model names refer to the same underlying model, ignoring tags like :latest."""
    if not name_a or not name_b:
        return False
    a = name_a.strip().lower()
    b = name_b.strip().lower()
    if a == b:
        return True
    a_base = a[:-7] if a.endswith(":latest") else a
    b_base = b[:-7] if b.endswith(":latest") else b
    if a_base == b_base:
        return True
    return a.startswith(f"{b}:") or b.startswith(f"{a}:")


async def unload_ollama_models(except_model: Optional[str] = None) -> List[str]:
    """
    Unloads active models from Ollama to ensure strict sequential RAM execution on 16GB systems.
    Sends raw POST requests to http://localhost:11434/api/generate with {"keep_alive": 0}.
    Enforces a 1.5s asynchronous pause ONLY when competing models were actively evicted,
    allowing the OS to physically reclaim pages without penalizing warm hot-context calls.
    """
    base_url = (os.getenv("OLLAMA_BASE_URL") or OLLAMA_BASE_URL or "http://localhost:11434").rstrip("/")
    unloaded: List[str] = []
    targets: set[str] = set()
    ps_succeeded = False

    # 1. Discover currently loaded models in Ollama VRAM/RAM via /api/ps
    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            resp = await client.get(f"{base_url}/api/ps")
            if resp.status_code == 200:
                ps_succeeded = True
                data = resp.json()
                for item in data.get("models", []):
                    name = item.get("name") or item.get("model")
                    if name:
                        targets.add(name)
    except Exception as exc:
        logger.debug(f"Could not reach Ollama /api/ps ({exc}); checking fallback candidates.")

    # 2. Only if /api/ps was unreachable/failed, fall back to known model candidates
    if not ps_succeeded:
        known_candidates = [
            LOCAL_TEXT_MODEL,
            LOCAL_VISION_MODEL,
            OLLAMA_VISION_MODEL,
            "qwen2.5:3b",
            "phi3:mini",
            "moondream",
            "moondream2",
        ]
        for m in known_candidates:
            if m:
                targets.add(m)

    # 3. Filter out except_model if specified
    if except_model:
        targets = {m for m in targets if not _is_same_model(m, except_model)}

    if not targets:
        return []

    # 4. Issue explicit POST /api/generate with keep_alive: 0
    async with httpx.AsyncClient(timeout=6.0) as client:
        for model_name in targets:
            try:
                resp = await client.post(
                    f"{base_url}/api/generate",
                    json={"model": model_name, "keep_alive": 0},
                )
                if resp.status_code in (200, 404):
                    unloaded.append(model_name)
                    logger.info(f"Ollama RAM controller: evicted '{model_name}' (status={resp.status_code})")
            except Exception as exc:
                logger.debug(f"RAM controller: failed to evict '{model_name}': {exc}")

    # 5. OS Memory Reclamation Delay (1.5s) only when models were actively evicted
    if unloaded:
        logger.info(
            f"Ollama RAM controller: paused 1.5s for OS memory flush. Models evicted: {unloaded}"
        )
        await asyncio.sleep(1.5)
    return unloaded


def sync_unload_ollama_models(except_model: Optional[str] = None) -> List[str]:
    """
    Synchronous version of unload_ollama_models for synchronous call sites.
    Only pauses for 1.5s if competing models were actively evicted.
    """
    base_url = (os.getenv("OLLAMA_BASE_URL") or OLLAMA_BASE_URL or "http://localhost:11434").rstrip("/")
    targets: set[str] = set()
    unloaded: List[str] = []
    ps_succeeded = False

    try:
        resp = requests.get(f"{base_url}/api/ps", timeout=3.0)
        if resp.status_code == 200:
            ps_succeeded = True
            for item in resp.json().get("models", []):
                name = item.get("name") or item.get("model")
                if name:
                    targets.add(name)
    except Exception:
        pass

    if not ps_succeeded:
        known_candidates = [
            LOCAL_TEXT_MODEL,
            LOCAL_VISION_MODEL,
            OLLAMA_VISION_MODEL,
            "qwen2.5:3b",
            "phi3:mini",
            "moondream",
            "moondream2",
        ]
        for m in known_candidates:
            if m:
                targets.add(m)

    if except_model:
        targets = {m for m in targets if not _is_same_model(m, except_model)}

    if not targets:
        return []

    for model_name in targets:
        try:
            r = requests.post(
                f"{base_url}/api/generate",
                json={"model": model_name, "keep_alive": 0},
                timeout=5.0,
            )
            if r.status_code in (200, 404):
                unloaded.append(model_name)
        except Exception:
            pass

    if unloaded:
        time.sleep(1.5)
    return unloaded


def get_local_llm(
    streaming: bool = True,
    temperature: float = 0.5,
    model_name: Optional[str] = None,
    keep_alive: Optional[Union[str, int]] = None,
) -> BaseChatModel:
    """
    Returns an instantiated LangChain ChatOllama client configured for local Ollama execution.
    Applies optimized memory strategy:
      - Unloads competing models (especially vision models like moondream) before loading
      - Maintains hot context via keep_alive (default OLLAMA_KEEP_ALIVE, e.g. "60s" or "5m")
        during sequential chapter/section drafting to preserve the KV cache and avoid disk thrashing
      - Targeted eviction (keep_alive=0) is performed when switching modalities or when doc generation concludes
      - num_ctx capped to 2048 to prevent memory bloat
      - num_thread capped to 4 to prevent CPU throttling
    """
    clamped_temp = max(0.1, min(0.7, float(temperature)))
    resolved_model = _resolve_local_text_model(model_name)
    base_url = (os.getenv("OLLAMA_BASE_URL") or OLLAMA_BASE_URL or "http://localhost:11434").rstrip("/")
    active_keep_alive = keep_alive if keep_alive is not None else OLLAMA_KEEP_ALIVE

    # Evict competing vision models before instantiating text model
    try:
        sync_unload_ollama_models(except_model=resolved_model)
    except Exception as exc:
        logger.warning(f"Could not execute pre-emptive model eviction: {exc}")

    try:
        from langchain_ollama import ChatOllama

        logger.info(
            f"Initializing local ChatOllama model: '{resolved_model}' at {base_url} "
            f"(num_ctx={OLLAMA_NUM_CTX}, num_thread={OLLAMA_NUM_THREAD}, keep_alive={active_keep_alive}, streaming={streaming})"
        )
        return ChatOllama(
            base_url=base_url,
            model=resolved_model,
            temperature=clamped_temp,
            streaming=streaming,
            keep_alive=active_keep_alive,
            num_ctx=OLLAMA_NUM_CTX,
            num_thread=OLLAMA_NUM_THREAD,
        )
    except ImportError:
        logger.error("langchain-ollama is not installed. Please install langchain-ollama.")
        raise


def determine_primary_and_fallback_providers(
    explicit_provider: Optional[str] = None,
) -> Tuple[str, Optional[str]]:
    """
    Determines primary and secondary LLM providers based on environment keys and backend setting.
    """
    backend_mode = (os.getenv("LLM_BACKEND") or LLM_BACKEND or "cloud").strip().lower()
    if backend_mode == "local" or explicit_provider in ("local", "ollama"):
        return "local", None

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
    keep_alive: Optional[Union[str, int]] = None,
) -> BaseChatModel:
    """
    Returns an instantiated LangChain chat model.
    If LLM_BACKEND is 'local' (or provider is 'local'/'ollama'), returns ChatOllama.
    Otherwise returns Cloud providers (Groq/Gemini) with fast timeouts and automatic fallback.
    """
    backend_mode = (os.getenv("LLM_BACKEND") or LLM_BACKEND or "cloud").strip().lower()

    if backend_mode == "local" or provider in ("local", "ollama"):
        return get_local_llm(
            streaming=streaming,
            temperature=temperature,
            model_name=model_name,
            keep_alive=keep_alive,
        )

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
        "No active LLM provider configured. Please provide a valid GROQ_API_KEY or GEMINI_API_KEY in backend/.env, "
        "or set LLM_BACKEND=local with Ollama running."
    )


def get_fallback_llm(
    streaming: bool = True,
    temperature: float = 0.5,
    keep_alive: Optional[Union[str, int]] = None,
) -> Optional[BaseChatModel]:
    """
    Returns an alternative LLM provider model if available for fallback.
    """
    backend_mode = (os.getenv("LLM_BACKEND") or LLM_BACKEND or "cloud").strip().lower()
    if backend_mode == "local":
        # In local mode, fallback can be secondary local model or None
        return None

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
            keep_alive=keep_alive,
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
