"""
Multimodal Vision Parser Service for IdeaReGen - Ideate, Research, Generate.

Analyzes technical drawings, architecture diagrams, and concept sketches using
Google Gemini API (gemini-3.8-flash) with local Ollama
(Moondream2) fallback abstraction. Formats rich semantic summaries and chunks
for SQLite caching and ChromaDB vector search.
"""

import base64
import json
import logging
import os
import re
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

import requests
from PIL import Image

try:
    from google import genai
    from google.genai import types
    GENAI_AVAILABLE = True
except ImportError:
    GENAI_AVAILABLE = False

from app.core.config import (
    GEMINI_API_KEY,
    GEMINI_VISION_MODEL,
    LLM_BACKEND,
    OLLAMA_BASE_URL,
    OLLAMA_VISION_MODEL,
)

logger = logging.getLogger(__name__)

SUPPORTED_IMAGE_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".bmp",
    ".gif",
    ".tiff",
}

STRUCTURED_VISION_PROMPT = """Analyze this project image (architecture diagram, flowchart, schematic, or concept sketch). 
Provide a detailed technical breakdown with:
1. Diagram Type (e.g., Block Architecture, Data Flow, Sequence, UI Mockup, Handwritten Notes).
2. Core Components & Entities identified.
3. Direction of Data Flow and Relationships between components.
4. Underlying Methodology or System Workflow represented.
5. Summary description (2-3 paragraphs) capturing all technical details so someone who cannot see the image understands the entire architecture.

You must respond in valid JSON format conforming to this exact schema:
{
  "diagram_type": "<e.g., Architecture Diagram, Flowchart, Sequence Diagram>",
  "key_entities": ["<Entity/Module 1>", "<Entity/Module 2>", ...],
  "data_flow_and_relationships": "<Detailed description of communication flows, arrows, and interface protocols>",
  "methodology_or_workflow": "<Underlying pipeline, execution sequence, or methodology>",
  "summary": "<2-3 comprehensive technical paragraphs describing the entire architecture so someone without visual access understands every detail>"
}
"""


class VisionServiceError(Exception):
    """Base exception for vision parsing failures."""
    pass


class VisionProviderError(VisionServiceError):
    """Raised when an external vision provider (Gemini or Ollama) fails."""
    pass


def get_image_mime_type(file_path: Union[str, Path]) -> str:
    """Returns the MIME type string for an image file."""
    ext = Path(file_path).suffix.lower()
    mapping = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".bmp": "image/bmp",
        ".gif": "image/gif",
        ".tiff": "image/tiff",
    }
    return mapping.get(ext, "image/jpeg")


def _clean_and_parse_json(raw_text: str) -> Dict[str, Any]:
    """
    Strips markdown code fences and parses JSON output from LLM responses.
    Recovers partial data if JSON is slightly malformed.
    """
    text = raw_text.strip()
    # Strip markdown fences
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
        text = text.strip()

    # Attempt direct json.loads
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Extract JSON object bounded by outermost { and }
    match = re.search(r"\{[\s\S]*\}", text)
    if match:
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            pass

    # Heuristic fallback if model failed to output strictly valid JSON
    logger.warning("Model output was not valid JSON; falling back to heuristic extraction.")
    return {
        "diagram_type": "Technical Diagram",
        "key_entities": [],
        "data_flow_and_relationships": "",
        "methodology_or_workflow": "",
        "summary": raw_text.strip(),
    }


def _generate_vision_chunks(
    diagram_type: str,
    key_entities: List[str],
    data_flow: str,
    methodology: str,
    summary: str,
) -> List[Dict[str, Any]]:
    """
    Generates 1-3 rich descriptive text blocks formatted for ChromaDB indexing.
    """
    chunks: List[Dict[str, Any]] = []

    # Chunk 1: Architecture Overview & Entities
    entities_str = "\n".join(f"- {e}" for e in key_entities) if key_entities else "- General architectural components"
    chunk_1_text = (
        f"Diagram Type: {diagram_type}\n\n"
        f"Core Components & Entities:\n{entities_str}\n\n"
        f"Architecture Summary:\n{summary}"
    ).strip()

    chunks.append({
        "text": chunk_1_text,
        "chunk_index": 0,
        "section": "components_overview",
        "source_type": "diagram_analysis",
        "metadata": {
            "diagram_type": str(diagram_type),
            "chunk_index": 0,
            "section": "components_overview",
            "source_type": "diagram_analysis",
        },
    })

    # Chunk 2: Data Flow & Underlying Methodology (if present)
    if data_flow or methodology:
        chunk_2_text = (
            f"System Interactions and Methodology for {diagram_type}:\n\n"
            f"Data Flow & Relationships:\n{data_flow or 'Not specified'}\n\n"
            f"Underlying Methodology & Execution Workflow:\n{methodology or 'Not specified'}"
        ).strip()

        chunks.append({
            "text": chunk_2_text,
            "chunk_index": 1,
            "section": "data_flow_methodology",
            "source_type": "diagram_analysis",
            "metadata": {
                "diagram_type": str(diagram_type),
                "chunk_index": 1,
                "section": "data_flow_methodology",
                "source_type": "diagram_analysis",
            },
        })

    # Chunk 3: Dedicated Comprehensive Architecture Specification
    if len(summary) > 300:
        chunk_3_text = f"Technical Specification ({diagram_type}):\n\n{summary}".strip()
        chunks.append({
            "text": chunk_3_text,
            "chunk_index": len(chunks),
            "section": "architecture_summary",
            "source_type": "diagram_analysis",
            "metadata": {
                "diagram_type": str(diagram_type),
                "chunk_index": len(chunks),
                "section": "architecture_summary",
                "source_type": "diagram_analysis",
            },
        })

    return chunks


