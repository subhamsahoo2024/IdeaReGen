"""
Document Compilation Engines.
Supports compiling synthesized academic markdown into:
1. Markdown (.md): Direct UTF-8 deliverable.
2. LaTeX (.tex): Academic research paper or technical report template rendered via Jinja2.
3. Adobe PDF (.pdf): Strict two-column research paper PDF compiled via embedded Tectonic engine,
   or publication-grade vector-rendered multi-page deliverable via PyMuPDF.
4. Microsoft Word (.docx): Formatted document with OMML math equations, styled tables,
   two-column section layout for research papers, and code callout blocks via Pandoc and python-docx.
"""

import logging
import math
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from jinja2 import Environment, FileSystemLoader

from app.core.binaries import get_pandoc_path, get_tectonic_path

logger = logging.getLogger(__name__)

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"

jinja_env = Environment(
    loader=FileSystemLoader(str(TEMPLATES_DIR)),
    autoescape=False,
    trim_blocks=True,
    lstrip_blocks=True,
)


# ─── 1. Mathematical LaTeX Formatting Engine ────────────────────────────────

def extract_braced(text: str, start_pos: int) -> Tuple[str, int]:
    """Extracts content within { and matching }, returns (content, end_pos)."""
    if start_pos >= len(text) or text[start_pos] != "{":
        return "", start_pos
    depth = 0
    i = start_pos
    content_start = start_pos + 1
    while i < len(text):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return text[content_start:i], i + 1
        i += 1
    return text[content_start:], len(text)


def replace_macro_with_args(text: str, macro: str, num_args: int, formatter: Callable[..., str]) -> str:
    """Replaces macro with balanced braced arguments."""
    pattern = re.compile(re.escape(macro) + r"[\s_]*\{")
    while True:
        m = pattern.search(text)
        if not m:
            break
        args: List[str] = []
        pos = text.find("{", m.start())
        for _ in range(num_args):
            while pos < len(text) and text[pos] in (" ", "\t", "\n", "_", "^"):
                pos += 1
            if pos < len(text) and text[pos] == "{":
                arg, pos = extract_braced(text, pos)
                args.append(arg)
            else:
                break
        if len(args) == num_args:
            replacement = formatter(*args)
            text = text[:m.start()] + replacement + text[pos:]
        else:
            break
    return text


def format_latex_math(tex: str) -> Tuple[str, str]:
    """
    Transforms raw LaTeX math into clean, elegant mathematical typography
    with unicode symbols, fractions, superscripts, subscripts, and equation tags.
    Returns: (formatted_equation, equation_tag)
    """
    clean_tex = tex.strip()

    # 1. Extract Equation Tag / Number
    tag = ""
    tag_m = re.search(r"\\tag\*?\{([^}]+)\}", clean_tex)
    if tag_m:
        tag = f"({tag_m.group(1).strip()})"
        clean_tex = re.sub(r"\\tag\*?\{[^}]+\}", "", clean_tex)
    elif re.search(r"\((?:Eq\.\s*)?(\d+)\)\s*$", clean_tex):
        m = re.search(r"\((?:Eq\.\s*)?(\d+)\)\s*$", clean_tex)
        if m:
            tag = f"({m.group(1)})"
            clean_tex = clean_tex[:m.start()].strip()

    # 2. Spacing macros
    clean_tex = re.sub(r"\\[,;:!]", " ", clean_tex)
    clean_tex = re.sub(r"\\(?:quad|qquad)", "   ", clean_tex)

    # 3. Greek Letters
    greek = {
        "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ",
        "epsilon": "ε", "varepsilon": "ε", "zeta": "ζ", "eta": "η",
        "theta": "θ", "vartheta": "θ", "iota": "ι", "kappa": "κ",
        "lambda": "λ", "mu": "μ", "nu": "ν", "xi": "ξ",
        "pi": "π", "varpi": "ϖ", "rho": "ρ", "varrho": "ϱ",
        "sigma": "σ", "varsigma": "ς", "tau": "τ", "upsilon": "υ",
        "phi": "φ", "varphi": "ϕ", "chi": "χ", "psi": "ψ", "omega": "ω",
        "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ",
        "Xi": "Ξ", "Pi": "Π", "Sigma": "Σ", "Upsilon": "Υ",
        "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω",
    }
    for name, sym in greek.items():
        clean_tex = re.sub(r"\\" + name + r"(?![a-zA-Z])", f" {sym} ", clean_tex)

    # 4. Subscripts and Superscripts
    sub_map = {
        "0": "₀", "1": "₁", "2": "₂", "3": "₃", "4": "₄", "5": "₅", "6": "₆", "7": "₇", "8": "₈", "9": "₉",
        "i": "ᵢ", "j": "ⱼ", "k": "ₖ", "m": "ₘ", "n": "ₙ", "p": "ₚ", "t": "ₜ", "x": "ₓ", "y": "ᵧ",
    }
    sup_map = {
        "0": "⁰", "1": "¹", "2": "²", "3": "³", "4": "⁴", "5": "⁵", "6": "⁶", "7": "⁷", "8": "⁸", "9": "⁹",
        "+": "⁺", "-": "⁻", "n": "ⁿ", "t": "ᵗ", "T": "ᵀ",
    }
    clean_tex = re.sub(r"_\{([0-9ijkmnptxy])\}", lambda m: sub_map.get(m.group(1), m.group(0)), clean_tex)
    clean_tex = re.sub(r"\^\{([0-9ntT+-])\}", lambda m: sup_map.get(m.group(1), m.group(0)), clean_tex)
    clean_tex = re.sub(r"_([0-9ijkmnptxy])(?![a-zA-Z0-9])", lambda m: sub_map.get(m.group(1), f"_{m.group(1)}"), clean_tex)
    clean_tex = re.sub(r"\^([0-9ntT+-])(?![a-zA-Z0-9])", lambda m: sup_map.get(m.group(1), f"^{m.group(1)}"), clean_tex)

    # 5. Brackets & Delimiters
    clean_tex = re.sub(r"\\(?:left|right|bigl|bigr|Bigl|Bigr|biggl|biggr)\(", "(", clean_tex)
    clean_tex = re.sub(r"\\(?:left|right|bigl|bigr|Bigl|Bigr|biggl|biggr)\)", ")", clean_tex)
    clean_tex = re.sub(r"\\(?:left|right|bigl|bigr|Bigl|Bigr|biggl|biggr)\[", "[", clean_tex)
    clean_tex = re.sub(r"\\(?:left|right|bigl|bigr|Bigl|Bigr|biggl|biggr)\]", "]", clean_tex)
    clean_tex = re.sub(r"\\(?:left|right|bigl|bigr|Bigl|Bigr|biggl|biggr)\\\{", "{", clean_tex)
    clean_tex = re.sub(r"\\(?:left|right|bigl|bigr|Bigl|Bigr|biggl|biggr)\\\}", "}", clean_tex)
    clean_tex = re.sub(r"\\(?:left|right|bigl|bigr|Bigl|Bigr|biggl|biggr)\|", "|", clean_tex)
    clean_tex = re.sub(r"\\(?:left|right|bigl|bigr|Bigl|Bigr|biggl|biggr)\\\|", "‖", clean_tex)
    clean_tex = clean_tex.replace(r"\|", "‖").replace(r"\{", "{").replace(r"\}", "}")

    # 6. Underbrace & Overbrace
    clean_tex = replace_macro_with_args(clean_tex, r"\underbrace", 2, lambda a, b: f" {a} [{b}] ")
    clean_tex = replace_macro_with_args(clean_tex, r"\overbrace", 2, lambda a, b: f" {a} [{b}] ")

    # 7. Fractions & Roots
    clean_tex = replace_macro_with_args(
        clean_tex, r"\frac", 2,
        lambda a, b: f" ({a} / {b}) " if len(a.split()) > 1 or len(b.split()) > 1 else f" {a} / {b} "
    )
    clean_tex = replace_macro_with_args(clean_tex, r"\sqrt", 1, lambda a: f" √({a}) ")

    # 8. Wrappers
    for wrapper in (r"\text", r"\operatorname", r"\mathrm", r"\mathbf", r"\mathit", r"\mathcal", r"\mathbb", r"\bm"):
        clean_tex = replace_macro_with_args(clean_tex, wrapper, 1, lambda a: a)

    # 9. Named Functions
    clean_tex = re.sub(r"\\min\b", "min", clean_tex)
    clean_tex = re.sub(r"\\max\b", "max", clean_tex)
    clean_tex = re.sub(r"\\(?:arg\s*min|argmin)\b", "arg min", clean_tex)
    clean_tex = re.sub(r"\\(?:arg\s*max|argmax)\b", "arg max", clean_tex)
    clean_tex = re.sub(r"\\(?:log|ln|exp|sin|cos|tan|det|dim|tr)\b", lambda m: m.group(0)[1:], clean_tex)

    # 10. Operators
    ops = {
        r"\times": "×", r"\cdot": "·", r"\pm": "±", r"\mp": "∓",
        r"\leq": "≤", r"\le": "≤", r"\geq": "≥", r"\ge": "≥",
        r"\approx": "≈", r"\equiv": "≡", r"\neq": "≠", r"\ne": "≠",
        r"\sim": "~", r"\propto": "∝", r"\in": " ∈ ", r"\notin": " ∉ ",
        r"\subset": " ⊂ ", r"\subseteq": " ⊆ ", r"\cap": " ∩ ", r"\cup": " ∪ ",
        r"\to": " → ", r"\rightarrow": " → ", r"\leftarrow": " ← ",
        r"\infty": "∞", r"\nabla": "∇", r"\partial": "∂",
        r"\sum": "∑", r"\prod": "∏", r"\int": "∫",
    }
    for k, v in ops.items():
        clean_tex = re.sub(re.escape(k) + r"(?![a-zA-Z])", v, clean_tex)

    clean_tex = re.sub(r"[{}]", "", clean_tex)
    clean_tex = clean_tex.replace("\\", "")
    clean_tex = re.sub(r"\s+", " ", clean_tex).strip()
    return clean_tex, tag


