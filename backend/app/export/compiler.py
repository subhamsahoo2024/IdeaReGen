"""
Document Compilation Engines.
Supports compiling synthesized academic markdown into:
1. Markdown (.md): Direct UTF-8 deliverable.
2. LaTeX (.tex): Academic IEEE conference or technical report template with native tables & equations.
3. Microsoft Word (.docx): Formatted document with headings, native tables, and styled equations.
4. Adobe PDF (.pdf): Vector-rendered multi-page deliverable via PyMuPDF with beautifully
   formatted tables and mathematical LaTeX formulas.
"""

import logging
import math
import os
import re
from pathlib import Path
from typing import Callable, List, Optional, Tuple

logger = logging.getLogger(__name__)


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

    # 3. Greek Letters (case-sensitive) - replace with spaces to protect boundaries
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

    # 4. Subscripts and Superscripts (early conversion)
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

    # 5. Brackets, Norms & Delimiters
    clean_tex = re.sub(r"\\(?:left|right|bigl|bigr|Bigl|Bigr|biggl|biggr)\(", "(", clean_tex)
    clean_tex = re.sub(r"\\(?:left|right|bigl|bigr|Bigl|Bigr|biggl|biggr)\)", ")", clean_tex)
    clean_tex = re.sub(r"\\(?:left|right|bigl|bigr|Bigl|Bigr|biggl|biggr)\[", "[", clean_tex)
    clean_tex = re.sub(r"\\(?:left|right|bigl|bigr|Bigl|Bigr|biggl|biggr)\]", "]", clean_tex)
    clean_tex = re.sub(r"\\(?:left|right|bigl|bigr|Bigl|Bigr|biggl|biggr)\\\{", "{", clean_tex)
    clean_tex = re.sub(r"\\(?:left|right|bigl|bigr|Bigl|Bigr|biggl|biggr)\\\}", "}", clean_tex)
    clean_tex = re.sub(r"\\(?:left|right|bigl|bigr|Bigl|Bigr|biggl|biggr)\|", "|", clean_tex)
    clean_tex = re.sub(r"\\(?:left|right|bigl|bigr|Bigl|Bigr|biggl|biggr)\\\|", "‖", clean_tex)
    clean_tex = clean_tex.replace(r"\|", "‖")
    clean_tex = clean_tex.replace(r"\{", "{").replace(r"\}", "}")

    # 6. Underbrace & Overbrace
    clean_tex = replace_macro_with_args(clean_tex, r"\underbrace", 2, lambda a, b: f" {a} [{b}] ")
    clean_tex = replace_macro_with_args(clean_tex, r"\overbrace", 2, lambda a, b: f" {a} [{b}] ")

    # 7. Fractions & Roots
    clean_tex = replace_macro_with_args(
        clean_tex, r"\frac", 2,
        lambda a, b: f" ({a} / {b}) " if len(a.split()) > 1 or len(b.split()) > 1 else f" {a} / {b} "
    )
    clean_tex = replace_macro_with_args(clean_tex, r"\sqrt", 1, lambda a: f" √({a}) ")

    # 8. Formatting & Wrapper Macros
    for wrapper in (r"\text", r"\operatorname", r"\mathrm", r"\mathbf", r"\mathit", r"\mathcal", r"\mathbb", r"\bm"):
        clean_tex = replace_macro_with_args(clean_tex, wrapper, 1, lambda a: a)

    # 9. Named Functions
    clean_tex = re.sub(r"\\min\b", "min", clean_tex)
    clean_tex = re.sub(r"\\max\b", "max", clean_tex)
    clean_tex = re.sub(r"\\(?:arg\s*min|argmin)\b", "arg min", clean_tex)
    clean_tex = re.sub(r"\\(?:arg\s*max|argmax)\b", "arg max", clean_tex)
    clean_tex = re.sub(r"\\(?:log|ln|exp|sin|cos|tan|det|dim|tr)\b", lambda m: m.group(0)[1:], clean_tex)

    # 10. Math Operators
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

    # Multi-character subscripts/superscripts: _{word} -> _word
    clean_tex = re.sub(r"_\{([^{}]+)\}", r"_\1", clean_tex)
    clean_tex = re.sub(r"\^\{([^{}]+)\}", r"^\1", clean_tex)

    # 11. Final Cleanup and Spacing Refinements
    clean_tex = re.sub(r"[{}]", "", clean_tex)
    clean_tex = clean_tex.replace("\\", "")
    clean_tex = re.sub(r"_\s+", "_", clean_tex)
    clean_tex = re.sub(r"\s+_", "_", clean_tex)
    clean_tex = re.sub(r"\btr\s*\(", "tr(", clean_tex)
    clean_tex = re.sub(r"\(\s+", "(", clean_tex)
    clean_tex = re.sub(r"\s+\)", ")", clean_tex)
    clean_tex = re.sub(r"\[\s+", "[", clean_tex)
    clean_tex = re.sub(r"\s+\]", "]", clean_tex)
    clean_tex = re.sub(r"\s+,", ",", clean_tex)
    clean_tex = re.sub(r"\s*=\s*", " = ", clean_tex)
    clean_tex = re.sub(r"\s*\+\s*", " + ", clean_tex)
    clean_tex = re.sub(r"\s+", " ", clean_tex).strip()
    return clean_tex, tag


