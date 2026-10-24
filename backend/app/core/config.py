from pathlib import Path
import os

# Backend root: .../agentic-workbench/backend
BACKEND_DIR = Path(__file__).resolve().parent.parent.parent

# Workspace projects root: .../agentic-workbench/workspace/projects
# Ensures all file writes are strictly contained under this directory
WORKSPACE_ROOT = (BACKEND_DIR.parent / "workspace").resolve()
PROJECTS_DIR = (WORKSPACE_ROOT / "projects").resolve()

# Database file location
DATA_DIR = (BACKEND_DIR / "data").resolve()
DATABASE_URL = f"sqlite+aiosqlite:///{DATA_DIR / 'workbench.db'}"

# Ensure top-level directories exist
DATA_DIR.mkdir(parents=True, exist_ok=True)
PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
