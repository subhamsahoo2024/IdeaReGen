import React, { useState, useEffect, useMemo } from "react";
import ReactMarkdown from "react-markdown";
import {
  Copy,
  Check,
  Table as TableIcon,
  Code,
  Sigma,
  Info,
  Lightbulb,
  AlertTriangle,
  AlertCircle,
  ExternalLink,
} from "lucide-react";
import { clsx } from "clsx";

declare global {
  interface Window {
    katex?: {
      renderToString: (tex: string, options?: any) => string;
    };
  }
}

// ─── Copy Button Component ──────────────────────────────────────────────────

export function CopyButton({
  text,
  label = "Copy",
  className,
}: {
  text: string;
  label?: string;
  className?: string;
}) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async (e: React.MouseEvent) => {
    e.stopPropagation();
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch (e) {
      console.warn("Failed to copy text:", e);
    }
  };

  return (
    <button
      onClick={handleCopy}
      type="button"
      className={clsx(
        "inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium text-slate-400 hover:text-slate-100 bg-slate-800/80 hover:bg-slate-700/80 border border-slate-700/60 transition-all select-none shadow-sm",
        copied && "border-emerald-500/50 bg-emerald-950/30 text-emerald-300",
        className
      )}
      title="Copy to clipboard"
    >
      {copied ? (
        <>
          <Check className="w-3.5 h-3.5 text-emerald-400" />
          <span className="text-emerald-400 font-semibold text-[11px]">Copied!</span>
        </>
      ) : (
        <>
          <Copy className="w-3.5 h-3.5" />
          <span className="text-[11px]">{label}</span>
        </>
      )}
    </button>
  );
}

// ─── Math Formatting & KaTeX Integration ────────────────────────────────────

export function formatMathFallback(latex: string): string {
  let s = latex.trim();

  // Common LaTeX replacements for offline or pre-KaTeX fallback
  const replacements: [RegExp, string][] = [
    [/\\int_\{([^}]+)\}\^\{([^}]+)\}/g, "∫_{$1}^{$2} "],
    [/\\int_([a-zA-Z0-9])\^([a-zA-Z0-9])/g, "∫_{$1}^{$2} "],
    [/\\int/g, "∫ "],
    [/\\sum_\{([^}]+)\}\^\{([^}]+)\}/g, "∑_{$1}^{$2} "],
    [/\\sum/g, "∑ "],
    [/\\prod_\{([^}]+)\}\^\{([^}]+)\}/g, "∏_{$1}^{$2} "],
    [/\\prod/g, "∏ "],
    [/\\operatorname\{([a-zA-Z0-9_]+)\}/g, "$1"],
    [/\\text\{([a-zA-Z0-9_ -]+)\}/g, "$1"],
    [/\\Big\[|\\big\[|\\left\[/g, "["],
    [/\\Big\]|\\big\]|\\right\]/g, "]"],
    [/\\Big\(|\\big\(|\\left\(/g, "("],
    [/\\Big\)|\\big\)|\\right\)/g, ")"],
    [/\\frac\{([^}]+)\}\{([^}]+)\}/g, "($1)/($2)"],
    [/\\sqrt\{([^}]+)\}/g, "√($1)"],
    [/\\Sigma/g, "Σ"],
    [/\\sigma/g, "σ"],
    [/\\lambda/g, "λ"],
    [/\\alpha/g, "α"],
    [/\\beta/g, "β"],
    [/\\gamma/g, "γ"],
    [/\\delta/g, "δ"],
    [/\\epsilon/g, "ε"],
    [/\\theta/g, "θ"],
    [/\\mu/g, "μ"],
    [/\\pi/g, "π"],
    [/\\tau/g, "τ"],
    [/\\omega/g, "ω"],
    [/\\Omega/g, "Ω"],
    [/\\Delta/g, "Δ"],
    [/\\nabla/g, "∇"],
    [/\\partial/g, "∂"],
    [/\\infty/g, "∞"],
    [/\\approx/g, "≈"],
    [/\\neq/g, "≠"],
    [/\\leq|\\le/g, "≤"],
    [/\\geq|\\ge/g, "≥"],
    [/\\times/g, "×"],
    [/\\cdot/g, "·"],
    [/\\pm/g, "±"],
    [/\\in/g, "∈"],
    [/\\notin/g, "∉"],
    [/\\subset/g, "⊂"],
    [/\\to|\\rightarrow/g, "→"],
    [/\\Leftarrow/g, "⇐"],
    [/\\Rightarrow/g, "⇒"],
    [/\\quad|\\qquad/g, "   "],
  ];

  for (const [pattern, rep] of replacements) {
    s = s.replace(pattern, rep);
  }

  // Subscript conversions
  const subMap: Record<string, string> = {
    "0": "₀", "1": "₁", "2": "₂", "3": "₃", "4": "₄",
    "5": "₅", "6": "₆", "7": "₇", "8": "₈", "9": "₉",
    "+": "₊", "-": "₋", "=": "₌", "(": "₍", ")": "₎",
    "a": "ₐ", "e": "ₑ", "o": "ₒ", "x": "ₓ", "i": "ᵢ",
    "j": "ⱼ", "k": "ₖ", "t": "ₜ", "n": "ₙ", "m": "ₘ",
  };
  s = s.replace(/_\{([0-9a-zA-Z])\}/g, (_, ch) => subMap[ch] || `_${ch}`);
  s = s.replace(/_([0-9a-zA-Z])/g, (_, ch) => subMap[ch] || `_${ch}`);

  // Superscript conversions
  const supMap: Record<string, string> = {
    "0": "⁰", "1": "¹", "2": "²", "3": "³", "4": "⁴",
    "5": "⁵", "6": "⁶", "7": "⁷", "8": "⁸", "9": "⁹",
    "+": "⁺", "-": "⁻", "=": "⁼", "(": "⁽", ")": "⁾",
    "T": "ᵀ", "n": "ⁿ", "i": "ⁱ",
  };
  s = s.replace(/\^\{([0-9a-zA-Z])\}/g, (_, ch) => supMap[ch] || `^${ch}`);
  s = s.replace(/\^([0-9a-zA-Z])/g, (_, ch) => supMap[ch] || `^${ch}`);

  return s;
}

