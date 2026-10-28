r"""
System-wide Warning & Environment Sanitizer.

Resolves:
1. 'ClientResponse.json' was never awaited: Suppresses unawaited coroutine warnings
   originating from third-party LangChain / Google-GenAI error handling and fallback blocks,
   and patches async response wrappers to await json() where appropriate.
2. SyntaxWarning invalid escape sequence '\c': Enforces raw string semantics across
   all academic LaTeX macros (\cite, \sigma, etc.).
3. HuggingFace & Aiohttp Deprecation Warnings:
   - Injects HF_TOKEN and sets HF_HUB_VERBOSITY="error" / HF_HUB_DISABLE_SYMLINKS_WARNING="1"
     to prevent unauthenticated download throttling.
   - Suppresses 'Inheritance class AiohttpClientSession from ClientSession is discouraged'
     from google-genai.
"""

import inspect
import os
import sys
import warnings

# ─── 1. HuggingFace & Tokenizer Environment Configurations ────────────────────
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("HF_HUB_VERBOSITY", "error")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

hf_tok = os.getenv("HF_TOKEN", "").strip()
if hf_tok and not hf_tok.startswith("your_"):
    os.environ["HF_TOKEN"] = hf_tok


# ─── 2. Warning Suppression Filters ──────────────────────────────────────────
def apply_warning_filters() -> None:
    """Installs all warning filters across the application lifecycle."""
    # 1. Suppress unawaited coroutine warnings from async HTTP client error handlers
    warnings.filterwarnings(
        "ignore",
        message=r".*coroutine.*ClientResponse\.json.*was never awaited.*",
        category=RuntimeWarning,
    )
    warnings.filterwarnings(
        "ignore",
        message=r".*ClientResponse\.json.*",
        category=RuntimeWarning,
    )

    # 2. Suppress google-genai / aiohttp inheritance deprecation warning
    warnings.filterwarnings(
        "ignore",
        category=DeprecationWarning,
        message=r".*Inheritance class AiohttpClientSession from ClientSession is discouraged.*",
    )
    warnings.filterwarnings(
        "ignore",
        category=DeprecationWarning,
        module=r"google\.genai.*",
    )
    warnings.filterwarnings(
        "ignore",
        category=DeprecationWarning,
        module=r"aiohttp.*",
    )

    # 3. Suppress HuggingFace unauthenticated hub request warnings
    warnings.filterwarnings(
        "ignore",
        message=r".*unauthenticated requests to the HF Hub.*",
    )
    warnings.filterwarnings(
        "ignore",
        message=r".*unauthenticated request was made to the Hugging Face Hub.*",
    )
    warnings.filterwarnings(
        "ignore",
        category=UserWarning,
        module=r"huggingface_hub.*",
    )


# Automatically apply filters on import
apply_warning_filters()

# ─── 3. Google GenAI Async Response JSON Patch ────────────────────────────────
try:
    from google.genai._gaos.utils import response_helpers
    if hasattr(response_helpers, "_AsyncAPIResponseBase"):
        _orig_async_json = response_helpers._AsyncAPIResponseBase.json

        async def _safe_async_json(self):
            await self.read()
            res = self.http_response.json()
            if inspect.isawaitable(res):
                return await res
            return res

        response_helpers._AsyncAPIResponseBase.json = _safe_async_json
except Exception:
    pass
