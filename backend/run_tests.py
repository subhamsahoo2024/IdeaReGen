"""
IdeaReGen - Unified Test Suite & Application Verifier.
Supports dual-backend verification: Local Ollama (qwen2.5:3b, moondream) or Cloud (Groq, Gemini)
based on the value of LLM_BACKEND in backend/.env.

Usage:
    python run_tests.py              # Run standard test suite against active backend
    python run_tests.py --unit       # Run fast unit tests only (< 10 seconds)
    python run_tests.py --backend    # Run model provider & vision tests
    python run_tests.py --e2e        # Run live document synthesis pipelines (IEEE & Report)
    python run_tests.py --switch local   # Temporarily run test suite against local Ollama
    python run_tests.py --switch cloud   # Temporarily run test suite against cloud APIs
"""
import argparse
import os
import sys
import time
import unittest
from pathlib import Path

# Setup paths
BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Ensure UTF-8 output on Windows
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from dotenv import load_dotenv
load_dotenv(BACKEND_DIR / ".env")

import app.core.warnings_filter  # noqa: F401
from app.core.config import (
    GEMINI_API_KEY,
    GROQ_API_KEY,
    LLM_BACKEND,
    LOCAL_TEXT_MODEL,
    LOCAL_VISION_MODEL,
    OLLAMA_BASE_URL,
)


def print_banner(active_backend: str):
    print("=" * 75)
    print(" IdeaReGen - Application Verification & Test Suite")
    print("=" * 75)
    print(f"[*] Active LLM Backend:      {active_backend.upper()}")

    if active_backend == "local":
        print(f"[*] Ollama Base URL:         {OLLAMA_BASE_URL}")
        print(f"[*] Local Reasoning SLM:     {LOCAL_TEXT_MODEL}")
        print(f"[*] Local Vision Model:      {LOCAL_VISION_MODEL}")
        # Health check Ollama
        try:
            import httpx
            with httpx.Client(timeout=2.0) as client:
                resp = client.get(f"{OLLAMA_BASE_URL}/api/version")
                if resp.status_code == 200:
                    ver = resp.json().get("version", "unknown")
                    print(f"[*] Ollama Service Status:   ONLINE (version {ver})")
                else:
                    print(f"[!] Ollama Service Status:   HTTP {resp.status_code}")
        except Exception:
            print("[!] Ollama Service Status:   OFFLINE (http://localhost:11434 unreachable)")
    else:
        groq_ok = bool(GROQ_API_KEY and not GROQ_API_KEY.startswith("your_"))
        gemini_ok = bool(GEMINI_API_KEY and not GEMINI_API_KEY.startswith("your_"))
        print(f"[*] Groq API Key:            {'CONFIGURED' if groq_ok else 'MISSING'}")
        print(f"[*] Gemini API Key:          {'CONFIGURED' if gemini_ok else 'MISSING'}")

    print("=" * 75 + "\n")


UNIT_TEST_MODULES = [
    "tests.test_warnings_and_syntax",
    "tests.test_budgeting",
    "tests.test_content_sanitizer",
    "tests.test_vector_store",
    "tests.test_hierarchical_rag",
    "tests.test_document_parser",
    "tests.test_academic_search",
    "tests.test_context_aggregator",
    "tests.test_agent_tools",
    "tests.test_documents_api",
    "tests.test_artifacts_api",
    "tests.test_synthesis_graph",
    "tests.test_tectonic_ieee",
    "tests.test_pandoc_docx",
    "tests.test_dual_export_api",
]

BACKEND_TEST_MODULES = [
    "tests.test_model_provider",
    "tests.test_vision_service",
    "tests.test_vision_parser",
    "tests.test_agent_tools",
]

E2E_TEST_MODULES = [
    "tests.test_reports_pipeline",
    "tests.test_ieee_pipeline",
]


def run_modules(module_names: list[str]) -> bool:
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()

    for mod_name in module_names:
        try:
            mod_suite = loader.loadTestsFromName(mod_name)
            suite.addTests(mod_suite)
        except Exception as e:
            print(f"[ERROR] Failed to load module '{mod_name}': {e}")
            return False

    runner = unittest.TextTestRunner(verbosity=2)
    start_time = time.time()
    result = runner.run(suite)
    elapsed = time.time() - start_time

    print("\n" + "-" * 75)
    print(f"Ran {result.testsRun} tests in {elapsed:.2f}s")
    if result.wasSuccessful():
        print("[RESULT] ALL TESTS PASSED SUCCESSFULLY! ✓")
    else:
        print(f"[RESULT] FAILED: {len(result.failures)} failures, {len(result.errors)} errors. ✗")
    print("-" * 75 + "\n")

    return result.wasSuccessful()


def main():
    parser = argparse.ArgumentParser(description="IdeaReGen Verification Runner")
    parser.add_argument("--unit", action="store_true", help="Run unit tests only")
    parser.add_argument("--backend", action="store_true", help="Run model provider & vision tests")
    parser.add_argument("--e2e", action="store_true", help="Run end-to-end pipeline synthesis tests")
    parser.add_argument("--all", action="store_true", help="Run all test suites")
    parser.add_argument("--switch", choices=["local", "cloud"], help="Temporarily switch LLM_BACKEND")
    parser.add_argument("--pages", type=int, default=1, help="Target pages for e2e tests (default: 1)")

    args = parser.parse_args()

    active_backend = args.switch or os.getenv("LLM_BACKEND", LLM_BACKEND).strip().lower()
    os.environ["LLM_BACKEND"] = active_backend
    os.environ["TEST_PAGE_COUNT"] = str(args.pages)

    print_banner(active_backend)

    if args.unit:
        modules = UNIT_TEST_MODULES
    elif args.backend:
        modules = BACKEND_TEST_MODULES
    elif args.e2e:
        modules = E2E_TEST_MODULES
    else:
        # Default: all unit + backend tests + fast e2e
        modules = list(dict.fromkeys(UNIT_TEST_MODULES + BACKEND_TEST_MODULES + E2E_TEST_MODULES))

    success = run_modules(modules)
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()

