from pathlib import Path
import os
from dotenv import load_dotenv

# Backend root: .../agentic-workbench/backend
BACKEND_DIR = Path(__file__).resolve().parent.parent.parent

# Load local environment variables from backend/.env if present
load_dotenv(BACKEND_DIR / ".env")

# Apply system-wide warning filters, HuggingFace config, and async patches
import app.core.warnings_filter  # noqa: F401

# Workspace projects root: .../agentic-workbench/workspace/projects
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
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_VISION_MODEL = os.getenv("GEMINI_VISION_MODEL", "gemini-3.8-flash")
GEMINI_CHAT_MODEL = os.getenv("GEMINI_CHAT_MODEL", "gemini-3.8-flash")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_VISION_MODEL = os.getenv("OLLAMA_VISION_MODEL", "moondream2")

# Academic & Literature Search Configurations
SEMANTIC_SCHOLAR_API_KEY = os.getenv("SEMANTIC_SCHOLAR_API_KEY", "")
if SEMANTIC_SCHOLAR_API_KEY.startswith("your_") or "placeholder" in SEMANTIC_SCHOLAR_API_KEY:
    SEMANTIC_SCHOLAR_API_KEY = ""

# Ensure top-level directories exist
DATA_DIR.mkdir(parents=True, exist_ok=True)
PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
CHROMA_DIR.mkdir(parents=True, exist_ok=True)