def format_inline_math(text: str) -> str:
    """Formats inline LaTeX math expressions and citations for plain text rendering."""
    if not text:
        return ""
    out = re.sub(r"\\cite\{([^}]+)\}", r"[\1]", text)

    def _replace_math(match: re.Match) -> str:
        inner = match.group(1).strip()
        formatted, _ = format_latex_math(inner)
        return formatted or inner

    out = re.sub(r"\$([^\$\n]+)\$", _replace_math, out)
    out = re.sub(r"\\\((.+?)\\\)", _replace_math, out)
    out = re.sub(r"\*\*([^*]+)\*\*", r"\1", out)
    out = re.sub(r"\*([^*]+)\*", r"\1", out)
    return out


# ─── 2. Markdown Table Parser ────────────────────────────────────────────────

def parse_markdown_table(lines: List[str]) -> Tuple[List[str], List[List[str]]]:
    """Parses consecutive markdown table lines into headers and data rows."""
    raw_rows: List[List[str]] = []
    for line in lines:
        trimmed = line.strip()
        if not trimmed.startswith("|"):
            continue
        cells = [c.strip() for c in trimmed.strip("|").split("|")]
        if all(re.match(r"^:?-+:?$", c) for c in cells if c):
            continue
        formatted_cells = [format_inline_math(c) for c in cells]
        raw_rows.append(formatted_cells)

    if not raw_rows:
        return [], []

    headers = raw_rows[0]
    data_rows = raw_rows[1:]
    num_cols = len(headers)

    normalized_data: List[List[str]] = []
    for row in data_rows:
        if len(row) < num_cols:
            row.extend([""] * (num_cols - len(row)))
        normalized_data.append(row[:num_cols])

    return headers, normalized_data


# ─── 3. Markdown Deliverable Compiler ────────────────────────────────────────