class VisionProvider(ABC):
    """Abstract base class for vision inference providers."""

    @abstractmethod
    def analyze(self, image_path: Path, prompt: str) -> Dict[str, Any]:
        """Analyze image and return structured breakdown dictionary."""
        pass


class GeminiVisionProvider(VisionProvider):
    """Google Gemini API vision provider (gemini-1.5-flash / gemini-2.0-flash)."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model_name: Optional[str] = None,
    ):
        self.api_key = api_key or GEMINI_API_KEY or os.environ.get("GEMINI_API_KEY", "")
        self.model_name = model_name or GEMINI_VISION_MODEL or "gemini-3.8-flash"

    def analyze(self, image_path: Path, prompt: str) -> Dict[str, Any]:
        if not self.api_key:
            raise VisionProviderError("GEMINI_API_KEY is not set or empty.")

        # Attempt 1: google-genai official SDK
        if GENAI_AVAILABLE:
            try:
                client = genai.Client(api_key=self.api_key)
                pil_img = Image.open(image_path)
                logger.info(f"Analyzing diagram with Gemini ({self.model_name})...")

                response = client.models.generate_content(
                    model=self.model_name,
                    contents=[pil_img, prompt],
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=0.2,
                    ),
                )
                if response and response.text:
                    return _clean_and_parse_json(response.text)
            except Exception as sdk_exc:
                logger.warning(
                    f"Gemini SDK failed with {self.model_name}: {sdk_exc}. Attempting REST fallback..."
                )

        # Attempt 2: Direct REST API via requests
        return self._analyze_via_rest(image_path, prompt)

    def _analyze_via_rest(self, image_path: Path, prompt: str) -> Dict[str, Any]:
        """Fallback direct HTTP request to Google Gemini API."""
        mime_type = get_image_mime_type(image_path)
        with open(image_path, "rb") as f:
            encoded_image = base64.b64encode(f.read()).decode("utf-8")

        models_to_try = [self.model_name, "gemini-3.8-flash", "gemini-3.5-flash-lite"]
        last_error = None

        for model in models_to_try:
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
                f"?key={self.api_key}"
            )
            payload = {
                "contents": [
                    {
                        "parts": [
                            {"text": prompt},
                            {
                                "inline_data": {
                                    "mime_type": mime_type,
                                    "data": encoded_image,
                                }
                            },
                        ]
                    }
                ],
                "generationConfig": {
                    "response_mime_type": "application/json",
                    "temperature": 0.2,
                },
            }

            try:
                resp = requests.post(
                    url,
                    headers={"Content-Type": "application/json"},
                    json=payload,
                    timeout=60,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    candidates = data.get("candidates", [])
                    if candidates and "content" in candidates[0]:
                        parts = candidates[0]["content"].get("parts", [])
                        if parts and "text" in parts[0]:
                            return _clean_and_parse_json(parts[0]["text"])
                else:
                    last_error = f"HTTP {resp.status_code}: {resp.text}"
                    logger.warning(f"Gemini REST attempt for {model} returned: {last_error}")
            except Exception as exc:
                last_error = str(exc)
                logger.warning(f"Gemini REST request error for {model}: {exc}")

        raise VisionProviderError(f"Gemini API request failed across all models: {last_error}")


class OllamaVisionProvider(VisionProvider):
    """Local Ollama vision provider using Moondream2 (or other vision models)."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        model_name: Optional[str] = None,
    ):
        self.base_url = (base_url or OLLAMA_BASE_URL or "http://localhost:11434").rstrip("/")
        self.model_name = model_name or OLLAMA_VISION_MODEL or "moondream2"

    def analyze(self, image_path: Path, prompt: str) -> Dict[str, Any]:
        with open(image_path, "rb") as f:
            encoded_image = base64.b64encode(f.read()).decode("utf-8")

        url = f"{self.base_url}/api/generate"
        payload = {
            "model": self.model_name,
            "prompt": prompt,
            "images": [encoded_image],
            "stream": False,
            "format": "json",
        }

        logger.info(f"Analyzing diagram with local Ollama ({self.model_name}) at {self.base_url}...")
        try:
            resp = requests.post(url, json=payload, timeout=90)
            if resp.status_code == 200:
                result_json = resp.json()
                raw_response = result_json.get("response", "")
                return _clean_and_parse_json(raw_response)
            else:
                raise VisionProviderError(
                    f"Ollama returned HTTP {resp.status_code}: {resp.text}"
                )
        except requests.exceptions.ConnectionError as conn_err:
            raise VisionProviderError(
                f"Cannot connect to local Ollama at {self.base_url}. Ensure Ollama is running."
            ) from conn_err
        except Exception as exc:
            raise VisionProviderError(f"Ollama vision inference failed: {exc}") from exc