export function MathBlock({ formula }: { formula: string }) {
  const [hasKatex, setHasKatex] = useState(
    typeof window !== "undefined" && Boolean(window.katex)
  );

  useEffect(() => {
    if (typeof window !== "undefined" && !window.katex) {
      const interval = setInterval(() => {
        if (window.katex) {
          setHasKatex(true);
          clearInterval(interval);
        }
      }, 100);
      return () => clearInterval(interval);
    }
  }, []);

  const renderedHtml = useMemo(() => {
    if (typeof window !== "undefined" && window.katex) {
      try {
        return window.katex.renderToString(formula.trim(), {
          displayMode: true,
          throwOnError: false,
        });
      } catch (e) {
        console.warn("KaTeX render error:", e);
      }
    }
    return null;
  }, [formula, hasKatex]);

  return (
    <div className="my-5 p-4 rounded-xl border border-indigo-500/30 bg-indigo-950/20 text-indigo-100 flex flex-col gap-2 shadow-lg select-text">
      <div className="flex items-center justify-between border-b border-indigo-500/20 pb-2 text-[11px] text-indigo-300 font-semibold uppercase tracking-wider select-none">
        <div className="flex items-center gap-1.5">
          <Sigma className="w-4 h-4 text-indigo-400" />
          <span>Mathematical Formulation</span>
        </div>
        <CopyButton text={formula} label="LaTeX" />
      </div>

      {renderedHtml ? (
        <div
          className="overflow-x-auto py-3 text-center text-indigo-100 text-sm sm:text-base leading-loose select-all"
          dangerouslySetInnerHTML={{ __html: renderedHtml }}
        />
      ) : (
        <div className="overflow-x-auto py-3 text-center font-mono text-sm sm:text-base tracking-wide text-indigo-200 select-all">
          {formatMathFallback(formula)}
        </div>
      )}
    </div>
  );
}

export function InlineMath({ formula }: { formula: string }) {
  const renderedHtml = useMemo(() => {
    if (typeof window !== "undefined" && window.katex) {
      try {
        return window.katex.renderToString(formula.trim(), {
          displayMode: false,
          throwOnError: false,
        });
      } catch (e) {
        // Fallback
      }
    }
    return null;
  }, [formula]);

  if (renderedHtml) {
    return (
      <span
        className="inline-block px-1 text-indigo-200 align-baseline select-all"
        dangerouslySetInnerHTML={{ __html: renderedHtml }}
      />
    );
  }

  return (
    <code className="bg-indigo-950/40 text-indigo-300 font-mono text-xs px-1.5 py-0.5 rounded border border-indigo-800/40">
      {formatMathFallback(formula)}
    </code>
  );
}

