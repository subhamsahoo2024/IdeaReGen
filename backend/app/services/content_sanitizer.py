"""
Output Sanitization & Anti-Leakage Filter.

Post-processing filter that intercepts every LLM-generated chapter/section before
it is written to disk or compiled. Strips meta-prompts, markdown blockquotes,
leaked system tags, fixes corrupted LaTeX math, and cleans dangling citations.
"""

import re


def sanitize_academic_text(raw_text: str, is_abstract: bool = False) -> str:
    """
    Strips meta-prompts, markdown blockquotes, leaked system tags, and fixes broken math.
    """
    if not raw_text:
        return ""

    text = raw_text

    # 1. Remove leaked system prompt wrappers and blockquotes
    text = re.sub(r"^>.*$", "", text, flags=re.MULTILINE)
    text = re.sub(r"(?i)grounded system specifications:?.*", "", text)
    text = re.sub(r"(?i)harvested project specifications:?.*", "", text)
    text = re.sub(r"(?i)project context for .*:?.*", "", text)
    text = re.sub(r"(?i)research context for .*:?.*", "", text)
    text = re.sub(r"(?i)harvested research artifacts.*:?.*", "", text)
    text = re.sub(r"^--- HARVESTED [^\n]+ ---$", "", text, flags=re.MULTILINE)

    # 2. Fix unescaped LaTeX math environments and symbols
    text = text.replace("beginaligned", r"\begin{aligned}")
    text = text.replace("endaligned", r"\end{aligned}")
    text = text.replace(r"\begin {aligned}", r"\begin{aligned}")
    text = text.replace(r"\end {aligned}", r"\end{aligned}")
    text = text.replace("odot", r"\odot")
    text = text.replace("boldsymbol", r"\boldsymbol")
    text = text.replace(r"\Box", r"\in")  # Fix corrupted set-membership boxes
    text = text.replace(r"P_{\_}c", "P_c")
    text = text.replace("P_{\\_}c", "P_c")
    text = text.replace("P_{\\_}C", "P_c")
    text = text.replace(r"T_{\_}proc", r"T_{\text{proc}}")
    text = text.replace("T_{\\_}proc", r"T_{\text{proc}}")
    text = text.replace(r"T_{\_}exec", r"T_{\text{exec}}")
    text = text.replace(r"T_{\_}comm", r"T_{\text{comm}}")
    text = text.replace(r"T_{\_}sense", r"T_{\text{sense}}")
    text = text.replace(r"T_{\_}e2e", r"T_{\text{e2e}}")

    # 3. Clean up loose/dangling placeholders
    text = re.sub(r"\[ref\]|\\cite\{ref\}|\[\\cite\{ref\}\]", "", text)
    text = re.sub(r"\[\w+\d{4}\w*$", "", text, flags=re.MULTILINE)  # Clean truncated citation tokens like [smith2020surveillan
    text = re.sub(r"\[(?:Insert\s*[^\]]*|TODO[^\]]*|Placeholder[^\]]*|TBD[^\]]*)\]", "", text, flags=re.IGNORECASE)

    # 4. Abstract specific constraints: strictly no tables, footnotes, or citation tags
    if is_abstract:
        # Strip any markdown table lines from abstract
        text = re.sub(r"^\|[^\n]+\|\s*$", "", text, flags=re.MULTILINE)
        # Strip citation tokens like \cite{...} or [\cite{...}]
        text = re.sub(r"\\cite\{[^}]*\}|\[\\cite\{[^}]*\}\]", "", text)
        # Clean stray table remnants
        text = re.sub(r"Table\s+\d+.*", "", text, flags=re.IGNORECASE)

    # 5. Remove consecutive empty newlines
    text = re.sub(r"\n{3,}", "\n\n", text)

    return text.strip()
