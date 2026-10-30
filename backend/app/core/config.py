from pathlib import Path
import os
from typing import Union
from dotenv import load_dotenv

# Backend root: .../idearegen/backend
BACKEND_DIR = Path(__file__).resolve().parent.parent.parent

# Load local environment variables from backend/.env if present
load_dotenv(BACKEND_DIR / ".env")

# Apply system-wide warning filters, HuggingFace config, and async patches
import app.core.warnings_filter  # noqa: F401

# Workspace projects root: .../idearegen/workspace/projects
# Ensures all file writes are strictly contained under this directory
WORKSPACE_ROOT = (BACKEND_DIR.parent / "workspace").resolve()
PROJECTS_DIR = (WORKSPACE_ROOT / "projects").resolve()

# Database file location
DATA_DIR = (BACKEND_DIR / "data").resolve()
DB_PATH = (DATA_DIR / "workbench.db").resolve()
DATABASE_URL = f"sqlite+aiosqlite:///{DB_PATH}"

# ChromaDB vector store location
CHROMA_DIR = (BACKEND_DIR / "chroma_db").resolve()

# Vision & Multimodal Model Configurations
LLM_BACKEND = os.getenv("LLM_BACKEND", "cloud").strip().lower()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_VISION_MODEL = os.getenv("GEMINI_VISION_MODEL", "gemini-3.8-flash")
GEMINI_CHAT_MODEL = os.getenv("GEMINI_CHAT_MODEL", "gemini-3.8-flash")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
OLLAMA_VISION_MODEL = os.getenv("OLLAMA_VISION_MODEL", "moondream")
LOCAL_TEXT_MODEL = os.getenv("LOCAL_TEXT_MODEL", os.getenv("OLLAMA_CHAT_MODEL", "qwen2.5:3b"))
LOCAL_VISION_MODEL = os.getenv("LOCAL_VISION_MODEL", OLLAMA_VISION_MODEL)
OLLAMA_NUM_CTX = int(os.getenv("OLLAMA_NUM_CTX", "2048"))
OLLAMA_NUM_THREAD = int(os.getenv("OLLAMA_NUM_THREAD", "4"))
_raw_keep_alive = os.getenv("OLLAMA_KEEP_ALIVE", "60s").strip()
try:
    OLLAMA_KEEP_ALIVE: Union[str, int] = int(_raw_keep_alive)
except ValueError:
    OLLAMA_KEEP_ALIVE: Union[str, int] = _raw_keep_alive
VISION_TIMEOUT_SECONDS = float(os.getenv("VISION_TIMEOUT_SECONDS", "75.0"))

# Academic & Literature Search Configurations
SEMANTIC_SCHOLAR_API_KEY = os.getenv("SEMANTIC_SCHOLAR_API_KEY", "")
if SEMANTIC_SCHOLAR_API_KEY.startswith("your_") or "placeholder" in SEMANTIC_SCHOLAR_API_KEY:
    SEMANTIC_SCHOLAR_API_KEY = ""

# Ensure top-level directories exist
DATA_DIR.mkdir(parents=True, exist_ok=True)
PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
CHROMA_DIR.mkdir(parents=True, exist_ok=True)