def analyze_project_diagram(
    image_path: Union[str, Path],
    context_hint: str = "",
    provider: Optional[VisionProvider] = None,
) -> Dict[str, Any]:
    """
    Analyzes technical drawings, architecture diagrams, and concept sketches.

    Prompt format:
      Acts as a Senior Academic Reviewer & Systems Architect providing diagram type,
      core components, data flow direction, underlying methodology, and summary.

    Output format:
      {
        "summary": str,         # Comprehensive technical description for SQLite & UI preview
        "diagram_type": str,    # e.g., "Architecture Diagram"
        "key_entities": list,   # list of extracted module/block names
        "chunks": list[dict]    # 1-3 rich descriptive text blocks formatted for ChromaDB indexing
      }

    Args:
        image_path: Path to the image file on disk.
        context_hint: Optional user notes or surrounding project context.
        provider: Optional explicit VisionProvider (e.g., for unit testing or custom routing).

    Returns:
        Structured dictionary meeting the above specification.
    """
    path = Path(image_path)
    if not path.is_file():
        raise FileNotFoundError(f"Image file not found: {image_path}")

    ext = path.suffix.lower()
    if ext not in SUPPORTED_IMAGE_EXTENSIONS:
        raise ValueError(
            f"Unsupported image format: '{ext}'. Supported: {', '.join(sorted(SUPPORTED_IMAGE_EXTENSIONS))}"
        )

    # Validate image can be opened with PIL
    try:
        with Image.open(path) as img:
            img.verify()
    except Exception as img_err:
        raise ValueError(f"Corrupted or invalid image file '{path.name}': {img_err}") from img_err

    # Construct prompt
    prompt = STRUCTURED_VISION_PROMPT
    if context_hint and context_hint.strip():
        prompt += f"\n\nSurrounding Project Context:\n{context_hint.strip()}"

    # Determine execution provider
    selected_provider = provider
    if selected_provider is None:
        backend_mode = (os.getenv("LLM_BACKEND") or LLM_BACKEND or "cloud").strip().lower()
        if backend_mode == "local":
            logger.info("LLM_BACKEND is 'local'; routing to local Ollama (Moondream).")
            selected_provider = OllamaVisionProvider()
        else:
            api_key = (os.getenv("GEMINI_API_KEY") or GEMINI_API_KEY or "").strip()
            if api_key and not api_key.startswith("your_"):
                selected_provider = GeminiVisionProvider(api_key=api_key)
            else:
                logger.info("GEMINI_API_KEY not found; routing to local Ollama (Moondream).")
                selected_provider = OllamaVisionProvider()

    # Execute vision inference with fallback
    parsed_result: Optional[Dict[str, Any]] = None
    last_error: Optional[Exception] = None

    try:
        parsed_result = selected_provider.analyze(path, prompt)
    except Exception as first_exc:
        last_error = first_exc
        logger.warning(f"Primary vision provider failed: {first_exc}")

        # If primary was Gemini and it failed, attempt Ollama fallback
        if isinstance(selected_provider, GeminiVisionProvider):
            logger.info("Attempting local Ollama fallback (Moondream2)...")
            try:
                ollama_fallback = OllamaVisionProvider()
                parsed_result = ollama_fallback.analyze(path, prompt)
            except Exception as ollama_exc:
                logger.warning(f"Local Ollama fallback also failed: {ollama_exc}")
                last_error = ollama_exc

    if parsed_result is None:
        raise VisionServiceError(
            f"Vision analysis unavailable: {last_error}. "
            "Please configure GEMINI_API_KEY in backend/.env or start local Ollama with your configured vision model."
        ) from last_error

    # Extract required fields with safe fallbacks
    diagram_type = str(parsed_result.get("diagram_type", "Technical Diagram")).strip()
    key_entities = parsed_result.get("key_entities", [])
    if not isinstance(key_entities, list):
        key_entities = [str(key_entities)] if key_entities else []

    data_flow = str(parsed_result.get("data_flow_and_relationships", "")).strip()
    methodology = str(parsed_result.get("methodology_or_workflow", "")).strip()
    summary = str(parsed_result.get("summary", "")).strip()

    if not summary:
        # Construct summary if missing
        summary = (
            f"This {diagram_type} illustrates a system comprising "
            f"{', '.join(str(e) for e in key_entities) if key_entities else 'multiple interconnected components'}. "
            f"{data_flow} {methodology}".strip()
        )

    # Generate 1-3 rich descriptive text blocks for ChromaDB indexing
    chunks = _generate_vision_chunks(
        diagram_type=diagram_type,
        key_entities=[str(e) for e in key_entities],
        data_flow=data_flow,
        methodology=methodology,
        summary=summary,
    )

    return {
        "summary": summary,
        "diagram_type": diagram_type,
        "key_entities": key_entities,
        "chunks": chunks,
    }