// ─── Inline Tags & Subscript/Superscript Parser ──────────────────────────────

function parseInlineTags(text: string, baseKey: string): React.ReactNode[] {
  // Matches:
  // 1. <sub>...</sub>
  // 2. <sup>...</sup>
  // 3. <u>...</u>
  // 4. <mark>...</mark>
  // 5. <br> or <br/>
  // 6. Inline math: $...$ or \(...\)
  // 7. Academic citation: [1] or [arXiv:...] or [Doc:...]
  const regex = /(<sub>.*?<\/sub>|<sup>.*?<\/sup>|<u>.*?<\/u>|<mark>.*?<\/mark>|<br\s*\/?>|\$(?:\\\$|[^\$\n])+\$|\\\((?:\\\)|[^\)\n])+\\\)|\[(?:\d+|arXiv:[^\]]+|Doc:[^\]]+)\])/gi;

  const parts = text.split(regex);
  if (parts.length === 1) return [text];

  return parts.map((part, idx) => {
    const k = `${baseKey}-${idx}`;
    if (!part) return null;

    // <sub>...</sub>
    const subMatch = /^<sub>(.*?)<\/sub>$/i.exec(part);
    if (subMatch) {
      return (
        <sub key={k} className="text-[0.75em] align-sub font-mono text-indigo-300 font-semibold px-0.5">
          {subMatch[1]}
        </sub>
      );
    }

    // <sup>...</sup>
    const supMatch = /^<sup>(.*?)<\/sup>$/i.exec(part);
    if (supMatch) {
      return (
        <sup key={k} className="text-[0.75em] align-super font-mono text-indigo-300 font-semibold px-0.5">
          {supMatch[1]}
        </sup>
      );
    }

    // <u>...</u>
    const uMatch = /^<u>(.*?)<\/u>$/i.exec(part);
    if (uMatch) {
      return (
        <u key={k} className="underline underline-offset-2 text-slate-200">
          {uMatch[1]}
        </u>
      );
    }

    // <mark>...</mark>
    const markMatch = /^<mark>(.*?)<\/mark>$/i.exec(part);
    if (markMatch) {
      return (
        <mark key={k} className="bg-amber-500/20 text-amber-200 px-1 py-0.5 rounded text-xs">
          {markMatch[1]}
        </mark>
      );
    }

    // <br>
    if (/^<br\s*\/?>$/i.test(part)) {
      return <br key={k} />;
    }

    // Inline math $...$
    const mathMatch = /^\$((?:\\\$|[^\$\n])+)\$$/.exec(part);
    if (mathMatch) {
      return <InlineMath key={k} formula={mathMatch[1]} />;
    }

    // Inline math \(...\)
    const parenMathMatch = /^\\\(((?:\\\)|[^\)\n])+)\\\)$/.exec(part);
    if (parenMathMatch) {
      return <InlineMath key={k} formula={parenMathMatch[1]} />;
    }

    // Academic Citation [1] or [Doc:...]
    const citeMatch = /^\[(\d+|arXiv:[^\]]+|Doc:[^\]]+)\]$/i.exec(part);
    if (citeMatch) {
      return (
        <span
          key={k}
          className="inline-flex items-center px-1.5 py-0.5 rounded text-[11px] font-mono font-medium bg-indigo-950/70 border border-indigo-800/60 text-indigo-300 hover:text-indigo-200 cursor-default select-all mx-0.5 shadow-sm"
        >
          [{citeMatch[1]}]
        </span>
      );
    }

    return part;
  });
}

export function renderFormattedText(children: React.ReactNode, keyPrefix = "fmt"): React.ReactNode {
  return React.Children.map(children, (child, idx) => {
    if (typeof child === "string") {
      return parseInlineTags(child, `${keyPrefix}-${idx}`);
    }
    if (React.isValidElement(child)) {
      const el = child as React.ReactElement<any>;
      if (el.props && el.props.children) {
        return React.cloneElement(
          el,
          { ...el.props, key: el.key || `${keyPrefix}-${idx}` },
          renderFormattedText(el.props.children, `${keyPrefix}-${idx}`)
        );
      }
    }
    return child;
  });
}

