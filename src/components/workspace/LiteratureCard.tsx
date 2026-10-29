import { useState } from "react";
import {
  Copy,
  Check,
  ExternalLink,
  ChevronDown,
  ChevronUp,
  Trash2,
} from "lucide-react";
import { motion, AnimatePresence } from "framer-motion";
import { clsx } from "clsx";
import type { LiteratureReference } from "../../types";
import { toast } from "../ui/Toast";

interface LiteratureCardProps {
  paper: LiteratureReference;
  className?: string;
  onDelete?: (id: string) => void;
  onRequestDelete?: (paper: LiteratureReference) => void;
}

export default function LiteratureCard({ paper, className, onDelete, onRequestDelete }: LiteratureCardProps) {
  const [copied, setCopied] = useState(false);
  const [isExpanded, setIsExpanded] = useState(false);

  const authorsString = Array.isArray(paper.authors) && paper.authors.length > 0
    ? paper.authors.join(", ")
    : "Unknown Authors";

  const yearDisplay = paper.year || paper.published_year || "N/A";
  const abstractText = (paper.abstract || "").trim();
  const shouldTruncate = abstractText.length > 220;

  const citeKey = paper.citation_key || paper.citationKey || "";
  const score = paper.relevance_score ?? paper.relevanceScore ?? null;
  const category = paper.category || null;
  const venue = paper.venue || null;

  const handleCopyBibtex = async () => {
    const bib = paper.bibtex || `@article{ref_${paper.id},\n  title={${paper.title}},\n  author={${authorsString}},\n  year={${yearDisplay}}\n}`;
    try {
      await navigator.clipboard.writeText(bib);
      setCopied(true);
      toast.success("BibTeX citation copied to clipboard");
      setTimeout(() => setCopied(false), 2200);
    } catch {
      toast.error("Failed to copy to clipboard");
    }
  };

  const handleOpenUrl = (url: string) => {
    try {
      window.open(url, "_blank", "noopener,noreferrer");
    } catch {
      // Fallback
      window.location.href = url;
    }
  };

  const handleDelete = (e: React.MouseEvent) => {
    e.stopPropagation();
    if (onRequestDelete) {
      onRequestDelete(paper);
      return;
    }
    if (onDelete) {
      onDelete(paper.id);
    }
  };

  return (
    <motion.div
      layout
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, scale: 0.97 }}
      className={clsx(
        "group relative p-3.5 rounded-xl bg-slate-800/70 border border-slate-700/60 hover:border-slate-600 transition-all shadow-sm",
        className
      )}
    >
      {/* ── Header: Title & Badges ────────────────────────────────────────── */}
      <div className="flex items-start justify-between gap-2 mb-1.5">
        <h4 className="text-xs font-semibold text-slate-100 leading-snug flex-1 select-text">
          {paper.title}
        </h4>
        <div className="flex items-center gap-1.5 flex-shrink-0 flex-wrap justify-end">
          {category && (
            <span
              className={clsx(
                "px-1.5 py-0.5 rounded text-[9px] font-bold uppercase tracking-wider",
                category === "baseline"
                  ? "bg-emerald-500/15 text-emerald-300 border border-emerald-500/30"
                  : "bg-indigo-500/15 text-indigo-300 border border-indigo-500/30"
              )}
            >
              {category}
            </span>
          )}
          <span
            className={clsx(
              "px-1.5 py-0.5 rounded text-[9px] font-bold uppercase tracking-wider",
              paper.source === "arxiv"
                ? "bg-rose-500/15 text-rose-300 border border-rose-500/30"
                : paper.source === "semantic_scholar"
                ? "bg-sky-500/15 text-sky-300 border border-sky-500/30"
                : "bg-slate-700/60 text-slate-300 border border-slate-600/40"
            )}
          >
            {paper.source === "semantic_scholar" ? "S2" : paper.source || "Academic"}
          </span>
          {yearDisplay !== "N/A" && (
            <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-indigo-500/15 text-indigo-300 border border-indigo-500/25">
              {yearDisplay}
            </span>
          )}
        </div>
      </div>

      {/* ── Citation Key Token & Relevance Score ─────────────────────────── */}
      <div className="flex items-center gap-2 mb-1.5 flex-wrap">
        {citeKey && (
          <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-mono bg-slate-900 border border-slate-700 text-indigo-300">
            [@{citeKey}]
          </span>
        )}
        {score !== null && score > 0 && (
          <span className="text-[10px] font-medium text-emerald-400">
            {(score * 100).toFixed(0)}% match
          </span>
        )}
        {venue && (
          <span className="text-[10px] text-slate-400 truncate max-w-[140px]" title={venue}>
            {venue}
          </span>
        )}
      </div>

      {/* ── Authors ──────────────────────────────────────────────────────── */}
      <p className="text-[11px] text-slate-400 font-medium mb-2 line-clamp-1 select-text">
        {authorsString}
      </p>

      {/* ── Abstract Snippet ─────────────────────────────────────────────── */}
      {abstractText && (
        <div className="mb-3">
          <p
            className={clsx(
              "text-xs text-slate-300/90 leading-relaxed select-text transition-all",
              !isExpanded && shouldTruncate && "line-clamp-3"
            )}
          >
            {abstractText}
          </p>
          {shouldTruncate && (
            <button
              onClick={() => setIsExpanded((prev) => !prev)}
              className="mt-1 flex items-center gap-1 text-[10px] font-semibold text-indigo-400 hover:text-indigo-300 transition-colors"
            >
              {isExpanded ? (
                <>
                  <ChevronUp className="w-3 h-3" /> Show less
                </>
              ) : (
                <>
                  <ChevronDown className="w-3 h-3" /> Read full abstract
                </>
              )}
            </button>
          )}
        </div>
      )}

      {/* ── DOI / External Link & Actions Toolbar ──────────────────────────── */}
      <div className="flex items-center justify-between gap-2 pt-2 border-t border-slate-750/70">
        <div className="flex items-center gap-2 min-w-0 flex-1">
          {paper.url ? (
            <button
              onClick={() => handleOpenUrl(paper.url!)}
              className="inline-flex items-center gap-1 text-[11px] text-slate-400 hover:text-slate-200 transition-colors truncate max-w-[140px]"
              title={paper.url}
            >
              <ExternalLink className="w-3 h-3 text-slate-500 flex-shrink-0" />
              <span className="truncate">View Source</span>
            </button>
          ) : (
            <span className="text-[10px] text-slate-600 italic">No external URL</span>
          )}

          {paper.doi && (
            <span className="text-[10px] text-slate-500 truncate hidden sm:inline" title={paper.doi}>
              DOI: {paper.doi}
            </span>
          )}
        </div>

        {/* Copy BibTeX Button */}
        <button
          id={`copy-bibtex-${paper.id}`}
          onClick={handleCopyBibtex}
          className={clsx(
            "flex-shrink-0 flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-semibold transition-all border shadow-sm",
            copied
              ? "bg-emerald-600/20 border-emerald-500/40 text-emerald-300"
              : "bg-indigo-600/15 border-indigo-500/30 text-indigo-300 hover:bg-indigo-600/25 hover:border-indigo-500/50 hover:text-indigo-200"
          )}
          title="Copy formatted BibTeX citation"
        >
          <AnimatePresence mode="wait">
            {copied ? (
              <motion.span
                key="check"
                initial={{ scale: 0.7, opacity: 0 }}
                animate={{ scale: 1, opacity: 1 }}
                exit={{ scale: 0.7, opacity: 0 }}
                className="flex items-center gap-1 text-[11px]"
              >
                <Check className="w-3 h-3 text-emerald-400" />
                <span>Copied!</span>
              </motion.span>
            ) : (
              <motion.span
                key="copy"
                initial={{ scale: 0.7, opacity: 0 }}
                animate={{ scale: 1, opacity: 1 }}
                exit={{ scale: 0.7, opacity: 0 }}
                className="flex items-center gap-1 text-[11px]"
              >
                <Copy className="w-3 h-3 text-indigo-400" />
                <span>Copy BibTeX</span>
              </motion.span>
            )}
          </AnimatePresence>
        </button>

        {/* Individual Delete Button */}
        {(onDelete || onRequestDelete) && (
          <button
            id={`delete-ref-${paper.id}`}
            onClick={handleDelete}
            title="Remove from saved literature"
            className="p-1.5 rounded-lg transition-colors flex-shrink-0 text-slate-500 hover:text-red-400 hover:bg-red-500/10"
          >
            <Trash2 className="w-3.5 h-3.5" />
          </button>
        )}
      </div>
    </motion.div>
  );
}
