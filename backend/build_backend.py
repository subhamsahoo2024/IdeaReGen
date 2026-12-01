"""
PyInstaller build script to bundle IdeaReGen FastAPI Backend into a native Tauri Sidecar.

Usage:
    python build_backend.py [--onedir | --onefile]

Output:
    ../src-tauri/binaries/backend-sidecar-x86_64-pc-windows-msvc.exe (or platform triple)
"""
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path


def get_target_triple() -> str:
    """Detects host Rust target triple or computes standard target."""
    try:
        res = subprocess.run(
            ["rustc", "-vV"],
            capture_output=True,
            text=True,
            check=True,
        )
        for line in res.stdout.splitlines():
            if line.startswith("host:"):
                return line.split(":", 1)[1].strip()
    except Exception:
        pass

    # Fallback heuristic
    system = platform.system().lower()
    machine = platform.machine().lower()
    if system == "windows":
        arch = "x86_64" if machine in ("amd64", "x86_64") else machine
        return f"{arch}-pc-windows-msvc"
    elif system == "darwin":
        arch = "aarch64" if machine in ("arm64", "aarch64") else "x86_64"
        return f"{arch}-apple-darwin"
    else:
        arch = "x86_64" if machine in ("amd64", "x86_64") else machine
        return f"{arch}-unknown-linux-gnu"


def collect_package_data(package_name: str) -> list[str]:
    """Collects data directories for packages like chromadb or tiktoken."""
    args = []
    try:
        import importlib
        mod = importlib.import_module(package_name)
        if hasattr(mod, "__file__") and mod.__file__:
            pkg_dir = os.path.dirname(mod.__file__)
            sep = ";" if os.name == "nt" else ":"
            args.extend(["--add-data", f"{pkg_dir}{sep}{package_name}"])
    except Exception as e:
        print(f"[build_backend] Notice: Could not auto-collect data for '{package_name}': {e}")
    return args


def build():
    backend_dir = Path(__file__).resolve().parent
    entrypoint = backend_dir / "server_entry.py"
    tauri_bin_dir = (backend_dir.parent / "src-tauri" / "binaries").resolve()
    tauri_bin_dir.mkdir(parents=True, exist_ok=True)

    triple = get_target_triple()
    exe_suffix = ".exe" if os.name == "nt" else ""
    target_binary_name = f"backend-sidecar-{triple}{exe_suffix}"
    output_exe_path = tauri_bin_dir / target_binary_name

    print("=" * 70)
    print(" IdeaReGen FastAPI Backend Sidecar Packager")
    print("=" * 70)
    print(f"Backend Directory: {backend_dir}")
    print(f"Entrypoint:        {entrypoint}")
    print(f"Target Triple:     {triple}")
    print(f"Target Binary:     {output_exe_path}")
    print("=" * 70)

    # Check for pyinstaller
    try:
        import PyInstaller
    except ImportError:
        print("[ERROR] PyInstaller is not installed in the current environment.")
        print("Please run: pip install pyinstaller")
        sys.exit(1)

    import PyInstaller.__main__

    # Hidden imports required by FastAPI, Uvicorn, SQLAlchemy, ChromaDB, etc.
    hidden_imports = [
        "uvicorn",
        "uvicorn.logging",
        "uvicorn.loops",
        "uvicorn.loops.auto",
        "uvicorn.protocols",
        "uvicorn.protocols.http",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.http.h11_impl",
        "uvicorn.protocols.websockets",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan",
        "uvicorn.lifespan.on",
        "uvicorn.lifespan.off",
        "aiosqlite",
        "sqlite3",
        "sqlalchemy.dialects.sqlite",
        "sqlalchemy.dialects.sqlite.aiosqlite",
        "chromadb",
        "chromadb.telemetry.product.posthog",
        "chromadb.api.segment",
        "chromadb.db.impl.sqlite",
        "chromadb.segment.impl.vector.local_hnsw",
        "sentence_transformers",
        "tiktoken",
        "tiktoken_ext",
        "tiktoken_ext.openai_public",
        "langchain_ollama",
        "ollama",
        "docx",
        "docx.oxml",
        "docx.oxml.ns",
        "httpx",
        "fastapi",
        "pydantic",
        "dotenv",
    ]

    dist_dir = backend_dir / "dist"
    work_dir = backend_dir / "build"

    cmd_args = [
        str(entrypoint),
        "--name", f"backend-sidecar-{triple}",
        "--onefile",
        "--clean",
        "--noconfirm",
        f"--distpath={dist_dir}",
        f"--workpath={work_dir}",
        f"--specpath={backend_dir}",
    ]

    for hi in hidden_imports:
        cmd_args.extend(["--hidden-import", hi])

    # Collect data files for critical runtime dependencies
    for pkg in ["chromadb", "tiktoken_ext", "langchain_ollama"]:
        cmd_args.extend(collect_package_data(pkg))

    # Add template folders (do NOT bake .env secrets into the standalone binary;
    # frozen builds read .env at runtime from the persistent OS user config directory)
    sep = ";" if os.name == "nt" else ":"

    templates_dir = backend_dir / "app" / "export" / "templates"
    if templates_dir.exists():
        cmd_args.extend(["--add-data", f"{templates_dir}{sep}app/export/templates"])

    # Bundle tectonic CLI if present in the active Python environment for out-of-the-box PDF export
    tectonic_bin = Path(sys.prefix) / ("Scripts" if os.name == "nt" else "bin") / f"tectonic{exe_suffix}"
    if tectonic_bin.is_file():
        cmd_args.extend(["--add-binary", f"{tectonic_bin}{sep}."])

    print("\nRunning PyInstaller with arguments:")
    print(" ".join(cmd_args[:10]) + " ...")
    
    PyInstaller.__main__.run(cmd_args)

    # Copy output to src-tauri/binaries/
    generated_exe = dist_dir / target_binary_name
    if generated_exe.exists():
        shutil.copy2(generated_exe, output_exe_path)
        print(f"\n[SUCCESS] Sidecar successfully created at:\n  {output_exe_path}")
    else:
        print(f"\n[WARNING] Expected binary '{generated_exe}' was not found in dist. Check PyInstaller output.")


if __name__ == "__main__":
    build()

