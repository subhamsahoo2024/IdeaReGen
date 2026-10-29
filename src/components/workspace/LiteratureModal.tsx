import { useState, useMemo, useEffect } from "react";
import {
  BookOpen,
  Search,
  RefreshCw,
  Copy,
  Check,
  Sparkles,
  Trash2,
  AlertTriangle,
  Loader2,
  X,
} from "lucide-react";
import { motion, AnimatePresence } from "framer-motion";
import { clsx } from "clsx";
import Modal from "../ui/Modal";
import LiteratureCard from "./LiteratureCard";
import type { LiteratureReference } from "../../types";
import { toast } from "../ui/Toast";

interface LiteratureModalProps {
  open: boolean;
  onClose: () => void;
  literature: LiteratureReference[];
  isLoading: boolean;
  onRefresh: () => void;
  onSearchDb?: (query: string) => Promise<void>;
  onDeletePaper?: (paperId: string) => Promise<void> | void;
  onClearAll?: () => Promise<void> | void;
  projectName?: string;
}

export default function LiteratureModal({
  open,
  onClose,
  literature,
  isLoading,
  onRefresh,
  onSearchDb,
  onDeletePaper,
  onClearAll,
  projectName,
}: LiteratureModalProps) {
  const [filterQuery, setFilterQuery] = useState("");
  const [dbSearchQuery, setDbSearchQuery] = useState("");
  const [isSearchingDb, setIsSearchingDb] = useState(false);
  const [copiedAll, setCopiedAll] = useState(false);

  // In-app confirmation states
  const [paperToDelete, setPaperToDelete] = useState<LiteratureReference | null>(null);
  const [showClearConfirm, setShowClearConfirm] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);

  // Catch Escape key to dismiss confirmation modals first without closing LiteratureModal
  useEffect(() => {
    if (!paperToDelete && !showClearConfirm) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        e.preventDefault();
        if (!isDeleting) {
          setPaperToDelete(null);
          setShowClearConfirm(false);
        }
      }
    };
    window.addEventListener("keydown", handleKeyDown, true);
    return () => window.removeEventListener("keydown", handleKeyDown, true);
  }, [paperToDelete, showClearConfirm, isDeleting]);

  // Reset confirmation dialogs when main modal closes
  useEffect(() => {
    if (!open) {
      setPaperToDelete(null);
      setShowClearConfirm(false);
      setIsDeleting(false);
    }
  }, [open]);

  // Filter papers locally by title, author, or abstract
  const filteredPapers = useMemo(() => {
    const q = filterQuery.trim().toLowerCase();
    if (!q) return literature;
    return literature.filter((p) => {
      const matchTitle = (p.title || "").toLowerCase().includes(q);
      const matchAbstract = (p.abstract || "").toLowerCase().includes(q);
      const matchAuthors = (p.authors || []).some((a) => a.toLowerCase().includes(q));
      const matchYear = String(p.year || "").includes(q);
      return matchTitle || matchAbstract || matchAuthors || matchYear;
    });
  }, [literature, filterQuery]);

  const handleCopyAllBibtex = async () => {
    if (literature.length === 0) return;
    const allBib = literature
      .map((p) => p.bibtex || `@article{ref_${p.id},\n  title={${p.title}},\n  year={${p.year || "nodate"}}\n}`)
      .join("\n\n");

    try {
      await navigator.clipboard.writeText(allBib);
      setCopiedAll(true);
      toast.success(`Copied BibTeX for all ${literature.length} references`);
      setTimeout(() => setCopiedAll(false), 2200);
    } catch {
      toast.error("Failed to copy BibTeX to clipboard");
    }
  };

  const handleTriggerDbSearch = async () => {
    const q = dbSearchQuery.trim();
    if (!q || !onSearchDb) return;
    setIsSearchingDb(true);
    try {
      await onSearchDb(q);
      setDbSearchQuery("");
      toast.success("Literature search complete! Updated references.");
    } catch (err: any) {
      toast.error(`Search failed: ${err.message || err}`);
    } finally {
      setIsSearchingDb(false);
    }
  };

  const handleConfirmDeletePaper = async () => {
    if (!onDeletePaper || !paperToDelete || isDeleting) return;
    try {
      setIsDeleting(true);
      await onDeletePaper(paperToDelete.id);
      setPaperToDelete(null);
    } catch (err: any) {
      toast.error(`Delete failed: ${err.message || err}`);
    } finally {
      setIsDeleting(false);
    }
  };

  const handleConfirmClearAll = async () => {
    if (!onClearAll || isDeleting) return;
    try {
      setIsDeleting(true);
      await onClearAll();
      setShowClearConfirm(false);
    } catch (err: any) {
      toast.error(`Clear failed: ${err.message || err}`);
    } finally {
      setIsDeleting(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Literature & References"
      maxWidth="max-w-4xl"
    >
      <div className="flex flex-col h-[70vh] -mx-4 -mb-4 px-4 pb-4">
        {/* ── Subtitle / Info Bar ─────────────────────────────────────────── */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-slate-800 flex-shrink-0">
          <div>
            <p className="text-xs text-slate-400">
              Verified peer-reviewed papers discovered from arXiv & Semantic Scholar.
              {projectName && <span className="text-slate-300 font-medium"> ({projectName})</span>}
            </p>
          </div>

          <div className="flex items-center gap-2">
            {/* Copy All BibTeX */}
            <button
              id="copy-all-bibtex-btn"
              onClick={handleCopyAllBibtex}
              disabled={literature.length === 0}
              className={clsx(
                "flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold border transition-all",
                literature.length === 0 && "opacity-40 cursor-not-allowed border-slate-800 text-slate-600",
                literature.length > 0 && (
                  copiedAll
                    ? "bg-emerald-600/20 border-emerald-500/40 text-emerald-300"
                    : "bg-slate-800 border-slate-700 text-slate-200 hover:border-slate-600 hover:bg-slate-750"
                )
              )}
              title="Copy consolidated BibTeX file content"
            >
              {copiedAll ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5 text-indigo-400" />}
              <span>{copiedAll ? "All Copied!" : "Copy All BibTeX (.bib)"}</span>
            </button>

            {/* Clear All References - Opens in-app confirmation modal */}
            {onClearAll && literature.length > 0 && (
              <button
                id="modal-clear-all-lit-btn"
                type="button"
                onClick={() => setShowClearConfirm(true)}
                className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold border border-red-500/30 text-red-400 bg-red-500/10 hover:bg-red-500/20 transition-all cursor-pointer"
                title="Remove all saved references completely"
              >
                <Trash2 className="w-3.5 h-3.5" />
                <span>Clear All</span>
              </button>
            )}

            {/* Refresh */}
            <button
              onClick={onRefresh}
              disabled={isLoading}
              className="p-1.5 rounded-lg bg-slate-800 border border-slate-700 text-slate-400 hover:text-slate-200 hover:bg-slate-750 transition-colors"
              title="Refresh Literature"
            >
              <RefreshCw className={clsx("w-3.5 h-3.5", isLoading && "animate-spin text-indigo-400")} />
            </button>
          </div>
        </div>

        {/* ── Filter / Query Bar ──────────────────────────────────────────── */}
        <div className="flex flex-col sm:flex-row items-center gap-2 py-3 flex-shrink-0">
          <div className="relative flex-1 w-full">
            <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={filterQuery}
              onChange={(e) => setFilterQuery(e.target.value)}
              placeholder={`Filter ${literature.length} saved papers by title, author, or keyword…`}
              className="w-full bg-slate-850 border border-slate-700/80 rounded-xl pl-9 pr-3 py-1.5 text-xs text-slate-200 placeholder-slate-500 focus:outline-none focus:border-indigo-500/80 transition-colors"
            />
          </div>

          {/* On-demand DB search input */}
          {onSearchDb && (
            <div className="flex items-center gap-1.5 w-full sm:w-auto">
              <input
                type="text"
                value={dbSearchQuery}
                onChange={(e) => setDbSearchQuery(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && handleTriggerDbSearch()}
                placeholder="Query arXiv / S2 on-demand…"
                className="bg-slate-850 border border-slate-700/80 rounded-xl px-3 py-1.5 text-xs text-slate-200 placeholder-slate-500 focus:outline-none focus:border-indigo-500/80 w-full sm:w-56"
              />
              <button
                onClick={handleTriggerDbSearch}
                disabled={isSearchingDb || !dbSearchQuery.trim()}
                className="flex items-center gap-1 px-3 py-1.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold disabled:opacity-40 disabled:cursor-not-allowed transition-colors flex-shrink-0"
              >
                {isSearchingDb ? (
                  <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <Sparkles className="w-3.5 h-3.5 text-amber-300" />
                )}
                <span>Search</span>
              </button>
            </div>
          )}
        </div>

        {/* ── Papers List ─────────────────────────────────────────────────── */}
        <div className="flex-1 min-h-0 overflow-y-auto pr-1 space-y-3">
          {filteredPapers.length === 0 ? (
            <div className="flex flex-col items-center justify-center h-full text-center py-12 px-4">
              <div className="w-12 h-12 rounded-2xl bg-slate-800 border border-slate-700 flex items-center justify-center mb-3">
                <BookOpen className="w-6 h-6 text-slate-600" />
              </div>
              <p className="text-slate-300 font-semibold text-sm">
                {filterQuery ? "No matching references found" : "No literature cached yet"}
              </p>
              <p className="text-slate-500 text-xs mt-1 max-w-sm">
                {filterQuery
                  ? "Try clearing your search query to see all papers."
                  : "Ask the AI copilot in the consultation chat to 'find related academic papers', or run an on-demand search above."}
              </p>
            </div>
          ) : (
            <AnimatePresence>
              {filteredPapers.map((paper) => (
                <LiteratureCard
                  key={paper.id}
                  paper={paper}
                  onRequestDelete={(p) => setPaperToDelete(p)}
                  onDelete={(id) => {
                    const p = literature.find((item) => item.id === id);
                    if (p) setPaperToDelete(p);
                  }}
                />
              ))}
            </AnimatePresence>
          )}
        </div>
      </div>

      {/* ── In-App Confirmation Modal: Delete Single Reference ──────────────── */}
      <AnimatePresence>
        {paperToDelete && (
          <div className="fixed inset-0 z-[60] flex items-center justify-center p-4">
            <motion.div
              key="delete-single-backdrop"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.15 }}
              onClick={() => !isDeleting && setPaperToDelete(null)}
              className="fixed inset-0 bg-black/75 backdrop-blur-sm"
            />
            <motion.div
              key="delete-single-panel"
              initial={{ opacity: 0, scale: 0.94, y: 10 }}
              animate={{ opacity: 1, scale: 1, y: 0 }}
              exit={{ opacity: 0, scale: 0.94, y: 10 }}
              transition={{ duration: 0.2, ease: "easeOut" }}
              className="relative z-10 w-full max-w-md bg-slate-900 border border-slate-700/80 rounded-2xl shadow-2xl shadow-black/80 p-5 space-y-4"
            >
              <div className="flex items-start gap-3.5">
                <div className="w-10 h-10 rounded-xl bg-rose-500/15 border border-rose-500/30 flex items-center justify-center flex-shrink-0 text-rose-400">
                  <AlertTriangle className="w-5 h-5" />
                </div>
                <div className="flex-1 min-w-0">
                  <h3 className="text-sm font-semibold text-slate-100">
                    Remove Literature Reference?
                  </h3>
                  <p className="text-xs text-slate-400 mt-0.5">
                    Are you sure you want to remove this paper from your project literature cache?
                  </p>
                </div>
                <button
                  type="button"
                  disabled={isDeleting}
                  onClick={() => setPaperToDelete(null)}
                  className="text-slate-500 hover:text-slate-300 transition-colors p-1"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>

              {/* Selected Paper Details Card */}
              <div className="p-3.5 rounded-xl bg-slate-950/80 border border-slate-800 space-y-2">
                <p className="text-xs font-semibold text-slate-200 line-clamp-2 leading-snug">
                  {paperToDelete.title}
                </p>
                <div className="flex items-center gap-2 flex-wrap text-[11px] text-slate-400">
                  {(paperToDelete.citation_key || paperToDelete.citationKey) && (
                    <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-indigo-300 border border-slate-700">
                      [@{paperToDelete.citation_key || paperToDelete.citationKey}]
                    </span>
                  )}
                  {paperToDelete.year && (
                    <span className="px-1.5 py-0.5 rounded text-[10px] bg-slate-800 text-slate-300 border border-slate-700/60">
                      {paperToDelete.year}
                    </span>
                  )}
                  {paperToDelete.authors && paperToDelete.authors.length > 0 && (
                    <span className="truncate max-w-[200px]">
                      {paperToDelete.authors.join(", ")}
                    </span>
                  )}
                </div>
              </div>

              <p className="text-[11px] text-slate-400 leading-relaxed">
                This reference will be removed and will no longer be suggested for citations or literature synthesis.
              </p>

              <div className="flex items-center justify-end gap-2.5 pt-2">
                <button
                  type="button"
                  id="cancel-delete-reference-btn"
                  disabled={isDeleting}
                  onClick={() => setPaperToDelete(null)}
                  className="px-3.5 py-1.5 rounded-xl text-xs font-medium text-slate-300 hover:text-white bg-slate-800 hover:bg-slate-750 border border-slate-700 transition-colors disabled:opacity-50 cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  id="confirm-delete-reference-btn"
                  disabled={isDeleting}
                  onClick={handleConfirmDeletePaper}
                  className="flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl text-xs font-semibold text-white bg-rose-600 hover:bg-rose-500 disabled:opacity-50 transition-colors shadow-sm shadow-rose-900/40 cursor-pointer"
                >
                  {isDeleting ? (
                    <>
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      <span>Removing…</span>
                    </>
                  ) : (
                    <>
                      <Trash2 className="w-3.5 h-3.5" />
                      <span>Remove Reference</span>
                    </>
                  )}
                </button>
              </div>
            </motion.div>
          </div>
        )}
      </AnimatePresence>

      {/* ── In-App Confirmation Modal: Clear All References ─────────────────── */}
      <AnimatePresence>
        {showClearConfirm && (
          <div className="fixed inset-0 z-[60] flex items-center justify-center p-4">
            <motion.div
              key="clear-all-backdrop"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.15 }}
              onClick={() => !isDeleting && setShowClearConfirm(false)}
              className="fixed inset-0 bg-black/75 backdrop-blur-sm"
            />
            <motion.div
              key="clear-all-panel"
              initial={{ opacity: 0, scale: 0.94, y: 10 }}
              animate={{ opacity: 1, scale: 1, y: 0 }}
              exit={{ opacity: 0, scale: 0.94, y: 10 }}
              transition={{ duration: 0.2, ease: "easeOut" }}
              className="relative z-10 w-full max-w-md bg-slate-900 border border-slate-700/80 rounded-2xl shadow-2xl shadow-black/80 p-5 space-y-4"
            >
              <div className="flex items-start gap-3.5">
                <div className="w-10 h-10 rounded-xl bg-rose-500/15 border border-rose-500/30 flex items-center justify-center flex-shrink-0 text-rose-400">
                  <AlertTriangle className="w-5 h-5" />
                </div>
                <div className="flex-1 min-w-0">
                  <h3 className="text-sm font-semibold text-slate-100">
                    Clear All Literature References?
                  </h3>
                  <p className="text-xs text-slate-400 mt-0.5">
                    This will remove all {literature.length} cached references from this project.
                  </p>
                </div>
                <button
                  type="button"
                  disabled={isDeleting}
                  onClick={() => setShowClearConfirm(false)}
                  className="text-slate-500 hover:text-slate-300 transition-colors p-1"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>

              <div className="p-3.5 rounded-xl bg-rose-500/10 border border-rose-500/25 text-xs text-rose-200/90 leading-relaxed space-y-1">
                <p className="font-semibold text-rose-300">Irreversible Action</p>
                <p className="text-slate-300 text-[11px] leading-normal">
                  All cached papers, abstracts, citation keys, and BibTeX entries for this project will be deleted from the database. You can search and re-index papers at any time.
                </p>
              </div>

              <div className="flex items-center justify-end gap-2.5 pt-2">
                <button
                  type="button"
                  id="cancel-clear-all-literature-btn"
                  disabled={isDeleting}
                  onClick={() => setShowClearConfirm(false)}
                  className="px-3.5 py-1.5 rounded-xl text-xs font-medium text-slate-300 hover:text-white bg-slate-800 hover:bg-slate-750 border border-slate-700 transition-colors disabled:opacity-50 cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  id="confirm-clear-all-literature-btn"
                  disabled={isDeleting}
                  onClick={handleConfirmClearAll}
                  className="flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl text-xs font-semibold text-white bg-rose-600 hover:bg-rose-500 disabled:opacity-50 transition-colors shadow-sm shadow-rose-900/40 cursor-pointer"
                >
                  {isDeleting ? (
                    <>
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      <span>Clearing All…</span>
                    </>
                  ) : (
                    <>
                      <Trash2 className="w-3.5 h-3.5" />
                      <span>Yes, Clear All ({literature.length})</span>
                    </>
                  )}
                </button>
              </div>
            </motion.div>
          </div>
        )}
      </AnimatePresence>
    </Modal>
  );
}

