from pathlib import Path
import os
import sys
from typing import Union
from dotenv import load_dotenv

# Backend root: .../idearegen/backend (or _MEIPASS when frozen via PyInstaller)
BACKEND_DIR = Path(__file__).resolve().parent.parent.parent


def _resolve_persistent_root() -> Path:
    """Returns the persistent OS user data directory for frozen standalone builds."""
    override = os.getenv("IDEAREGEN_HOME", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        return (base / "IdeaReGen").resolve()
    if sys.platform == "darwin":
        return (Path.home() / "Library" / "Application Support" / "IdeaReGen").resolve()
    base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    return (base / "idearegen").resolve()


IS_FROZEN = getattr(sys, "frozen", False)
_HAS_HOME_OVERRIDE = bool(os.getenv("IDEAREGEN_HOME", "").strip())

if IS_FROZEN or _HAS_HOME_OVERRIDE:
    APP_DATA_DIR = _resolve_persistent_root()
    APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
    # Load user-configured .env from persistent OS directory first (never baked into binary)
    for _env_candidate in (
        APP_DATA_DIR / ".env",
        Path(sys.executable).resolve().parent / ".env",
        BACKEND_DIR / ".env",
    ):
        if _env_candidate.is_file():
            load_dotenv(_env_candidate)
            break
    WORKSPACE_ROOT = (APP_DATA_DIR / "workspace").resolve()
    DATA_DIR = (APP_DATA_DIR / "data").resolve()
    CHROMA_DIR = (APP_DATA_DIR / "chroma_db").resolve()
else:
    APP_DATA_DIR = BACKEND_DIR
    # Load local environment variables from backend/.env if present
    load_dotenv(BACKEND_DIR / ".env")
    WORKSPACE_ROOT = (BACKEND_DIR.parent / "workspace").resolve()
    DATA_DIR = (BACKEND_DIR / "data").resolve()
    CHROMA_DIR = (BACKEND_DIR / "chroma_db").resolve()

# Apply system-wide warning filters, HuggingFace config, and async patches
import app.core.warnings_filter  # noqa: F401

# Workspace projects root: ensures all file writes are strictly contained under this directory
PROJECTS_DIR = (WORKSPACE_ROOT / "projects").resolve()

# Database file location
DB_PATH = (DATA_DIR / "workbench.db").resolve()
DATABASE_URL = f"sqlite+aiosqlite:///{DB_PATH}"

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