def compile_markdown_deliverable(
    content: str,
    output_path: Path,
    title: Optional[str] = None,
) -> Tuple[Path, int]:
    """Compiles and writes markdown deliverable."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    out_content = content
    if title:
        clean_title = re.sub(r"[#*]", "", title.replace("_", " ")).strip()
        if clean_title and not content.startswith(f"# {clean_title}"):
            if content.startswith("# "):
                first_nl = content.find("\n")
                if first_nl != -1:
                    out_content = f"# {clean_title}" + content[first_nl:]
            else:
                out_content = f"# {clean_title}\n\n{content}"

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(out_content)

    words = len(out_content.split())
    estimated_pages = max(1, math.ceil(words / 450))
    return output_path, estimated_pages


# ─── 4. Jinja2 LaTeX Template Renderers ──────────────────────────────────────

def _sanitize_latex_text(text: str) -> str:
    """Sanitizes markdown inline formatting, links, and LaTeX special characters."""
    # 1. Simplify internal markdown anchor links [Label](#anchor) -> Label
    t = re.sub(r"\[([^\]]+)\]\(#[^\)]*\)", r"\1", text)
    # 2. Convert external markdown links [Label](url) -> \href{url}{Label}
    t = re.sub(r"\[([^\]]+)\]\((https?://[^\)]+)\)", r"\\href{\2}{\1}", t)
    # 3. Inline bold & italic
    t = re.sub(r"\*\*([^*]+)\*\*", r"\\textbf{\1}", t)
    t = re.sub(r"\*([^*]+)\*", r"\\textit{\1}", t)
    # 4. Escape LaTeX specials: %, &, #
    t = re.sub(r"(?<!\\)%", r"\%", t)
    t = re.sub(r"(?<!\\)&", r"\&", t)
    t = re.sub(r"(?<!\\)#", r"\#", t)
    return t


def _markdown_to_latex_body(text: str) -> str:
    """Converts markdown body lines into LaTeX code with native tables, math, and code blocks."""
    lines: List[str] = []
    raw_lines = text.splitlines()
    idx = 0
    while idx < len(raw_lines):
        line = raw_lines[idx]
        trimmed = line.strip()

        # 1. Code blocks: ```lang ... ```
        if trimmed.startswith("```"):
            lang = trimmed[3:].strip()
            code_lines: List[str] = []
            idx += 1
            while idx < len(raw_lines) and not raw_lines[idx].strip().startswith("```"):
                code_lines.append(raw_lines[idx])
                idx += 1
            idx += 1  # skip closing ```
            lines.append(r"\begin{lstlisting}")
            lines.extend(code_lines)
            lines.append(r"\end{lstlisting}")
            lines.append("")
            continue

        # 2. Markdown Tables: | col | col |
        if trimmed.startswith("|"):
            table_lines: List[str] = []
            while idx < len(raw_lines) and raw_lines[idx].strip().startswith("|"):
                table_lines.append(raw_lines[idx])
                idx += 1
            headers, data_rows = parse_markdown_table(table_lines)
            if headers:
                col_spec = "l" * len(headers)
                esc_headers = [_sanitize_latex_text(h) for h in headers]
                lines.append(r"\begin{table}[htbp]")
                lines.append(r"\centering")
                lines.append(f"\\begin{{tabular}}{{{col_spec}}}")
                lines.append(r"\toprule")
                lines.append(" & ".join(esc_headers) + r" \\")
                lines.append(r"\midrule")
                for r in data_rows:
                    esc_r = [_sanitize_latex_text(c) for c in r]
                    lines.append(" & ".join(esc_r) + r" \\")
                lines.append(r"\bottomrule")
                lines.append(r"\end{tabular}")
                lines.append(r"\end{table}")
                lines.append("")
            continue

        # 3. Block Formulas: \begin{equation}, \[ ... \], or $$ ... $$
        if trimmed.startswith(r"\begin{equation}"):
            formula_lines: List[str] = []
            idx += 1
            while idx < len(raw_lines) and not raw_lines[idx].strip().startswith(r"\end{equation}"):
                l_str = raw_lines[idx].strip()
                if l_str:
                    formula_lines.append(l_str)
                idx += 1
            idx += 1  # Skip \end{equation}
            lines.append(r"\begin{equation}")
            lines.extend(formula_lines)
            lines.append(r"\end{equation}")
            lines.append("")
            continue

        if trimmed in (r"\[", "$$") or (trimmed.startswith("$$") and not trimmed.endswith("$$")):
            closing_delim = r"\]" if trimmed == r"\[" else "$$"
            formula_lines: List[str] = []
            idx += 1
            while idx < len(raw_lines) and raw_lines[idx].strip() != closing_delim:
                l_str = raw_lines[idx].strip()
                if l_str:
                    formula_lines.append(l_str)
                idx += 1
            idx += 1  # Skip closing delimiter
            lines.append(r"\begin{equation}")
            lines.extend(formula_lines)
            lines.append(r"\end{equation}")
            lines.append("")
            continue
        elif (trimmed.startswith(r"\[") and trimmed.endswith(r"\]") and len(trimmed) > 4) or \
             (trimmed.startswith("$$") and trimmed.endswith("$$") and len(trimmed) > 4):
            eq_inner = trimmed[2:-2].strip()
            lines.append(r"\begin{equation}")
            lines.append(eq_inner)
            lines.append(r"\end{equation}")
            lines.append("")
            idx += 1
            continue

        # 4. Images: ![caption](path)
        img_match = re.match(r"!\[([^\]]*)\]\(([^)]+)\)", trimmed)
        if img_match:
            caption = _sanitize_latex_text(img_match.group(1))
            img_target = img_match.group(2).replace("\\", "/")
            lines.append(r"\begin{figure}[htbp]")
            lines.append(r"\centering")
            lines.append(f"\\includegraphics[width=0.85\\columnwidth]{{{img_target}}}")
            if caption:
                lines.append(f"\\caption{{{caption}}}")
            lines.append(r"\end{figure}")
            lines.append("")
            idx += 1
            continue

        # 5. Subsection Headings
        if trimmed.startswith("### "):
            sub_title = _sanitize_latex_text(trimmed[4:].strip())
            lines.append(f"\\subsubsection{{{sub_title}}}")
        elif trimmed.startswith("## "):
            sec_title = trimmed[3:].strip()
            clean_sec = _sanitize_latex_text(re.sub(r"^[IVXLCDM]+\.\s*", "", sec_title))
            lines.append(f"\\subsection{{{clean_sec}}}")
        elif trimmed in ("---", "***", "___"):
            lines.append(r"\bigskip\hrule\bigskip")
        elif trimmed.startswith("- ") or trimmed.startswith("* "):
            b_text = _sanitize_latex_text(trimmed[2:].strip())
            lines.append(f"\\begin{{itemize}}\\item {b_text}\\end{{itemize}}")
        elif re.match(r"^\d+\.\s+", trimmed):
            # Numbered list item
            num_m = re.match(r"^(\d+\.\s+)(.*)$", trimmed)
            if num_m:
                item_content = _sanitize_latex_text(num_m.group(2))
                lines.append(f"\\begin{{enumerate}}\\item {item_content}\\end{{enumerate}}")
            else:
                lines.append(_sanitize_latex_text(trimmed) + "\n")
        elif trimmed:
            conv = _sanitize_latex_text(trimmed)
            lines.append(conv + "\n")
        else:
            lines.append("")
        idx += 1

    return "\n".join(lines)


def parse_markdown_to_sections(content: str) -> Tuple[str, str, str, List[Dict[str, str]]]:
    """
    Extracts title, abstract, keywords, and body sections from synthesized academic markdown.
    Returns: (title, abstract, keywords, sections)
    """
    title = "Autonomous Research Paper"
    abstract = ""
    keywords = "Autonomous systems, edge artificial intelligence, robotics"
    sections: List[Dict[str, str]] = []

    raw_lines = content.splitlines()
    i = 0

    # Extract title
    for line in raw_lines:
        if line.startswith("# "):
            title = re.sub(r"[#*]", "", line[2:]).strip()
            break

    # Parse sections split by ##
    current_sec_title = ""
    current_sec_lines: List[str] = []

    while i < len(raw_lines):
        line = raw_lines[i]
        trimmed = line.strip()

        if trimmed.startswith("## "):
            if current_sec_title:
                body_tex = _markdown_to_latex_body("\n".join(current_sec_lines))
                sections.append({"title": current_sec_title, "content": body_tex})
                current_sec_lines = []

            raw_sec_name = trimmed[3:].strip()
            if "abstract" in raw_sec_name.lower():
                # Read abstract
                i += 1
                abs_lines: List[str] = []
                while i < len(raw_lines) and not raw_lines[i].strip().startswith("## "):
                    l = raw_lines[i].strip()
                    if "**Index Terms**—" in l or "Index Terms:" in l:
                        kw_m = re.search(r"(?:\*\*Index Terms\*\*—|Index Terms:)\s*([^\n]+)", l)
                        if kw_m:
                            keywords = kw_m.group(1).strip()
                    elif l:
                        # Strip citations and tables from abstract
                        clean_l = re.sub(r"\\cite\{[^}]*\}|\[\\cite\{[^}]*\}\]", "", l)
                        clean_l = re.sub(r"\*\*Abstract\*\*—?", "", clean_l).strip()
                        if not clean_l.startswith("|"):
                            abs_lines.append(clean_l)
                    i += 1
                abstract = " ".join(abs_lines).strip()
                current_sec_title = ""
                continue
            else:
                # Clean roman numeral from section title if present and escape LaTeX specials
                clean_name = _sanitize_latex_text(re.sub(r"^[IVXLCDM]+\.\s*", "", raw_sec_name))
                current_sec_title = clean_name
        else:
            if current_sec_title:
                current_sec_lines.append(line)
        i += 1

    if current_sec_title and current_sec_lines:
        body_tex = _markdown_to_latex_body("\n".join(current_sec_lines))
        sections.append({"title": current_sec_title, "content": body_tex})

    clean_final_title = _sanitize_latex_text(title)
    return clean_final_title, abstract, keywords, sections


def render_ieee_latex(
    title: str,
    abstract: str,
    keywords: str,
    sections: List[Dict[str, str]],
    authors: Optional[List[Dict[str, str]]] = None,
    bib_name: Optional[str] = "references",
    has_bib: bool = False,
) -> str:
    """Renders official two-column research paper LaTeX template via Jinja2."""
    template = jinja_env.get_template("ieee_template.tex.j2")
    return template.render(
        title=title,
        abstract=abstract,
        keywords=keywords,
        sections=sections,
        authors=authors,
        bib_name=bib_name,
        has_bib=has_bib,
    )


def render_report_latex(
    title: str,
    chapters: List[Dict[str, str]],
    author: Optional[str] = None,
    bib_name: Optional[str] = "references",
    has_bib: bool = False,
) -> str:
    """Renders single-column Technical Report LaTeX template via Jinja2."""
    template = jinja_env.get_template("report_template.tex.j2")
    return template.render(
        title=title,
        chapters=chapters,
        author=author or r"IdeaReGen - Ideate, Research, Generate",
        bib_name=bib_name,
        has_bib=has_bib,
    )


def compile_latex_deliverable(
    content: str,
    doc_type: str,
    title: str,
    output_path: Path,
    bib_content: Optional[str] = None,
) -> Tuple[Path, int]:
    """Compiles synthesized markdown into formatted LaTeX (.tex) using Jinja2 templates."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    clean_title = re.sub(r"[#*]", "", title.replace("_", " ")).strip() or "Academic Deliverable"

    parsed_title, abstract, keywords, sections = parse_markdown_to_sections(content)
    raw_title = clean_title if clean_title != "Academic Deliverable" else parsed_title
    final_title = raw_title.replace("&", r"\&").replace("%", r"\%")

    bib_file = output_path.parent / "references.bib"
    has_bib = (r"\cite{" in content) or (bib_content is not None and bool(bib_content.strip())) or (bib_file.exists() and bib_file.stat().st_size > 10)

    if doc_type.lower() == "ieee":
        latex_code = render_ieee_latex(
            title=final_title,
            abstract=abstract,
            keywords=keywords,
            sections=sections,
            bib_name="references" if has_bib else None,
            has_bib=has_bib,
        )
    else:
        latex_code = render_report_latex(
            title=final_title,
            chapters=sections,
            bib_name="references" if has_bib else None,
            has_bib=has_bib,
        )

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(latex_code)

    words = len(content.split())
    estimated_pages = max(1, math.ceil(words / 450))
    return output_path, estimated_pages


# ─── 5. Embedded Tectonic LaTeX Compiler (PDF) ──────────────────────────────

def compile_tex_with_tectonic(tex_path: Path, output_pdf: Path) -> Tuple[bool, int]:
    """
    Compiles a .tex file into a strict two-column research paper PDF (or report PDF) using the local Tectonic engine.
    Stages official document class into the compilation directory for zero-error offline execution.
    Returns: (success: bool, page_count: int)
    """
    tectonic_bin = get_tectonic_path()
    if not tectonic_bin:
        logger.warning("Tectonic binary not found; cannot compile LaTeX with tectonic.")
        return False, 0

    output_dir = tex_path.parent
    output_dir.mkdir(parents=True, exist_ok=True)

    # Stage IEEEtran.cls into the target directory if needed
    cls_src = TEMPLATES_DIR / "IEEEtran.cls"
    cls_dst = output_dir / "IEEEtran.cls"
    if cls_src.exists() and not cls_dst.exists():
        try:
            shutil.copy(cls_src, cls_dst)
        except Exception as e:
            logger.warning(f"Could not copy IEEEtran.cls to build folder: {e}")

    logger.info(f"[TECTONIC] Executing tectonic compiling '{tex_path.name}' into '{output_pdf.name}'...")
    try:
        res = subprocess.run(
            [str(tectonic_bin), "--chatter", "minimal", tex_path.name],
            cwd=str(output_dir),
            capture_output=True,
            text=True,
            timeout=120,
        )

        # Expected output from tectonic is <stem>.pdf in output_dir
        expected_pdf = output_dir / f"{tex_path.stem}.pdf"
        if res.returncode == 0 and expected_pdf.exists():
            if expected_pdf != output_pdf:
                shutil.copy(expected_pdf, output_pdf)

            pages = 1
            try:
                import fitz
                doc = fitz.open(str(output_pdf))
                pages = len(doc)
                doc.close()
            except Exception:
                pass

            logger.info(f"[TECTONIC] Compilation succeeded: '{output_pdf}' ({pages} pages)")
            return True, pages
        else:
            logger.warning(f"[TECTONIC] Tectonic returned non-zero ({res.returncode}): {res.stderr} {res.stdout}")
            return False, 0

    except Exception as exc:
        logger.error(f"[TECTONIC] Error during tectonic compilation: {exc}", exc_info=True)
        return False, 0


# ─── 6. Pandoc + python-docx Deliverable Compiler (.docx) ───────────────────

def compile_docx_with_pandoc(
    content: str,
    doc_type: str,
    title: str,
    output_path: Path,
    project_id: Optional[str] = None,
) -> Tuple[Path, int]:
    """
    Compiles synthesized markdown into a styled Microsoft Word document (.docx)
    using Pandoc for table and equation conversion, post-processed with python-docx
    for strict 2-column research paper layout or styled single-column Project Report layout.
    """
    try:
        import pypandoc
        from docx import Document
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.oxml import OxmlElement, parse_xml
        from docx.oxml.ns import nsdecls, qn
        from docx.shared import Inches, Pt, RGBColor

        output_path.parent.mkdir(parents=True, exist_ok=True)
        clean_title = re.sub(r"[#*]", "", title.replace("_", " ")).strip() or "Academic Deliverable"

        # Determine resource path for image embeds
        extra_args = ["--standalone"]
        if project_id:
            uploads_dir = Path("workspace") / "projects" / project_id / "uploads"
            if uploads_dir.exists():
                extra_args.append(f"--resource-path={uploads_dir.resolve()}")

        # 1. Convert via Pandoc (parses Markdown tables & LaTeX equations to OMML)
        logger.info(f"[PANDOC] Converting markdown to Word .docx deliverable at '{output_path.name}'...")
        pypandoc.convert_text(
            content,
            "docx",
            format="markdown",
            outputfile=str(output_path),
            extra_args=extra_args,
        )

        # 2. Post-process with python-docx
        doc = Document(str(output_path))

        if doc_type.lower() == "ieee":
            # Strict 2-column layout for research papers
            for sec in doc.sections:
                sec.top_margin = Inches(0.75)
                sec.bottom_margin = Inches(0.75)
                sec.left_margin = Inches(0.75)
                sec.right_margin = Inches(0.75)
                sectPr = sec._sectPr
                cols = sectPr.xpath('./w:cols')
                el = cols[0] if cols else OxmlElement('w:cols')
                el.set(qn('w:num'), '2')
                el.set(qn('w:space'), '720')  # 0.5 in gap
                if not cols:
                    sectPr.append(el)
        else:
            # Single-column Project Report styling
            for sec in doc.sections:
                sec.top_margin = Inches(1.0)
                sec.bottom_margin = Inches(1.0)
                sec.left_margin = Inches(1.0)
                sec.right_margin = Inches(1.0)

                # Running Header
                header = sec.header
                hp = header.paragraphs[0]
                hp.text = f"{clean_title} | Engineering Project Report"
                hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                for r in hp.runs:
                    r.font.size = Pt(8.5)
                    r.font.color.rgb = RGBColor(100, 116, 139)

            # Style Tables in Project Report
            for tbl in doc.tables:
                try:
                    tbl.style = "Table Grid"
                except Exception:
                    pass
                if len(tbl.rows) > 0:
                    for cell in tbl.rows[0].cells:
                        shading = parse_xml(r'<w:shd {} w:fill="F1F5F9"/>'.format(nsdecls("w")))
                        cell._tc.get_or_add_tcPr().append(shading)

        doc.save(str(output_path))
        words = len(content.split())
        estimated_pages = max(1, math.ceil(words / 450))
        logger.info(f"[PANDOC] Successfully compiled Word deliverable ({estimated_pages} pages)")
        return output_path, estimated_pages

    except Exception as exc:
        logger.warning(f"[PANDOC] Pandoc compilation error ({exc}); using internal docx compiler fallback.")
        return compile_docx_deliverable(content, doc_type, title, output_path)


# ─── 7. Fallback Microsoft Word (.docx) Compiler (python-docx) ───────────────

def compile_docx_deliverable(
    content: str,
    doc_type: str,
    title: str,
    output_path: Path,
) -> Tuple[Path, int]:
    """Compiles synthesized markdown into formatted Word (.docx) with native tables and math."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    clean_title = re.sub(r"[#*]", "", title.replace("_", " ")).strip() or "Academic Deliverable"

    try:
        from docx import Document
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.oxml import OxmlElement, parse_xml
        from docx.oxml.ns import nsdecls, qn
        from docx.shared import Inches, Pt, RGBColor

        doc = Document()

        if doc_type.lower() == "ieee":
            # Strict 2-column layout for research papers
            for sec in doc.sections:
                sec.top_margin = Inches(0.75)
                sec.bottom_margin = Inches(0.75)
                sec.left_margin = Inches(0.75)
                sec.right_margin = Inches(0.75)
                sectPr = sec._sectPr
                cols = sectPr.xpath('./w:cols')
                el = cols[0] if cols else OxmlElement('w:cols')
                el.set(qn('w:num'), '2')
                el.set(qn('w:space'), '720')  # 0.5 in gap
                if not cols:
                    sectPr.append(el)
        else:
            # Single-column Project Report styling
            for sec in doc.sections:
                sec.top_margin = Inches(1.0)
                sec.bottom_margin = Inches(1.0)
                sec.left_margin = Inches(1.0)
                sec.right_margin = Inches(1.0)

        # Document Title Header
        title_p = doc.add_heading(clean_title, level=0)
        title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER

        subtitle = doc.add_paragraph()
        subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
        sub_run = subtitle.add_run(
            f"{'RESEARCH PAPER' if doc_type.lower() == 'ieee' else doc_type.upper()} Deliverable | IdeaReGen - Ideate, Research, Generate"
        )
        sub_run.font.italic = True
        sub_run.font.color.rgb = RGBColor(100, 116, 139)

        doc.add_paragraph()

        raw_lines = content.splitlines()
        idx = 0
        while idx < len(raw_lines):
            line = raw_lines[idx]
            trimmed = line.strip()

            if not trimmed:
                idx += 1
                continue

            # 1. Native Word Tables
            if trimmed.startswith("|"):
                table_lines: List[str] = []
                while idx < len(raw_lines) and raw_lines[idx].strip().startswith("|"):
                    table_lines.append(raw_lines[idx])
                    idx += 1
                headers, data_rows = parse_markdown_table(table_lines)
                if headers:
                    table = doc.add_table(rows=len(data_rows) + 1, cols=len(headers))
                    table.style = "Table Grid"

                    hdr_cells = table.rows[0].cells
                    for col_i, h_text in enumerate(headers):
                        hdr_cells[col_i].text = h_text
                        for p in hdr_cells[col_i].paragraphs:
                            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                            for run in p.runs:
                                run.bold = True
                                run.font.color.rgb = RGBColor(15, 23, 42)
                        shading = parse_xml(r'<w:shd {} w:fill="F1F5F9"/>'.format(nsdecls("w")))
                        hdr_cells[col_i]._tc.get_or_add_tcPr().append(shading)

                    for row_i, r_data in enumerate(data_rows, 1):
                        row_cells = table.rows[row_i].cells
                        for col_i, cell_text in enumerate(r_data):
                            row_cells[col_i].text = cell_text
                            if row_i % 2 == 1:
                                shd = parse_xml(r'<w:shd {} w:fill="FAFAFA"/>'.format(nsdecls("w")))
                                row_cells[col_i]._tc.get_or_add_tcPr().append(shd)

                    doc.add_paragraph()
                continue

            # 2. Block Formulas
            if trimmed in (r"\[", "$$"):
                closing_delim = r"\]" if trimmed == r"\[" else "$$"
                formula_lines: List[str] = []
                idx += 1
                while idx < len(raw_lines) and raw_lines[idx].strip() != closing_delim:
                    formula_lines.append(raw_lines[idx])
                    idx += 1
                idx += 1

                raw_formula = " ".join(formula_lines)
                formatted_math, tag = format_latex_math(raw_formula)

                eq_p = doc.add_paragraph()
                eq_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                run = eq_p.add_run(formatted_math)
                run.font.italic = True
                run.font.size = Pt(10.5)
                run.font.color.rgb = RGBColor(15, 23, 42)

                if tag:
                    tag_run = eq_p.add_run(f"    {tag}")
                    tag_run.font.italic = False
                    tag_run.font.bold = True
                    tag_run.font.color.rgb = RGBColor(100, 116, 139)
                continue

            # 3. Headings
            if trimmed.startswith("### "):
                doc.add_heading(format_inline_math(trimmed[4:].strip()), level=3)
            elif trimmed.startswith("## "):
                doc.add_heading(format_inline_math(trimmed[3:].strip()), level=2)
            elif trimmed.startswith("# "):
                doc.add_heading(format_inline_math(trimmed[2:].strip()), level=1)
            elif trimmed in ("---", "***"):
                p = doc.add_paragraph()
                p.add_run("____________________________________________________").font.color.rgb = RGBColor(203, 213, 225)
            elif trimmed.startswith("- ") or trimmed.startswith("* "):
                bullet_text = format_inline_math(trimmed[2:].strip())
                doc.add_paragraph(bullet_text, style="List Bullet")
            elif re.match(r"^\d+\.\s+", trimmed):
                num_text = format_inline_math(re.sub(r"^\d+\.\s+", "", trimmed).strip())
                doc.add_paragraph(num_text, style="List Number")
            else:
                p = doc.add_paragraph()
                clean_p = format_inline_math(trimmed)
                p.add_run(clean_p)
            idx += 1

        doc.save(str(output_path))
        words = len(content.split())
        estimated_pages = max(1, math.ceil(words / 450))
        return output_path, estimated_pages

    except ImportError:
        logger.warning("python-docx not installed; writing fallback markdown deliverable.")
        return compile_markdown_deliverable(content, output_path)


# ─── 8. PyMuPDF PDF Deliverable Compiler (Fallback & Direct Vector) ──────────

WINDOWS_FONTS_DIR = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"


def _get_system_fonts() -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """Locates TrueType fonts on the system for Unicode rendering."""
    base = WINDOWS_FONTS_DIR / "arial.ttf"
    bold = WINDOWS_FONTS_DIR / "arialbd.ttf"
    math_f = WINDOWS_FONTS_DIR / "timesi.ttf"
    if not math_f.exists():
        math_f = WINDOWS_FONTS_DIR / "times.ttf"

    return (
        str(base) if base.exists() else None,
        str(bold) if bold.exists() else None,
        str(math_f) if math_f.exists() else None,
    )


def compile_pdf_deliverable(
    content: str,
    doc_type: str,
    title: str,
    output_path: Path,
) -> Tuple[Path, int]:
    """
    Compiles synthesized academic markdown into a publication-grade multi-page PDF via PyMuPDF.
    Renders structured tables, formulas, and styled typography.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    clean_title = re.sub(r"[#*]", "", title.replace("_", " ")).strip() or "Academic Deliverable"

    try:
        import fitz

        pdf_doc = fitz.open()

        PAGE_WIDTH = 612.0
        PAGE_HEIGHT = 792.0
        MARGIN_LEFT = 54.0
        MARGIN_TOP = 54.0
        MARGIN_RIGHT = 54.0
        MARGIN_BOTTOM = 54.0
        USABLE_WIDTH = PAGE_WIDTH - MARGIN_LEFT - MARGIN_RIGHT

        base_font_path, bold_font_path, math_font_path = _get_system_fonts()
        font_regular = "app-regular" if base_font_path else "helv"
        font_bold = "app-bold" if bold_font_path else "helv"
        font_math = "app-math" if math_font_path else "times-italic"

        fitz_base_font = fitz.Font(fontfile=base_font_path) if base_font_path else None
        fitz_math_font = fitz.Font(fontfile=math_font_path) if math_font_path else None

        def calc_text_width(text: str, is_math: bool = False, fontsize: float = 9.0) -> float:
            if is_math and fitz_math_font:
                try:
                    return fitz_math_font.text_length(text, fontsize=fontsize)
                except Exception:
                    pass
            if fitz_base_font:
                try:
                    return fitz_base_font.text_length(text, fontsize=fontsize)
                except Exception:
                    pass
            fn = font_math if is_math else font_regular
            try:
                return fitz.get_text_length(text, fontname=fn, fontsize=fontsize)
            except Exception:
                return len(text) * fontsize * 0.55

        def register_fonts(page: fitz.Page) -> None:
            if base_font_path:
                page.insert_font(fontname="app-regular", fontfile=base_font_path)
            if bold_font_path:
                page.insert_font(fontname="app-bold", fontfile=bold_font_path)
            if math_font_path:
                page.insert_font(fontname="app-math", fontfile=math_font_path)

        current_page = pdf_doc.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
        register_fonts(current_page)
        cursor_y = MARGIN_TOP

        def check_new_page(required_height: float) -> None:
            nonlocal current_page, cursor_y
            if cursor_y + required_height > (PAGE_HEIGHT - MARGIN_BOTTOM):
                current_page = pdf_doc.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
                register_fonts(current_page)
                cursor_y = MARGIN_TOP

        def draw_page_header_banner():
            nonlocal cursor_y
            current_page.insert_text(
                fitz.Point(MARGIN_LEFT, cursor_y + 16),
                clean_title[:80],
                fontsize=15,
                fontname=font_bold,
                color=(0.06, 0.10, 0.20),
            )
            cursor_y += 26

            sub_text = f"{'RESEARCH PAPER' if doc_type.lower() == 'ieee' else doc_type.upper()} Deliverable | IdeaReGen - Ideate, Research, Generate"
            current_page.insert_text(
                fitz.Point(MARGIN_LEFT, cursor_y + 10),
                sub_text,
                fontsize=8.5,
                fontname=font_regular,
                color=(0.40, 0.45, 0.55),
            )
            cursor_y += 18

            current_page.draw_line(
                fitz.Point(MARGIN_LEFT, cursor_y),
                fitz.Point(PAGE_WIDTH - MARGIN_RIGHT, cursor_y),
                color=(0.80, 0.83, 0.88),
                width=1.0,
            )
            cursor_y += 16

        draw_page_header_banner()

        # Table block renderer
        def render_table_block(headers: List[str], rows: List[List[str]]) -> None:
            nonlocal current_page, cursor_y
            if not headers:
                return

            num_cols = len(headers)
            col_lens = [len(h) for h in headers]
            for r in rows:
                for c_i, cell in enumerate(r):
                    if c_i < num_cols:
                        col_lens[c_i] = max(col_lens[c_i], min(len(cell), 60))

            total_lens = sum(col_lens) or 1
            col_widths = [max(45.0, USABLE_WIDTH * (l / total_lens)) for l in col_lens]
            scale = USABLE_WIDTH / sum(col_widths)
            col_widths = [w * scale for w in col_widths]

            def draw_table_header():
                nonlocal cursor_y
                header_h = 24.0
                current_page.draw_rect(
                    fitz.Rect(MARGIN_LEFT, cursor_y, MARGIN_LEFT + USABLE_WIDTH, cursor_y + header_h),
                    fill=(0.92, 0.94, 0.97),
                    color=(0.15, 0.20, 0.35),
                    width=1.2,
                )
                x = MARGIN_LEFT
                for idx_c, h in enumerate(headers):
                    w = col_widths[idx_c]
                    current_page.insert_text(
                        fitz.Point(x + 5, cursor_y + 15),
                        h[:30],
                        fontsize=8.5,
                        fontname=font_bold,
                        color=(0.06, 0.10, 0.22),
                    )
                    x += w
                cursor_y += header_h

            check_new_page(50.0)
            draw_table_header()

            for r_idx, row in enumerate(rows):
                cell_lines_list: List[List[str]] = []
                for c_idx, cell in enumerate(row):
                    w = col_widths[c_idx] - 8
                    words = cell.split()
                    lines: List[str] = []
                    cur = ""
                    for word in words:
                        cand = f"{cur} {word}".strip() if cur else word
                        if calc_text_width(cand, is_math=False, fontsize=7.5) > w and cur:
                            lines.append(cur)
                            cur = word
                        else:
                            cur = cand
                    if cur:
                        lines.append(cur)
                    cell_lines_list.append(lines)

                max_lines = max((len(l) for l in cell_lines_list), default=1)
                row_h = max(18.0, max_lines * 9.5 + 7.0)

                if cursor_y + row_h > (PAGE_HEIGHT - MARGIN_BOTTOM):
                    current_page = pdf_doc.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
                    register_fonts(current_page)
                    cursor_y = MARGIN_TOP
                    draw_table_header()

                bg_color = (1.0, 1.0, 1.0) if r_idx % 2 == 0 else (0.975, 0.985, 0.995)
                current_page.draw_rect(
                    fitz.Rect(MARGIN_LEFT, cursor_y, MARGIN_LEFT + USABLE_WIDTH, cursor_y + row_h),
                    fill=bg_color,
                    color=(0.85, 0.88, 0.92),
                    width=0.5,
                )

                x = MARGIN_LEFT
                for c_idx, lines in enumerate(cell_lines_list):
                    w = col_widths[c_idx]
                    text_y = cursor_y + 11.0
                    for line_str in lines:
                        current_page.insert_text(
                            fitz.Point(x + 5, text_y),
                            line_str,
                            fontsize=7.5,
                            fontname=font_regular,
                            color=(0.12, 0.16, 0.24),
                        )
                        text_y += 9.5
                    x += w

                cursor_y += row_h

            current_page.draw_line(
                fitz.Point(MARGIN_LEFT, cursor_y),
                fitz.Point(MARGIN_LEFT + USABLE_WIDTH, cursor_y),
                color=(0.15, 0.20, 0.35),
                width=1.0,
            )
            cursor_y += 12.0

        # Formula card renderer
        def render_formula_card(raw_formula: str) -> None:
            nonlocal current_page, cursor_y
            formatted_math, tag = format_latex_math(raw_formula)
            if not formatted_math:
                return

            words = formatted_math.split()
            lines: List[str] = []
            cur = ""
            max_eq_w = USABLE_WIDTH - (80 if tag else 40)
            for word in words:
                cand = f"{cur} {word}".strip() if cur else word
                if calc_text_width(cand, is_math=True, fontsize=10.0) > max_eq_w and cur:
                    lines.append(cur)
                    cur = word
                else:
                    cur = cand
            if cur:
                lines.append(cur)

            box_h = max(28.0, len(lines) * 13.0 + 12.0)
            check_new_page(box_h + 8.0)

            box_rect = fitz.Rect(MARGIN_LEFT, cursor_y, MARGIN_LEFT + USABLE_WIDTH, cursor_y + box_h)
            current_page.draw_rect(
                box_rect,
                fill=(0.975, 0.985, 0.995),
                color=(0.85, 0.88, 0.93),
                width=0.75,
            )

            current_page.draw_line(
                fitz.Point(MARGIN_LEFT, cursor_y),
                fitz.Point(MARGIN_LEFT, cursor_y + box_h),
                color=(0.22, 0.45, 0.78),
                width=2.5,
            )

            eq_y = cursor_y + 14.0
            for eq_line in lines:
                current_page.insert_text(
                    fitz.Point(MARGIN_LEFT + 14, eq_y),
                    eq_line,
                    fontsize=10.0,
                    fontname=font_math,
                    color=(0.06, 0.10, 0.20),
                )
                eq_y += 13.0

            if tag:
                tag_len = calc_text_width(tag, is_math=False, fontsize=9.0)
                tag_x = MARGIN_LEFT + USABLE_WIDTH - tag_len - 12
                tag_y = cursor_y + (box_h / 2.0) + 3.0
                current_page.insert_text(
                    fitz.Point(tag_x, tag_y),
                    tag,
                    fontsize=9.0,
                    fontname=font_bold,
                    color=(0.35, 0.40, 0.50),
                )

            cursor_y += box_h + 8.0

        # Main sequential rendering loop
        raw_lines = content.splitlines()
        idx = 0
        while idx < len(raw_lines):
            line = raw_lines[idx]
            trimmed = line.strip()

            if not trimmed:
                cursor_y += 6
                idx += 1
                continue

            # Tables
            if trimmed.startswith("|"):
                table_lines: List[str] = []
                while idx < len(raw_lines) and raw_lines[idx].strip().startswith("|"):
                    table_lines.append(raw_lines[idx])
                    idx += 1
                headers, data_rows = parse_markdown_table(table_lines)
                if headers:
                    render_table_block(headers, data_rows)
                continue

            # Block Formulas
            if trimmed in (r"\[", "$$") or trimmed.startswith(r"\[") or trimmed.startswith("$$"):
                closing_delim = r"\]" if trimmed.startswith(r"\[") else "$$"
                if trimmed.startswith(r"\[") and trimmed.endswith(r"\]") and len(trimmed) > 4:
                    render_formula_card(trimmed[2:-2].strip())
                    idx += 1
                    continue
                if trimmed.startswith("$$") and trimmed.endswith("$$") and len(trimmed) > 4:
                    render_formula_card(trimmed[2:-2].strip())
                    idx += 1
                    continue

                formula_lines: List[str] = []
                idx += 1
                while idx < len(raw_lines) and not raw_lines[idx].strip().endswith(closing_delim):
                    formula_lines.append(raw_lines[idx])
                    idx += 1
                if idx < len(raw_lines):
                    last_l = raw_lines[idx].strip()
                    if last_l != closing_delim:
                        formula_lines.append(last_l.replace(closing_delim, ""))
                    idx += 1

                render_formula_card(" ".join(formula_lines))
                continue

            # Headings
            if trimmed.startswith("# "):
                h_text = format_inline_math(trimmed[2:].strip())
                check_new_page(26)
                current_page.insert_text(fitz.Point(MARGIN_LEFT, cursor_y + 14), h_text, fontsize=13.5, fontname=font_bold, color=(0.06, 0.10, 0.20))
                cursor_y += 24
                idx += 1
                continue

            if trimmed.startswith("## "):
                h_text = format_inline_math(trimmed[3:].strip())
                check_new_page(22)
                current_page.insert_text(fitz.Point(MARGIN_LEFT, cursor_y + 12), h_text, fontsize=11.5, fontname=font_bold, color=(0.10, 0.20, 0.38))
                cursor_y += 20
                idx += 1
                continue

            if trimmed.startswith("### "):
                h_text = format_inline_math(trimmed[4:].strip())
                check_new_page(18)
                current_page.insert_text(fitz.Point(MARGIN_LEFT, cursor_y + 10), h_text, fontsize=10.0, fontname=font_bold, color=(0.15, 0.22, 0.32))
                cursor_y += 16
                idx += 1
                continue

            # Dividers
            if trimmed in ("---", "***", "___"):
                check_new_page(12)
                current_page.draw_line(fitz.Point(MARGIN_LEFT, cursor_y + 4), fitz.Point(PAGE_WIDTH - MARGIN_RIGHT, cursor_y + 4), color=(0.85, 0.88, 0.92), width=0.75)
                cursor_y += 14
                idx += 1
                continue

            # Paragraphs and Lists
            bullet_prefix = ""
            p_text = trimmed
            if trimmed.startswith("- ") or trimmed.startswith("* "):
                bullet_prefix = "• "
                p_text = trimmed[2:].strip()
            elif re.match(r"^\d+\.\s+", trimmed):
                bullet_prefix = re.match(r"^(\d+\.\s+)", trimmed).group(1)
                p_text = re.sub(r"^\d+\.\s+", "", trimmed).strip()

            clean_p = format_inline_math(p_text)
            render_text = f"{bullet_prefix}{clean_p}"

            indent = 12 if bullet_prefix else 0
            max_p_w = USABLE_WIDTH - indent
            words = render_text.split()
            current_line = ""
            for w in words:
                test_line = f"{current_line} {w}".strip() if current_line else w
                if calc_text_width(test_line, is_math=False, fontsize=9.0) > max_p_w and current_line:
                    check_new_page(14)
                    current_page.insert_text(fitz.Point(MARGIN_LEFT + indent, cursor_y + 9), current_line, fontsize=9.0, fontname=font_regular, color=(0.12, 0.15, 0.22))
                    cursor_y += 13.0
                    current_line = w
                else:
                    current_line = test_line

            if current_line:
                check_new_page(14)
                current_page.insert_text(fitz.Point(MARGIN_LEFT + indent, cursor_y + 9), current_line, fontsize=9.0, fontname=font_regular, color=(0.12, 0.15, 0.22))
                cursor_y += 13.0

            cursor_y += 3.5
            idx += 1

        total_pages = len(pdf_doc)
        for page_idx, page in enumerate(pdf_doc, 1):
            footer_text = f"Page {page_idx} of {total_pages}"
            page.insert_text(
                fitz.Point(PAGE_WIDTH / 2.0 - 24, PAGE_HEIGHT - 30),
                footer_text,
                fontsize=8.0,
                fontname=font_regular,
                color=(0.50, 0.55, 0.65),
            )

        pdf_doc.save(str(output_path))
        pdf_doc.close()
        return output_path, total_pages

    except ImportError:
        logger.warning("PyMuPDF (fitz) not available; writing fallback text deliverable.")
        return compile_markdown_deliverable(content, output_path)


# ─── 9. Main Compilation Router & Dual Deliverables ──────────────────────────

def compile_document(
    content: str,
    doc_type: str,
    target_format: str,
    title: str,
    output_path: Path,
    project_id: Optional[str] = None,
) -> Tuple[Path, int]:
    """
    Main compilation router. Dispatches to markdown, LaTeX (Jinja2), DOCX (Pandoc + python-docx),
    or PDF (Tectonic 2-column or PyMuPDF vector renderer).
    Returns:
      Tuple[Path, int]: (compiled_file_path, actual_or_estimated_page_count)
    """
    fmt = target_format.lower().strip()

    if fmt == "docx":
        return compile_docx_with_pandoc(content, doc_type, title, output_path, project_id=project_id)

    elif fmt == "tex":
        return compile_latex_deliverable(content, doc_type, title, output_path)

    elif fmt == "pdf":
        # 1. Render companion LaTeX file
        tex_path = output_path.with_suffix(".tex")
        compile_latex_deliverable(content, doc_type, title, tex_path)

        # 2. Attempt Tectonic compilation
        success, pages = compile_tex_with_tectonic(tex_path, output_path)
        if success and output_path.exists():
            return output_path, pages

        logger.info("[PDF] Using high-fidelity vector compiler for PDF deliverable.")
        return compile_pdf_deliverable(content, doc_type, title, output_path)

    else:  # 'md' or default
        return compile_markdown_deliverable(content, output_path, title=title)


def compile_dual_deliverables(
    content: str,
    doc_type: str,
    title: str,
    output_dir: Path,
    safe_title: str,
    project_id: Optional[str] = None,
    bib_content: Optional[str] = None,
) -> Dict[str, Tuple[Path, int]]:
    """
    Simultaneously compiles all deliverable formats:
    - Markdown (.md)
    - LaTeX (.tex) rendered via Jinja2
    - Two-column Research Paper PDF or Report PDF (.pdf) compiled via Tectonic
    - Styled Word document (.docx) compiled via Pandoc and styled with python-docx
    - Companion BibTeX bibliography (.bib) if provided
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    results: Dict[str, Tuple[Path, int]] = {}

    # 1. Markdown (.md)
    md_path = output_dir / f"{safe_title}.md"
    results["md"] = compile_markdown_deliverable(content, md_path, title=title)

    # 2. LaTeX (.tex)
    tex_path = output_dir / f"{safe_title}.tex"
    results["tex"] = compile_latex_deliverable(content, doc_type, title, tex_path, bib_content=bib_content)

    # 3. BibTeX (.bib) if provided
    if bib_content:
        bib_path = output_dir / "references.bib"
        with open(bib_path, "w", encoding="utf-8") as f:
            f.write(bib_content)

    # 4. PDF (.pdf) via Tectonic (fallback to PyMuPDF)
    pdf_path = output_dir / f"{safe_title}.pdf"
    tec_ok, pages = compile_tex_with_tectonic(tex_path, pdf_path)
    if tec_ok and pdf_path.exists():
        results["pdf"] = (pdf_path, pages)
    else:
        results["pdf"] = compile_pdf_deliverable(content, doc_type, title, pdf_path)

    # 5. Word (.docx) via Pandoc + python-docx
    docx_path = output_dir / f"{safe_title}.docx"
    results["docx"] = compile_docx_with_pandoc(content, doc_type, title, docx_path, project_id=project_id)

    return results
