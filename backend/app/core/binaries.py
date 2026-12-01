"""
Binary discovery and resolution for external compilation engines:
- Tectonic (LaTeX -> PDF)
- Pandoc (Markdown / LaTeX -> DOCX / PDF)
"""

import logging
import os
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


def _frozen_search_dirs() -> List[Path]:
    """Returns executable and PyInstaller bundle directories when running frozen."""
    dirs: List[Path] = []
    if getattr(sys, "frozen", False):
        dirs.append(Path(sys.executable).resolve().parent)
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            dirs.append(Path(meipass))
    return dirs


def get_tectonic_path() -> Optional[Path]:
    """
    Locates the tectonic executable in:
    1. System PATH
    2. Frozen PyInstaller / sidecar directories
    3. Virtual environment Scripts directory (e.g. backend/venv/Scripts/tectonic.exe)
    4. backend/bin/tectonic.exe
    5. ~/.cargo/bin/tectonic.exe
    """
    # 1. System PATH
    found = shutil.which("tectonic")
    if found:
        return Path(found)

    # 2. Frozen / sidecar / virtual environment Scripts / bin directory
    venv_dir = Path(sys.prefix)
    candidates: List[Path] = []
    for base in _frozen_search_dirs():
        candidates.extend([base / "tectonic.exe", base / "tectonic"])
    candidates.extend([
        venv_dir / "Scripts" / "tectonic.exe",
        venv_dir / "bin" / "tectonic",
        venv_dir.parent / "bin" / "tectonic.exe",
        venv_dir.parent / "bin" / "tectonic",
        Path.home() / ".cargo" / "bin" / "tectonic.exe",
        Path.home() / ".cargo" / "bin" / "tectonic",
    ])

    for cand in candidates:
        if cand.exists() and cand.is_file():
            return cand

    return None


def get_pandoc_path() -> Optional[Path]:
    """
    Locates the pandoc executable in:
    1. pypandoc's auto-detected path
    2. System PATH
    3. Virtual environment or AppData directories
    """
    # 1. Try pypandoc
    try:
        import pypandoc
        p_path = pypandoc.get_pandoc_path()
        if p_path and Path(p_path).exists():
            return Path(p_path)
    except Exception:
        pass

    # 2. System PATH
    found = shutil.which("pandoc")
    if found:
        return Path(found)

    # 3. Common user directory candidates
    app_data = os.environ.get("LOCALAPPDATA")
    candidates = []
    if app_data:
        candidates.append(Path(app_data) / "Pandoc" / "pandoc.exe")

    venv_dir = Path(sys.prefix)
    for base in _frozen_search_dirs():
        candidates.extend([base / "pandoc.exe", base / "pandoc"])
    candidates.extend([
        venv_dir / "Scripts" / "pandoc.exe",
        venv_dir / "bin" / "pandoc",
        Path.home() / "AppData" / "Local" / "Pandoc" / "pandoc.exe",
    ])

    for cand in candidates:
        if cand.exists() and cand.is_file():
            return cand

    return None


def get_compiler_diagnostics() -> Dict[str, Any]:
    """Returns diagnostics of available document compilers."""
    tec = get_tectonic_path()
    pan = get_pandoc_path()
    return {
        "tectonic_available": tec is not None,
        "tectonic_path": str(tec) if tec else None,
        "pandoc_available": pan is not None,
        "pandoc_path": str(pan) if pan else None,
    }

