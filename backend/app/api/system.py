"""
System API routes for IdeaReGen - Ideate, Research, Generate.
Provides backend provider status, dynamic cloud/local switching, and Ollama health inspection.
"""
import logging
import os
from typing import Any, Dict, List, Optional

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.core.config import (
    LLM_BACKEND,
    LOCAL_TEXT_MODEL,
    LOCAL_VISION_MODEL,
    OLLAMA_BASE_URL,
    OLLAMA_NUM_CTX,
    OLLAMA_NUM_THREAD,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/system", tags=["system"])


class BackendModeRequest(BaseModel):
    mode: str = Field(..., description="Target backend mode: 'cloud' or 'local'")


@router.get("/backend-status", summary="Get active LLM backend and local model configuration")
async def get_backend_status() -> Dict[str, Any]:
    current_mode = os.getenv("LLM_BACKEND", LLM_BACKEND).strip().lower()
    return {
        "backend": current_mode,
        "ollama_base_url": OLLAMA_BASE_URL,
        "local_text_model": os.getenv("LOCAL_TEXT_MODEL", LOCAL_TEXT_MODEL),
        "local_vision_model": os.getenv("LOCAL_VISION_MODEL", LOCAL_VISION_MODEL),
        "num_ctx": OLLAMA_NUM_CTX,
        "num_thread": OLLAMA_NUM_THREAD,
    }


@router.post("/backend-mode", summary="Switch backend mode dynamically between 'cloud' and 'local'")
async def set_backend_mode(payload: BackendModeRequest) -> Dict[str, Any]:
    mode = payload.mode.strip().lower()
    if mode not in ("cloud", "local"):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid backend mode '{payload.mode}'. Must be 'cloud' or 'local'.",
        )
    os.environ["LLM_BACKEND"] = mode
    logger.info(f"System LLM_BACKEND dynamically switched to '{mode}'")
    return {
        "status": "ok",
        "backend": mode,
        "message": f"Successfully switched backend mode to {mode}",
    }


@router.get("/ollama-status", summary="Check reachability of local Ollama server and list models")
async def get_ollama_status() -> Dict[str, Any]:
    base_url = (os.getenv("OLLAMA_BASE_URL") or OLLAMA_BASE_URL or "http://localhost:11434").rstrip("/")
    result: Dict[str, Any] = {
        "running": False,
        "version": None,
        "models": [],
        "has_text_model": False,
        "has_vision_model": False,
        "error": None,
    }

    text_model = os.getenv("LOCAL_TEXT_MODEL", LOCAL_TEXT_MODEL)
    vision_model = os.getenv("LOCAL_VISION_MODEL", LOCAL_VISION_MODEL)

    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            ver_resp = await client.get(f"{base_url}/api/version")
            if ver_resp.status_code == 200:
                result["running"] = True
                result["version"] = ver_resp.json().get("version")

                # Query installed models
                tags_resp = await client.get(f"{base_url}/api/tags")
                if tags_resp.status_code == 200:
                    models_data = tags_resp.json().get("models", [])
                    model_names = [m.get("name") or m.get("model") for m in models_data]
                    result["models"] = model_names

                    # Check for text and vision models
                    result["has_text_model"] = any(
                        text_model in name for name in model_names
                    )
                    result["has_vision_model"] = any(
                        vision_model in name for name in model_names
                    )
    except httpx.ConnectError:
        result["error"] = f"Cannot connect to Ollama at {base_url}. Service is not running."
    except Exception as exc:
        result["error"] = str(exc)

    return result

