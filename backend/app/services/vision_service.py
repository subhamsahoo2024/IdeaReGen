"""
Vision Service for IdeaReGen - Ideate, Research, Generate.
Supports:
1. Offline Diagram Parsing via local Ollama Moondream with sequential RAM eviction
   (unloads text models before running, keep_alive=0, 75s timeout, num_thread=4).
2. Cloud Diagram Parsing via Google Gemini API fallback.
"""
import asyncio
import base64
import logging
import os
from pathlib import Path
from typing import Any, Dict, Optional, Union

import httpx

from app.core.config import (
    GEMINI_API_KEY,
    LLM_BACKEND,
    LOCAL_VISION_MODEL,
    OLLAMA_BASE_URL,
    OLLAMA_KEEP_ALIVE,
    OLLAMA_NUM_THREAD,
    VISION_TIMEOUT_SECONDS,
)
from app.agents.model_provider import unload_ollama_models

logger = logging.getLogger(__name__)

OFFLINE_DIAGRAM_PROMPT = (
    "Analyze this system architecture diagram. "
    "Extract all node names, data flow connections, and hardware components into a structured Markdown summary."
)


class VisionServiceException(Exception):
    """Custom exception raised during vision parsing errors."""
    pass


async def _analyze_diagram_local(
    image_path: Path,
    base_url: str,
    model_name: str,
    timeout_seconds: float,
) -> str:
    """
    Executes local Moondream vision inference via raw Ollama HTTP API:
    - Pre-emptively purges text models from memory via unload_ollama_models().
    - Encodes image bytes to Base64.
    - Sets keep_alive=0 so weights drop immediately.
    - Enforces hard client-side timeout (60-90s) with emergency memory eviction on timeout.
    """
    logger.info(f"Local Vision: Evicting text models from RAM before invoking '{model_name}'...")
    try:
        await unload_ollama_models(except_model=model_name)
    except Exception as exc:
        logger.warning(f"Local Vision: Pre-emptive model eviction warning: {exc}")

    # Read and encode image
    try:
        with open(image_path, "rb") as img_file:
            encoded_image = base64.b64encode(img_file.read()).decode("utf-8")
    except Exception as err:
        raise VisionServiceException(f"Failed to read image file at '{image_path}': {err}") from err

    url = f"{base_url}/api/generate"
    payload = {
        "model": model_name,
        "prompt": OFFLINE_DIAGRAM_PROMPT,
        "images": [encoded_image],
        "stream": False,
        "keep_alive": OLLAMA_KEEP_ALIVE,
        "options": {
            "num_thread": OLLAMA_NUM_THREAD,
        },
    }

    logger.info(
        f"Local Vision: Sending request to {url} (model={model_name}, timeout={timeout_seconds}s, keep_alive=0)..."
    )

    try:
        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            resp = await client.post(url, json=payload)
            if resp.status_code == 200:
                data = resp.json()
                extracted_text = data.get("response", "").strip()
                if not extracted_text:
                    raise VisionServiceException("Ollama returned an empty response for diagram parsing.")
                logger.info(f"Local Vision: Successfully extracted {len(extracted_text)} characters using {model_name}.")
                return extracted_text
            else:
                raise VisionServiceException(
                    f"Ollama vision API error (HTTP {resp.status_code}): {resp.text}"
                )
    except httpx.TimeoutException as timeout_err:
        logger.error(
            f"Local Vision: Moondream processing timed out after {timeout_seconds}s. Aborting and flushing memory..."
        )
        # Emergency memory flush to prevent runaway thermal throttling
        try:
            await unload_ollama_models()
        except Exception:
            pass
        raise VisionServiceException(
            f"Vision processing timed out after {timeout_seconds} seconds. "
            "Model memory has been evicted to preserve system resources."
        ) from timeout_err
    except httpx.ConnectError as conn_err:
        raise VisionServiceException(
            f"Could not connect to Ollama service at '{base_url}'. "
            "Please ensure Ollama is installed and running."
        ) from conn_err
    except Exception as exc:
        # Flush memory on unknown failure
        try:
            await unload_ollama_models()
        except Exception:
            pass
        raise VisionServiceException(f"Local vision analysis failed: {exc}") from exc


async def _analyze_diagram_cloud(image_path: Path) -> str:
    """
    Executes cloud diagram parsing using the existing Gemini vision pipeline.
    """
    try:
        from app.services.vision_parser import analyze_project_diagram
        result = analyze_project_diagram(image_path)
        summary = result.get("summary", "")
        if summary:
            return summary
        return str(result)
    except Exception as exc:
        logger.error(f"Cloud vision analysis failed: {exc}")
        raise VisionServiceException(f"Cloud vision parsing error: {exc}") from exc


async def analyze_diagram(
    image_path: Union[str, Path],
    llm_backend: Optional[str] = None,
) -> str:
    """
    Analyzes an architecture diagram or sketch and returns a structured Markdown summary.
    
    Args:
        image_path: File system path to the diagram image.
        llm_backend: Provider mode ('local' or 'cloud'). If omitted, defaults to LLM_BACKEND env var.
        
    Returns:
        Structured Markdown summary describing nodes, data flows, and hardware components.
    """
    path = Path(image_path)
    if not path.is_file():
        raise FileNotFoundError(f"Diagram image not found: {image_path}")

    backend_mode = (llm_backend or os.getenv("LLM_BACKEND") or LLM_BACKEND or "cloud").strip().lower()
    base_url = (os.getenv("OLLAMA_BASE_URL") or OLLAMA_BASE_URL or "http://localhost:11434").rstrip("/")
    vision_model = os.getenv("LOCAL_VISION_MODEL") or LOCAL_VISION_MODEL or "moondream"
    timeout = float(os.getenv("VISION_TIMEOUT_SECONDS") or VISION_TIMEOUT_SECONDS or 75.0)

    if backend_mode == "local":
        return await _analyze_diagram_local(
            image_path=path,
            base_url=base_url,
            model_name=vision_model,
            timeout_seconds=timeout,
        )
    else:
        return await _analyze_diagram_cloud(image_path=path)