// ─── Code Block Component ───────────────────────────────────────────────────

export function CodeBlock({ language, value }: { language?: string; value: string }) {
  const cleanLang = (language || "").replace(/^language-/, "").toLowerCase();

  return (
    <div className="my-4 rounded-xl border border-slate-700/80 bg-slate-950 overflow-hidden shadow-lg select-text">
      <div className="flex items-center justify-between px-4 py-2 bg-slate-900 border-b border-slate-800 text-xs select-none">
        <div className="flex items-center gap-2 text-slate-300 font-mono text-[11px]">
          <Code className="w-3.5 h-3.5 text-indigo-400" />
          <span className="font-semibold uppercase tracking-wider text-indigo-300">
            {cleanLang || "CODE"}
          </span>
        </div>
        <CopyButton text={value} label="Copy code" />
      </div>
      <div className="p-4 overflow-x-auto text-xs sm:text-[13px] font-mono text-slate-200 leading-relaxed">
        <pre className="!bg-transparent !p-0 !m-0 font-mono whitespace-pre">{value}</pre>
      </div>
    </div>
  );
}

// ─── Academic Table Component ───────────────────────────────────────────────

export interface ParsedTable {
  headers: string[];
  alignments: ("left" | "center" | "right")[];
  rows: string[][];
  rawMarkdown: string;
}

export function parseMarkdownTable(tableMarkdown: string): ParsedTable | null {
  const lines = tableMarkdown
    .trim()
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter((l) => l.length > 0);

  if (lines.length < 2) return null;

  const splitCells = (line: string): string[] => {
    let raw = line.trim();
    if (raw.startsWith("|")) raw = raw.slice(1);
    if (raw.endsWith("|")) raw = raw.slice(0, -1);
    return raw.split("|").map((c) => c.trim());
  };

  const headers = splitCells(lines[0]);
  if (headers.length === 0) return null;

  const delimiterCells = splitCells(lines[1]);

  const alignments: ("left" | "center" | "right")[] = delimiterCells.map((cell) => {
    const trimmed = cell.replace(/\s+/g, "");
    if (trimmed.startsWith(":") && trimmed.endsWith(":")) return "center";
    if (trimmed.endsWith(":")) return "right";
    return "left";
  });

  const expectedCount = headers.length;
  const rows: string[][] = [];
  let currentCells: string[] = [];

  for (let r = 2; r < lines.length; r++) {
    const rawLine = lines[r];

    if (rawLine.includes("|")) {
      const cells = splitCells(rawLine);

      if (currentCells.length === 0) {
        currentCells = cells;
      } else if (currentCells.length < expectedCount) {
        // Append first cell of continuation line to incomplete cell
        currentCells[currentCells.length - 1] += `<br />${cells[0]}`;
        for (let c = 1; c < cells.length; c++) {
          currentCells.push(cells[c]);
        }
      } else {
        rows.push(currentCells.slice(0, expectedCount));
        currentCells = cells;
      }
    } else {
      // Intermediate line without pipes (continuation of incomplete cell)
      if (currentCells.length > 0) {
        currentCells[currentCells.length - 1] += `<br />${rawLine}`;
      }
    }

    // If currentCells contains one or more full rows (e.g. joined rows)
    while (currentCells.length >= expectedCount) {
      rows.push(currentCells.slice(0, expectedCount));
      currentCells = currentCells.slice(expectedCount);
    }
  }

  // Push any remaining incomplete row
  if (currentCells.length > 0) {
    while (currentCells.length < expectedCount) currentCells.push("");
    rows.push(currentCells.slice(0, expectedCount));
  }

  return { headers, alignments, rows, rawMarkdown: tableMarkdown };
}

