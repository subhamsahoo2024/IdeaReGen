"""
Standalone entrypoint for IdeaReGen FastAPI Backend packaged via PyInstaller.
Includes multiprocessing.freeze_support() for Windows sidecar execution.
"""
import multiprocessing
import os
import sys

# Ensure backend directory is in sys.path
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import app.core.warnings_filter  # noqa: F401
import uvicorn
from app.main import app

if __name__ == "__main__":
    # Required for frozen executables on Windows
    multiprocessing.freeze_support()

    host = os.getenv("BACKEND_HOST", "127.0.0.1")
    port = int(os.getenv("BACKEND_PORT", "8000"))

    # When packaged as a binary, reload must be False and pass app object directly
    uvicorn.run(app, host=host, port=port, reload=False, log_level="info")