def format_inline_math(text: str) -> str:
    """
    Formats inline LaTeX math expressions like $...$ or \\(...\\) and academic citations.
    """
    if not text:
        return ""

    # Replace citation tags: \cite{key} -> [key]
    out = re.sub(r"\\cite\{([^}]+)\}", r"[\1]", text)

    # Inline math with $...$
    def _replace_math(match: re.Match) -> str:
        inner = match.group(1).strip()
        formatted, _ = format_latex_math(inner)
        return formatted or inner

    out = re.sub(r"\$([^\$\n]+)\$", _replace_math, out)
    out = re.sub(r"\\\((.+?)\\\)", _replace_math, out)

    # Clean markdown bold/italics
    out = re.sub(r"\*\*([^*]+)\*\*", r"\1", out)
    out = re.sub(r"\*([^*]+)\*", r"\1", out)
    out = out.replace("~", " ")
    return out


# ─── 2. Markdown Table Parser ────────────────────────────────────────────────

def parse_markdown_table(lines: List[str]) -> Tuple[List[str], List[List[str]]]:
    """
    Parses consecutive markdown table lines into headers and data rows.
    Strips formatting artifacts and applies inline math formatting to cell text.
    """
    raw_rows: List[List[str]] = []
    for line in lines:
        trimmed = line.strip()
        if not trimmed.startswith("|"):
            continue
        cells = [c.strip() for c in trimmed.strip("|").split("|")]
        # Skip markdown separator rows (e.g. |:---|:---|)
        if all(re.match(r"^:?-+:?$", c) for c in cells if c):
            continue
        formatted_cells = [format_inline_math(c) for c in cells]
        raw_rows.append(formatted_cells)

    if not raw_rows:
        return [], []

    headers = raw_rows[0]
    data_rows = raw_rows[1:]
    num_cols = len(headers)

    # Normalize data rows to match header column count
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
    estimated_pages = max(1, math.ceil(words / 500))
    return output_path, estimated_pages


# ─── 4. LaTeX Deliverable Compiler ───────────────────────────────────────────