export function AcademicTable({ tableData }: { tableData: ParsedTable }) {
  const { headers, alignments, rows, rawMarkdown } = tableData;

  const alignClass = (align: "left" | "center" | "right") => {
    if (align === "center") return "text-center";
    if (align === "right") return "text-right";
    return "text-left";
  };

  return (
    <div className="my-5 w-full rounded-xl border border-slate-700/80 bg-slate-950/60 overflow-hidden shadow-xl select-text">
      {/* Table Action Bar */}
      <div className="flex items-center justify-between px-4 py-2.5 bg-slate-900 border-b border-slate-800 text-xs select-none">
        <div className="flex items-center gap-2 text-indigo-300 font-semibold text-[11px] uppercase tracking-wider">
          <TableIcon className="w-3.5 h-3.5 text-indigo-400" />
          <span>Structured Comparison & Evaluation Matrix</span>
        </div>
        <CopyButton text={rawMarkdown} label="Copy table" />
      </div>

      {/* Responsive Horizontal Scroll Table */}
      <div className="overflow-x-auto w-full scrollbar-thin scrollbar-thumb-slate-700">
        <table className="w-full text-left text-sm border-collapse min-w-[540px]">
          <thead>
            <tr className="bg-slate-800/90 border-b border-slate-700">
              {headers.map((header, idx) => (
                <th
                  key={idx}
                  className={clsx(
                    "px-4 py-3 font-semibold text-xs uppercase tracking-wider text-indigo-200 border-r border-slate-700/50 last:border-r-0 whitespace-nowrap",
                    alignClass(alignments[idx] || "left")
                  )}
                >
                  <ReactMarkdown
                    components={{
                      p: ({ children }) => <span>{renderFormattedText(children)}</span>,
                      strong: ({ children }) => (
                        <span className="font-bold text-indigo-100">{renderFormattedText(children)}</span>
                      ),
                      code: ({ children }) => (
                        <code className="bg-slate-800 px-1.5 py-0.5 rounded text-[11px] font-mono text-indigo-300 border border-slate-700">
                          {children}
                        </code>
                      ),
                    }}
                  >
                    {header}
                  </ReactMarkdown>
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/80">
            {rows.map((row, rowIdx) => (
              <tr
                key={rowIdx}
                className="even:bg-slate-900/40 hover:bg-indigo-950/20 transition-colors"
              >
                {row.map((cell, cellIdx) => (
                  <td
                    key={cellIdx}
                    className={clsx(
                      "px-4 py-3 text-slate-200 text-xs sm:text-sm leading-relaxed border-r border-slate-800/50 last:border-r-0 align-top",
                      alignClass(alignments[cellIdx] || "left")
                    )}
                  >
                    <ReactMarkdown
                      components={{
                        p: ({ children }) => <span>{renderFormattedText(children)}</span>,
                        strong: ({ children }) => (
                          <strong className="font-semibold text-slate-100">{renderFormattedText(children)}</strong>
                        ),
                        em: ({ children }) => (
                          <em className="italic text-slate-300">{renderFormattedText(children)}</em>
                        ),
                        code: ({ children }) => (
                          <code className="bg-slate-800/80 px-1.5 py-0.5 rounded text-[11px] font-mono text-indigo-300 border border-slate-700/50">
                            {children}
                          </code>
                        ),
                        a: ({ href, children }) => (
                          <a
                            href={href}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="text-indigo-400 hover:text-indigo-300 underline underline-offset-2"
                          >
                            {renderFormattedText(children)}
                          </a>
                        ),
                      }}
                    >
                      {cell}
                    </ReactMarkdown>
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

// ─── Callout / Alert Component ───────────────────────────────────────────────

function AlertCallout({
  type,
  children,
}: {
  type: "note" | "tip" | "important" | "warning" | "caution";
  children: React.ReactNode;
}) {
  const configs = {
    note: {
      border: "border-blue-500/40",
      bg: "bg-blue-950/20",
      text: "text-blue-300",
      title: "NOTE",
      icon: <Info className="w-4 h-4 text-blue-400" />,
    },
    tip: {
      border: "border-emerald-500/40",
      bg: "bg-emerald-950/20",
      text: "text-emerald-300",
      title: "PRO TIP",
      icon: <Lightbulb className="w-4 h-4 text-emerald-400" />,
    },
    important: {
      border: "border-indigo-500/40",
      bg: "bg-indigo-950/20",
      text: "text-indigo-300",
      title: "IMPORTANT",
      icon: <AlertCircle className="w-4 h-4 text-indigo-400" />,
    },
    warning: {
      border: "border-amber-500/40",
      bg: "bg-amber-950/20",
      text: "text-amber-300",
      title: "WARNING",
      icon: <AlertTriangle className="w-4 h-4 text-amber-400" />,
    },
    caution: {
      border: "border-rose-500/40",
      bg: "bg-rose-950/20",
      text: "text-rose-300",
      title: "CAUTION",
      icon: <AlertCircle className="w-4 h-4 text-rose-400" />,
    },
  };

  const config = configs[type] || configs.note;

  return (
    <div
      className={clsx(
        "my-4 p-4 rounded-xl border flex flex-col gap-1.5 shadow-sm select-text",
        config.border,
        config.bg
      )}
    >
      <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider select-none">
        {config.icon}
        <span className={config.text}>{config.title}</span>
      </div>
      <div className="text-sm leading-relaxed text-slate-200">
        {renderFormattedText(children)}
      </div>
    </div>
  );
}

// ─── Preprocessing & Content Segmenter ──────────────────────────────────────

export function preprocessModelOutput(raw: string): string {
  if (!raw) return "";

  let text = raw;

  // 1. Protect <br> tags inside table rows so they don't break table cells into multiple lines
  const lines = text.split(/\r?\n/);
  const processedLines = lines.map((line) => {
    if (line.includes("|") && /<br\s*\/?>/i.test(line)) {
      let l = line.replace(/\|\s*<br\s*\/?>\s*\|/gi, "|\n|");
      l = l.replace(/<br\s*\/?>\s*\|/gi, "\n|");
      l = l.replace(/\|\s*<br\s*\/?>/gi, "|\n");
      l = l.replace(/<br\s*\/?>/gi, " __CELL_BR__ ");
      return l;
    }
    return line;
  });
  text = processedLines.join("\n");

  // 2. Normalize line breaks outside table cells: <br>, <br/>, <br />
  text = text.replace(/<br\s*\/?>/gi, "\n");
  text = text.replace(/<\/p>/gi, "\n\n");
  text = text.replace(/<p>/gi, "");

  // 3. Restore protected table cell breaks
  text = text.replace(/__CELL_BR__/g, "<br />");

  // 4. Normalize block math ($$...$$ and \[...\]) to guarantee clean line isolation
  text = text.replace(/([^\n])\s*\$\$(.+?)\$\$/g, "$1\n\n\$\$$2\$\$");
  text = text.replace(/\$\$(.+?)\$\$\s*([^\n])/g, "\$\$$1\$\$\n\n$2");
  text = text.replace(/\\\[([\s\S]*?)\\\]/g, "\n\n\$\$$1\$\$\n\n");

  // 5. Normalize bullet characters (•, ‣, ⁃, ◦, ▪, ▫) into standard markdown list items
  // (avoid altering lines that belong to tables)
  text = text.replace(/(^|\n)(?![^|\n]*\|)[ \t]*[•‣⁃◦▪▫][ \t]*/g, "$1- ");

  // 6. Normalize common HTML bold & italic tags to markdown
  text = text.replace(/<(b|strong)>(.*?)<\/\1>/gi, "**$2**");
  text = text.replace(/<(i|em)>(.*?)<\/\1>/gi, "*$2*");

  return text;
}

interface ContentSegment {
  type: "markdown" | "table" | "math";
  content: string;
  tableData?: ParsedTable;
}

function segmentContent(raw: string): ContentSegment[] {
  const normalized = preprocessModelOutput(raw);
  const lines = normalized.split(/\r?\n/);
  const segments: ContentSegment[] = [];
  let currentMarkdownLines: string[] = [];
  let i = 0;

  const flushMarkdown = () => {
    if (currentMarkdownLines.length > 0) {
      const text = currentMarkdownLines.join("\n");
      if (text.trim()) {
        segments.push({ type: "markdown", content: text });
      }
      currentMarkdownLines = [];
    }
  };

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();

    // 1. Math block detection ($$ ... $$)
    if (trimmed.startsWith("$$")) {
      flushMarkdown();
      if (trimmed.length > 2 && trimmed.slice(2).includes("$$")) {
        const formula = trimmed.replace(/^\$\$/g, "").replace(/\$\$$/g, "").trim();
        segments.push({ type: "math", content: formula });
        i++;
        continue;
      }

      const mathLines: string[] = [trimmed.replace(/^\$\$/g, "")];
      i++;
      while (i < lines.length && !lines[i].trim().endsWith("$$")) {
        mathLines.push(lines[i]);
        i++;
      }
      if (i < lines.length) {
        mathLines.push(lines[i].trim().replace(/\$\$$/g, ""));
        i++;
      }
      const fullMath = mathLines.join("\n").trim();
      segments.push({ type: "math", content: fullMath });
      continue;
    }

    // 2. Fenced code block (preserve inside markdown stream)
    if (trimmed.startsWith("```")) {
      currentMarkdownLines.push(line);
      i++;
      while (i < lines.length && !lines[i].trim().startsWith("```")) {
        currentMarkdownLines.push(lines[i]);
        i++;
      }
      if (i < lines.length) {
        currentMarkdownLines.push(lines[i]);
        i++;
      }
      continue;
    }

    // 3. Table detection: header row has pipes, followed by delimiter row
    const nextLine = i + 1 < lines.length ? lines[i + 1].trim() : "";
    const isDelimiterRow =
      nextLine.includes("|") &&
      /^\|?\s*:?-+:?\s*(\|:?-+:?\s*)+\|?$/.test(nextLine);
    const isHeaderLine = trimmed.includes("|") && isDelimiterRow;

    if (isHeaderLine && isDelimiterRow) {
      flushMarkdown();
      const tableLines: string[] = [lines[i], lines[i + 1]];
      i += 2;

      while (i < lines.length) {
        const cur = lines[i].trim();

        // Stop if a new markdown block begins
        if (
          cur.startsWith("#") ||
          cur.startsWith("```") ||
          cur.startsWith("$$") ||
          cur.startsWith(">") ||
          /^---+$/.test(cur)
        ) {
          break;
        }

        // Empty line handling
        if (cur === "") {
          const peek = i + 1 < lines.length ? lines[i + 1].trim() : "";
          if (!peek.includes("|")) {
            break;
          }
          i++;
          continue;
        }

        if (cur.includes("|")) {
          tableLines.push(lines[i]);
          i++;
        } else {
          // Intermediate line without pipes (part of an unfinished cell)
          if (tableLines.length > 2) {
            tableLines.push(lines[i]);
            i++;
          } else {
            break;
          }
        }
      }

      const rawTableStr = tableLines.join("\n");
      const parsed = parseMarkdownTable(rawTableStr);
      if (parsed) {
        segments.push({ type: "table", content: rawTableStr, tableData: parsed });
      } else {
        segments.push({ type: "markdown", content: rawTableStr });
      }
      continue;
    }

    // Normal markdown line
    currentMarkdownLines.push(line);
    i++;
  }

  flushMarkdown();
  return segments;
}

// ─── Primary Formatted Message Content Component ─────────────────────────────

export default function FormattedMessageContent({
  content,
  isStreaming = false,
}: {
  content: string;
  isStreaming?: boolean;
}) {
  const segments = useMemo(() => segmentContent(content), [content]);

  return (
    <div className="w-full space-y-3 font-sans text-slate-200 select-text">
      {segments.map((segment, index) => {
        if (segment.type === "table" && segment.tableData) {
          return <AcademicTable key={index} tableData={segment.tableData} />;
        }

        if (segment.type === "math") {
          return <MathBlock key={index} formula={segment.content} />;
        }

        return (
          <ReactMarkdown
            key={index}
            components={{
              h1: ({ children }) => (
                <h1 className="text-xl sm:text-2xl font-bold text-slate-100 mt-6 mb-3 pb-2 border-b border-slate-800 flex items-center gap-2">
                  {renderFormattedText(children)}
                </h1>
              ),
              h2: ({ children }) => (
                <h2 className="text-lg sm:text-xl font-bold text-indigo-300 mt-6 mb-2.5 pb-1 border-b border-slate-800/60 flex items-center gap-2">
                  {renderFormattedText(children)}
                </h2>
              ),
              h3: ({ children }) => (
                <h3 className="text-base sm:text-lg font-semibold text-slate-100 mt-5 mb-2">
                  {renderFormattedText(children)}
                </h3>
              ),
              h4: ({ children }) => (
                <h4 className="text-sm font-semibold text-slate-200 mt-4 mb-1.5">
                  {renderFormattedText(children)}
                </h4>
              ),
              p: ({ children }) => (
                <p className="my-2.5 leading-relaxed text-slate-300 text-sm sm:text-[14px]">
                  {renderFormattedText(children)}
                </p>
              ),
              ul: ({ children }) => (
                <ul className="list-disc pl-5 my-3 space-y-1.5 text-slate-300 text-sm marker:text-indigo-400">
                  {children}
                </ul>
              ),
              ol: ({ children }) => (
                <ol className="list-decimal pl-5 my-3 space-y-1.5 text-slate-300 text-sm marker:text-indigo-400 font-medium">
                  {children}
                </ol>
              ),
              li: ({ children }) => (
                <li className="leading-relaxed pl-0.5">
                  {renderFormattedText(children)}
                </li>
              ),
              blockquote: ({ children }) => {
                const childString = React.Children.toArray(children)
                  .map((child: any) =>
                    typeof child === "string" ? child : child?.props?.children || ""
                  )
                  .join("");

                if (childString.includes("[!NOTE]")) {
                  return <AlertCallout type="note">{children}</AlertCallout>;
                }
                if (childString.includes("[!TIP]")) {
                  return <AlertCallout type="tip">{children}</AlertCallout>;
                }
                if (childString.includes("[!IMPORTANT]")) {
                  return <AlertCallout type="important">{children}</AlertCallout>;
                }
                if (childString.includes("[!WARNING]")) {
                  return <AlertCallout type="warning">{children}</AlertCallout>;
                }
                if (childString.includes("[!CAUTION]")) {
                  return <AlertCallout type="caution">{children}</AlertCallout>;
                }

                return (
                  <blockquote className="border-l-4 border-indigo-500 bg-indigo-950/20 px-4 py-3 my-3.5 rounded-r-xl text-slate-300 italic text-sm">
                    {renderFormattedText(children)}
                  </blockquote>
                );
              },
              hr: () => <hr className="my-6 border-slate-800" />,
              strong: ({ children }) => (
                <strong className="font-semibold text-slate-100">{renderFormattedText(children)}</strong>
              ),
              em: ({ children }) => (
                <em className="italic text-slate-300">{renderFormattedText(children)}</em>
              ),
              a: ({ href, children }) => (
                <a
                  href={href}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 text-indigo-400 hover:text-indigo-300 underline underline-offset-2 transition-colors font-medium"
                >
                  <span>{renderFormattedText(children)}</span>
                  <ExternalLink className="w-3 h-3 inline-block opacity-70" />
                </a>
              ),
              code: ({ inline, className, children }: any) => {
                const match = /language-(\w+)/.exec(className || "");
                const str = String(children);
                const isMultiline = str.includes("\n");
                if (inline || (!match && !isMultiline)) {
                  return (
                    <code className="bg-slate-800/80 text-indigo-300 font-mono text-xs px-1.5 py-0.5 rounded border border-slate-700/60">
                      {children}
                    </code>
                  );
                }
                return (
                  <CodeBlock
                    language={match ? match[1] : className}
                    value={str.replace(/\n$/, "")}
                  />
                );
              },
              table: ({ children }) => (
                <div className="overflow-x-auto my-4 rounded-xl border border-slate-700/80 shadow-md">
                  <table className="w-full text-left text-sm text-slate-200 border-collapse min-w-[500px]">
                    {children}
                  </table>
                </div>
              ),
              thead: ({ children }) => (
                <thead className="bg-slate-800/90 text-xs uppercase font-semibold text-indigo-300 border-b border-slate-700">
                  {children}
                </thead>
              ),
              tbody: ({ children }) => (
                <tbody className="divide-y divide-slate-800">{children}</tbody>
              ),
              tr: ({ children }) => (
                <tr className="hover:bg-slate-800/40 transition-colors even:bg-slate-900/40">
                  {children}
                </tr>
              ),
              th: ({ children }) => <th className="px-4 py-3 font-semibold">{renderFormattedText(children)}</th>,
              td: ({ children }) => <td className="px-4 py-3 leading-relaxed">{renderFormattedText(children)}</td>,
            }}
          >
            {segment.content}
          </ReactMarkdown>
        );
      })}

      {isStreaming && (
        <span className="inline-block w-2 h-4 bg-indigo-400 ml-1 animate-pulse align-middle" />
      )}
    </div>
  );
}
