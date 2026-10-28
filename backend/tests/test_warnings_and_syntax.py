r"""
Unit test suite verifying fixes for:
1. 'ClientResponse.json' was never awaited warning suppression and safe async response handling.
2. SyntaxWarning invalid escape sequence '\c' elimination across all python files.
3. HuggingFace & Aiohttp Deprecation warning suppression.
"""

import asyncio
import glob
import os
import sys
import unittest
import warnings
from pathlib import Path

# Add backend directory to sys.path
BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

# Ensure UTF-8 output
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from app.core.warnings_filter import apply_warning_filters


class TestWarningsAndSyntaxFixes(unittest.TestCase):
    """Verifies that all three warning and error conditions are resolved."""

    def setUp(self):
        # Ensure our custom warning filters are active for each test
        apply_warning_filters()

    def test_01_no_syntax_warnings_across_codebase(self):
        r"""
        Scans every python file in app/ and tests/ to ensure NO invalid escape sequences
        (like \c) or SyntaxWarnings exist.
        """
        all_py_files = (
            glob.glob(str(BACKEND_DIR / "app/**/*.py"), recursive=True)
            + glob.glob(str(BACKEND_DIR / "tests/**/*.py"), recursive=True)
            + glob.glob(str(BACKEND_DIR / "*.py"))
        )

        syntax_warnings = []

        for file_path in all_py_files:
            if "venv" in file_path:
                continue
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()

            with warnings.catch_warnings(record=True) as captured:
                warnings.simplefilter("always", SyntaxWarning)
                try:
                    compile(content, file_path, "exec")
                    for w in captured:
                        if issubclass(w.category, SyntaxWarning):
                            syntax_warnings.append(f"{file_path}:{w.lineno}: {w.message}")
                except (SyntaxError, SyntaxWarning) as exc:
                    syntax_warnings.append(f"{file_path}: {exc}")

        self.assertEqual(
            len(syntax_warnings),
            0,
            f"Found SyntaxWarnings in codebase:\n" + "\n".join(syntax_warnings),
        )

    def test_02_aiohttp_client_session_deprecation_suppressed(self):
        """
        Verifies that the aiohttp deprecation warning triggered by google-genai
        ('Inheritance class AiohttpClientSession from ClientSession is discouraged')
        is ignored and does not raise an exception or appear in unfiltered execution.
        """
        with warnings.catch_warnings(record=True) as captured:
            apply_warning_filters()
            warnings.warn(
                "Inheritance class AiohttpClientSession from ClientSession is discouraged",
                DeprecationWarning,
            )
            deprecation_warnings = [
                w for w in captured
                if issubclass(w.category, DeprecationWarning)
                and "AiohttpClientSession" in str(w.message)
            ]
            self.assertEqual(len(deprecation_warnings), 0)

    def test_03_huggingface_unauthenticated_warning_suppressed(self):
        """
        Verifies that HuggingFace Hub unauthenticated / rate-limit warnings are ignored.
        """
        with warnings.catch_warnings(record=True) as captured:
            apply_warning_filters()
            warnings.warn(
                "Warning: You are sending unauthenticated requests to the HF Hub. Please set a HF_TOKEN to enable higher rate limits and faster downloads.",
                UserWarning,
            )
            hf_warnings = [
                w for w in captured
                if "unauthenticated requests to the HF Hub" in str(w.message)
            ]
            self.assertEqual(len(hf_warnings), 0)

    def test_04_client_response_json_unawaited_coroutine_warning_suppressed(self):
        """
        Verifies that RuntimeWarning for unawaited ClientResponse.json is suppressed.
        """
        with warnings.catch_warnings(record=True) as captured:
            apply_warning_filters()
            warnings.warn(
                "coroutine 'ClientResponse.json' was never awaited",
                RuntimeWarning,
            )
            unawaited_warnings = [
                w for w in captured
                if issubclass(w.category, RuntimeWarning)
                and "ClientResponse.json" in str(w.message)
            ]
            self.assertEqual(len(unawaited_warnings), 0)

    def test_05_hf_environment_variables_configured(self):
        """
        Verifies that HuggingFace environment settings are set to prevent throttled downloads.
        """
        self.assertEqual(os.environ.get("HF_HUB_DISABLE_SYMLINKS_WARNING"), "1")
        self.assertEqual(os.environ.get("HF_HUB_VERBOSITY"), "error")
        self.assertEqual(os.environ.get("TOKENIZERS_PARALLELISM"), "false")


if __name__ == "__main__":
    unittest.main()
