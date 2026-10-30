import os
import re
import shutil
from pathlib import Path
from typing import Tuple, Literal

from app.core.config import PROJECTS_DIR


def sanitize_filename(filename: str) -> str:
    """
    Sanitize incoming filename to prevent directory traversal (.. or root paths)
    and unsafe characters.
    """
    # Extract only the base name (strip any incoming directory components)
    clean_name = os.path.basename(filename)
    # Remove null bytes and path separators
    clean_name = clean_name.replace("\x00", "").replace("/", "").replace("\\", "")
    # Remove leading dots to prevent hidden files or traversal tricks
    clean_name = clean_name.lstrip(".")
    # Replace any potentially problematic characters with underscores, keeping alphanumeric, dots, underscores, dashes
    clean_name = re.sub(r'[^a-zA-Z0-9._-]', '_', clean_name)
    if not clean_name:
        clean_name = "unnamed_file"
    return clean_name


def get_project_dir(project_id: str) -> Path:
    """
    Get the sandboxed project directory and ensure no path traversal outside PROJECTS_DIR.
    """
    sanitized_id = sanitize_filename(project_id)
    target = (PROJECTS_DIR / sanitized_id).resolve()
    if not str(target).startswith(str(PROJECTS_DIR)):
        raise ValueError("Invalid project ID: directory traversal detected")
    return target


def ensure_project_storage(project_id: str) -> Tuple[Path, Path]:
    """
    Create sandboxed project directories:
      - uploads/ (for user-uploaded notes, PDFs, images, data)
      - output/ (for compiled reports and research papers)
    Returns: (uploads_dir, output_dir)
    """
    project_dir = get_project_dir(project_id)
    uploads_dir = (project_dir / "uploads").resolve()
    output_dir = (project_dir / "output").resolve()

    uploads_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    return uploads_dir, output_dir


def delete_project_storage(project_id: str) -> None:
    """
    Safely delete the entire project directory tree from disk, handling
    read-only files and permission blocks on Windows.
    """
    import stat

    project_dir = get_project_dir(project_id)
    if project_dir.exists() and project_dir.is_dir():
        def _remove_readonly(func, path, excinfo):
            try:
                os.chmod(path, stat.S_IWRITE)
                func(path)
            except Exception:
                pass

        try:
            shutil.rmtree(project_dir, onerror=_remove_readonly)
        except Exception:
            shutil.rmtree(project_dir, ignore_errors=True)


def safe_resolve_path(base_dir: Path, filename: str) -> Path:
    """
    Resolves filename under base_dir ensuring it does not escape base_dir.
    """
    clean_name = sanitize_filename(filename)
    resolved = (base_dir / clean_name).resolve()
    if not str(resolved).startswith(str(base_dir.resolve())):
        raise ValueError("Directory traversal attempt detected in filename")
    return resolved


def format_file_size(size_bytes: int) -> str:
    """
    Returns a human-readable file size string (e.g., '540 B', '48 KB', '1.2 MB', '2.5 GB').
    """
    if size_bytes < 1024:
        return f"{size_bytes} B"
    kb = size_bytes / 1024.0
    if kb < 1024:
        return f"{kb:.0f} KB" if kb >= 10 else f"{kb:.1f} KB"
    mb = kb / 1024.0
    if mb < 1024:
        return f"{mb:.1f} MB"
    gb = mb / 1024.0
    return f"{gb:.2f} GB"


def detect_file_type(filename: str) -> Literal['pdf', 'docx', 'image', 'note']:
    """
    Categorizes the file into 'pdf' | 'docx' | 'image' | 'note'
    based on extension.
    """
    ext = filename.split(".")[-1].lower() if "." in filename else ""
    if ext == "pdf":
        return "pdf"
    if ext in ("docx", "doc"):
        return "docx"
    if ext in ("png", "jpg", "jpeg", "gif", "svg", "webp", "bmp"):
        return "image"
    # Notes, markdown, text, code, datasets
    return "note"