def compile_latex_deliverable(
    content: str,
    doc_type: str,
    title: str,
    output_path: Path,
) -> Tuple[Path, int]:
    """Compiles synthesized markdown into formatted LaTeX (.tex) with native tables and math."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    clean_title = re.sub(r"[#*]", "", title.replace("_", " ")).strip() or "Academic Research Deliverable"

    lines: List[str] = []

    if doc_type.lower() == "ieee":
        lines.extend([
            r"\documentclass[conference]{IEEEtran}",
            r"\IEEEoverridecommandlockouts",
            r"\usepackage{cite}",
            r"\usepackage{amsmath,amssymb,amsfonts}",
            r"\usepackage{algorithmic}",
            r"\usepackage{graphicx}",
            r"\usepackage{textcomp}",
            r"\usepackage{xcolor}",
            r"\usepackage{booktabs}",
            r"\usepackage{hyperref}",
            r"\def\BibTeX{{\rm B\kern-.05em{\sc i\kern-.025em b}\kern-.08em",
            r"    T\kern-.1667em\lower.7ex\hbox{E}\kern-.125emX}}",
            r"\begin{document}",
            f"\\title{{{clean_title}}}",
            r"\author{\IEEEauthorblockN{Academic \& Innovation Copilot Workbench Research Team}\\",
            r"\IEEEauthorblockA{\textit{Autonomous Systems and AI Laboratory} \\",
            r"academic-workbench@local}}",
            r"\maketitle",
            "",
        ])
    else:
        lines.extend([
            r"\documentclass[11pt,a4paper]{article}",
            r"\usepackage[margin=1in]{geometry}",
            r"\usepackage{amsmath,amssymb,amsfonts}",
            r"\usepackage{graphicx}",
            r"\usepackage{booktabs}",
            r"\usepackage{hyperref}",
            r"\usepackage{enumitem}",
            f"\\title{{{clean_title}}}",
            r"\author{Academic \& Innovation Copilot Workbench}",
            r"\date{\today}",
            r"\begin{document}",
            r"\maketitle",
            r"\tableofcontents",
            r"\newpage",
            "",
        ])

    raw_lines = content.splitlines()
    idx = 0
    while idx < len(raw_lines):
        line = raw_lines[idx]
        trimmed = line.strip()

        # Handle Tables
        if trimmed.startswith("|"):
            table_lines: List[str] = []
            while idx < len(raw_lines) and raw_lines[idx].strip().startswith("|"):
                table_lines.append(raw_lines[idx])
                idx += 1
            headers, data_rows = parse_markdown_table(table_lines)
            if headers:
                col_spec = "l" * len(headers)
                lines.append(r"\begin{table}[htbp]")
                lines.append(r"\centering")
                lines.append(f"\\begin{{tabular}}{{{col_spec}}}")
                lines.append(r"\toprule")
                lines.append(" & ".join(headers) + r" \\")
                lines.append(r"\midrule")
                for r in data_rows:
                    lines.append(" & ".join(r) + r" \\")
                lines.append(r"\bottomrule")
                lines.append(r"\end{tabular}")
                lines.append(r"\end{table}")
                lines.append("")
            continue

        # Handle Block Formulas: \[ ... \] or $$ ... $$
        if trimmed in (r"\[", "$$"):
            closing_delim = r"\]" if trimmed == r"\[" else "$$"
            formula_lines: List[str] = []
            idx += 1
            while idx < len(raw_lines) and raw_lines[idx].strip() != closing_delim:
                formula_lines.append(raw_lines[idx])
                idx += 1
            idx += 1  # Skip closing delimiter
            lines.append(r"\begin{equation}")
            lines.extend(formula_lines)
            lines.append(r"\end{equation}")
            lines.append("")
            continue

        # Headings
        if trimmed.startswith("### "):
            lines.append(f"\\subsubsection{{{trimmed[4:].strip()}}}")
        elif trimmed.startswith("## "):
            lines.append(f"\\subsection{{{trimmed[3:].strip()}}}")
        elif trimmed.startswith("# "):
            lines.append(f"\\section{{{trimmed[2:].strip()}}}")
        elif trimmed in ("---", "***", "___"):
            lines.append(r"\bigskip\hrule\bigskip")
        elif trimmed.startswith("- ") or trimmed.startswith("* "):
            b_text = trimmed[2:].strip().replace("%", r"\%").replace("&", r"\&")
            lines.append(f"\\begin{{itemize}}\\item {b_text}\\end{{itemize}}")
        elif trimmed:
            conv = re.sub(r"\*\*([^*]+)\*\*", r"\\textbf{\1}", trimmed)
            conv = re.sub(r"\*([^*]+)\*", r"\\textit{\1}", conv)
            conv = conv.replace("%", r"\%").replace("&", r"\&")
            lines.append(conv + "\n")
        else:
            lines.append("")
        idx += 1

    lines.append(r"\end{document}")
    latex_code = "\n".join(lines)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(latex_code)

    words = len(content.split())
    estimated_pages = max(1, math.ceil(words / 500))
    return output_path, estimated_pages


# ─── 5. Microsoft Word (.docx) Deliverable Compiler ──────────────────────────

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

        # Document Title Header
        title_p = doc.add_heading(clean_title, level=0)
        title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER

        subtitle = doc.add_paragraph()
        subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
        sub_run = subtitle.add_run(
            f"{doc_type.upper()} Deliverable | Academic & Innovation Copilot Workbench"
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

                    # Header Row Styling
                    hdr_cells = table.rows[0].cells
                    for col_i, h_text in enumerate(headers):
                        hdr_cells[col_i].text = h_text
                        for p in hdr_cells[col_i].paragraphs:
                            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                            for run in p.runs:
                                run.bold = True
                                run.font.color.rgb = RGBColor(15, 23, 42)
                        # Shading: slate-100
                        shading = parse_xml(r'<w:shd {} w:fill="F1F5F9"/>'.format(nsdecls("w")))
                        hdr_cells[col_i]._tc.get_or_add_tcPr().append(shading)

                    # Data Rows
                    for row_i, r_data in enumerate(data_rows, 1):
                        row_cells = table.rows[row_i].cells
                        for col_i, cell_text in enumerate(r_data):
                            row_cells[col_i].text = cell_text
                            if row_i % 2 == 1:
                                shd = parse_xml(r'<w:shd {} w:fill="FAFAFA"/>'.format(nsdecls("w")))
                                row_cells[col_i]._tc.get_or_add_tcPr().append(shd)

                    doc.add_paragraph()  # Spacing after table
                continue

            # 2. Block Formulas
            if trimmed in (r"\[", "$$"):
                closing_delim = r"\]" if trimmed == r"\[" else "$$"
                formula_lines: List[str] = []
                idx += 1
                while idx < len(raw_lines) and raw_lines[idx].strip() != closing_delim:
                    formula_lines.append(raw_lines[idx])
                    idx += 1
                idx += 1  # Skip closing delimiter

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
        estimated_pages = max(1, math.ceil(words / 500))
        return output_path, estimated_pages

    except ImportError:
        logger.warning("python-docx not installed; writing fallback markdown deliverable.")
        return compile_markdown_deliverable(content, output_path)


# ─── 6. PDF Deliverable Compiler (PyMuPDF with Tables & Math) ────────────────

WINDOWS_FONTS_DIR = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"


def _get_system_fonts() -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """Locates TrueType fonts on the system for full Unicode math rendering."""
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
    Compiles synthesized academic markdown into a publication-grade multi-page PDF via PyMuPDF (fitz).
    Renders structured tables with headers, borders, zebra-striping, and formula callout cards.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    clean_title = re.sub(r"[#*]", "", title.replace("_", " ")).strip() or "Academic Deliverable"

    try:
        import fitz

        pdf_doc = fitz.open()

        # Page Dimensions (Standard Letter: 612 x 792 pt, 72 pt = 1 in)
        PAGE_WIDTH = 612.0
        PAGE_HEIGHT = 792.0
        MARGIN_LEFT = 54.0
        MARGIN_TOP = 54.0
        MARGIN_RIGHT = 54.0
        MARGIN_BOTTOM = 54.0
        USABLE_WIDTH = PAGE_WIDTH - MARGIN_LEFT - MARGIN_RIGHT

        # Font setup for TrueType Unicode support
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
            # Document Title
            current_page.insert_text(
                fitz.Point(MARGIN_LEFT, cursor_y + 16),
                clean_title[:80],
                fontsize=15,
                fontname=font_bold,
                color=(0.06, 0.10, 0.20),
            )
            cursor_y += 26

            # Subtitle Header
            sub_text = f"{doc_type.upper()} Deliverable | Academic & Innovation Copilot Workbench"
            current_page.insert_text(
                fitz.Point(MARGIN_LEFT, cursor_y + 10),
                sub_text,
                fontsize=8.5,
                fontname=font_regular,
                color=(0.40, 0.45, 0.55),
            )
            cursor_y += 18

            # Divider line
            current_page.draw_line(
                fitz.Point(MARGIN_LEFT, cursor_y),
                fitz.Point(PAGE_WIDTH - MARGIN_RIGHT, cursor_y),
                color=(0.80, 0.83, 0.88),
                width=1.0,
            )
            cursor_y += 16

        draw_page_header_banner()

        # ─── Table Drawing Helper ───────────────────────────────────────────
        def render_table_block(headers: List[str], rows: List[List[str]]) -> None:
            nonlocal current_page, cursor_y
            if not headers:
                return

            num_cols = len(headers)

            # Compute column widths proportionally based on character length
            col_lens = [len(h) for h in headers]
            for r in rows:
                for c_i, cell in enumerate(r):
                    if c_i < num_cols:
                        col_lens[c_i] = max(col_lens[c_i], min(len(cell), 60))

            total_lens = sum(col_lens) or 1
            col_widths = [max(45.0, USABLE_WIDTH * (l / total_lens)) for l in col_lens]
            # Normalize to exactly USABLE_WIDTH
            scale = USABLE_WIDTH / sum(col_widths)
            col_widths = [w * scale for w in col_widths]

            def draw_table_header():
                nonlocal cursor_y
                header_h = 24.0
                # Background rect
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

            # Draw Data Rows
            for r_idx, row in enumerate(rows):
                # Calculate wrapped lines per cell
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

                # Page break check for table row: re-draw header on new page
                if cursor_y + row_h > (PAGE_HEIGHT - MARGIN_BOTTOM):
                    current_page = pdf_doc.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
                    register_fonts(current_page)
                    cursor_y = MARGIN_TOP
                    draw_table_header()

                # Zebra background
                bg_color = (1.0, 1.0, 1.0) if r_idx % 2 == 0 else (0.975, 0.985, 0.995)
                current_page.draw_rect(
                    fitz.Rect(MARGIN_LEFT, cursor_y, MARGIN_LEFT + USABLE_WIDTH, cursor_y + row_h),
                    fill=bg_color,
                    color=(0.85, 0.88, 0.92),
                    width=0.5,
                )

                # Cell text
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

            # Bottom border
            current_page.draw_line(
                fitz.Point(MARGIN_LEFT, cursor_y),
                fitz.Point(MARGIN_LEFT + USABLE_WIDTH, cursor_y),
                color=(0.15, 0.20, 0.35),
                width=1.0,
            )
            cursor_y += 12.0

        # ─── Block Formula Drawing Helper ────────────────────────────────────
        def render_formula_card(raw_formula: str) -> None:
            nonlocal current_page, cursor_y
            formatted_math, tag = format_latex_math(raw_formula)
            if not formatted_math:
                return

            # Check wrapping if formula string is long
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

            # Draw Formula Card Box
            box_rect = fitz.Rect(MARGIN_LEFT, cursor_y, MARGIN_LEFT + USABLE_WIDTH, cursor_y + box_h)
            current_page.draw_rect(
                box_rect,
                fill=(0.975, 0.985, 0.995),
                color=(0.85, 0.88, 0.93),
                width=0.75,
            )

            # Left Blue Accent Bar
            current_page.draw_line(
                fitz.Point(MARGIN_LEFT, cursor_y),
                fitz.Point(MARGIN_LEFT, cursor_y + box_h),
                color=(0.22, 0.45, 0.78),
                width=2.5,
            )

            # Insert Formula Text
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

            # Insert Tag if available (Right Aligned)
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

        # ─── Main Content Parsing & Sequential Rendering Loop ────────────────
        raw_lines = content.splitlines()
        idx = 0
        while idx < len(raw_lines):
            line = raw_lines[idx]
            trimmed = line.strip()

            if not trimmed:
                cursor_y += 6
                idx += 1
                continue

            # 1. Parse & Render Markdown Tables
            if trimmed.startswith("|"):
                table_lines: List[str] = []
                while idx < len(raw_lines) and raw_lines[idx].strip().startswith("|"):
                    table_lines.append(raw_lines[idx])
                    idx += 1
                headers, data_rows = parse_markdown_table(table_lines)
                if headers:
                    render_table_block(headers, data_rows)
                continue

            # 2. Parse & Render Block Formulas: \[ ... \] or $$ ... $$
            if trimmed in (r"\[", "$$") or trimmed.startswith(r"\[") or trimmed.startswith("$$"):
                closing_delim = r"\]" if trimmed.startswith(r"\[") else "$$"
                # Check single-line equation: \[ eq \]
                if trimmed.startswith(r"\[") and trimmed.endswith(r"\]") and len(trimmed) > 4:
                    raw_eq = trimmed[2:-2].strip()
                    render_formula_card(raw_eq)
                    idx += 1
                    continue
                if trimmed.startswith("$$") and trimmed.endswith("$$") and len(trimmed) > 4:
                    raw_eq = trimmed[2:-2].strip()
                    render_formula_card(raw_eq)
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
                    idx += 1  # Skip closing delimiter line

                render_formula_card(" ".join(formula_lines))
                continue

            # 3. Headings
            if trimmed.startswith("# "):
                h_text = format_inline_math(trimmed[2:].strip())
                check_new_page(26)
                current_page.insert_text(
                    fitz.Point(MARGIN_LEFT, cursor_y + 14),
                    h_text,
                    fontsize=13.5,
                    fontname=font_bold,
                    color=(0.06, 0.10, 0.20),
                )
                cursor_y += 24
                idx += 1
                continue

            if trimmed.startswith("## "):
                h_text = format_inline_math(trimmed[3:].strip())
                check_new_page(22)
                current_page.insert_text(
                    fitz.Point(MARGIN_LEFT, cursor_y + 12),
                    h_text,
                    fontsize=11.5,
                    fontname=font_bold,
                    color=(0.10, 0.20, 0.38),
                )
                cursor_y += 20
                idx += 1
                continue

            if trimmed.startswith("### "):
                h_text = format_inline_math(trimmed[4:].strip())
                check_new_page(18)
                current_page.insert_text(
                    fitz.Point(MARGIN_LEFT, cursor_y + 10),
                    h_text,
                    fontsize=10.0,
                    fontname=font_bold,
                    color=(0.15, 0.22, 0.32),
                )
                cursor_y += 16
                idx += 1
                continue

            # 4. Dividers
            if trimmed in ("---", "***", "___"):
                check_new_page(12)
                current_page.draw_line(
                    fitz.Point(MARGIN_LEFT, cursor_y + 4),
                    fitz.Point(PAGE_WIDTH - MARGIN_RIGHT, cursor_y + 4),
                    color=(0.85, 0.88, 0.92),
                    width=0.75,
                )
                cursor_y += 14
                idx += 1
                continue

            # 5. Table Footnotes / Captions
            if trimmed.startswith(r"\*") or trimmed.startswith("*Note:") or trimmed.startswith("Table "):
                footnote_text = format_inline_math(trimmed.replace(r"\*", "*"))
                check_new_page(14)
                current_page.insert_text(
                    fitz.Point(MARGIN_LEFT + 4, cursor_y + 8),
                    footnote_text,
                    fontsize=7.5,
                    fontname=font_regular,
                    color=(0.40, 0.45, 0.55),
                )
                cursor_y += 14
                idx += 1
                continue

            # 6. Bullets, Numbered Lists & Standard Paragraphs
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

            # Word wrapping with calc_text_width
            indent = 12 if bullet_prefix else 0
            max_p_w = USABLE_WIDTH - indent
            words = render_text.split()
            current_line = ""
            for w in words:
                test_line = f"{current_line} {w}".strip() if current_line else w
                if calc_text_width(test_line, is_math=False, fontsize=9.0) > max_p_w and current_line:
                    check_new_page(14)
                    current_page.insert_text(
                        fitz.Point(MARGIN_LEFT + indent, cursor_y + 9),
                        current_line,
                        fontsize=9.0,
                        fontname=font_regular,
                        color=(0.12, 0.15, 0.22),
                    )
                    cursor_y += 13.0
                    current_line = w
                else:
                    current_line = test_line

            if current_line:
                check_new_page(14)
                current_page.insert_text(
                    fitz.Point(MARGIN_LEFT + indent, cursor_y + 9),
                    current_line,
                    fontsize=9.0,
                    fontname=font_regular,
                    color=(0.12, 0.15, 0.22),
                )
                cursor_y += 13.0

            cursor_y += 3.5
            idx += 1

        # Page numbering footer on all pages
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


# ─── 7. Main Compilation Router ──────────────────────────────────────────────

def compile_document(
    content: str,
    doc_type: str,
    target_format: str,
    title: str,
    output_path: Path,
) -> Tuple[Path, int]:
    """
    Main compilation router. Dispatches to markdown, LaTeX, DOCX, or PDF compiler.
    Returns:
      Tuple[Path, int]: (compiled_file_path, actual_or_estimated_page_count)
    """
    fmt = target_format.lower().strip()
    if fmt == "docx":
        return compile_docx_deliverable(content, doc_type, title, output_path)
    elif fmt == "tex":
        return compile_latex_deliverable(content, doc_type, title, output_path)
    elif fmt == "pdf":
        return compile_pdf_deliverable(content, doc_type, title, output_path)
    else:  # 'md' or default
        return compile_markdown_deliverable(content, output_path, title=title)
