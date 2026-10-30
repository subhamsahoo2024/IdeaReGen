import { useState, useMemo, useCallback } from "react";
import {
  FilePlus2,
  FileDown,
  FileType2,
  Download,
  Eye,
  BookOpen,
  FileText,
  Loader2,
  CheckCircle2,
  Clock,
  Hash,
  SlidersHorizontal,
  Trash2,
  Square,
  RefreshCw,
  Maximize2,
  Sparkles,
  AlertCircle,
} from "lucide-react";
import { motion, AnimatePresence } from "framer-motion";
import { clsx } from "clsx";
import { useWorkspace } from "../../context/WorkspaceContext";
import Modal from "../ui/Modal";
import { toast } from "../ui/Toast";
import LiteratureCard from "./LiteratureCard";
import LiteratureModal from "./LiteratureModal";
import DocumentPreviewModal from "../DocumentPreviewModal";
import { exportProjectBibtex } from "../../services/api";
import type { GeneratedDocument, GenerateDocForm, DownloadState } from "../../types";

// ─── Helpers ──────────────────────────────────────────────────────────────────

function formatDate(iso: string) {
  return new Date(iso).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

// ─── Generation Config Modal ──────────────────────────────────────────────────

function GenerateModal({
  open,
  onClose,
  projectId,
}: {
  open: boolean;
  onClose: () => void;
  projectId: string;
}) {
  const { generateDocument } = useWorkspace();
  const [form, setForm] = useState<GenerateDocForm>({
    docType: "report",
    format: "pdf",
    targetPages: 10,
  });
  const [isSubmitting, setIsSubmitting] = useState(false);

  const handleStart = () => {
    setIsSubmitting(true);
    try {
      generateDocument(projectId, form);
      onClose();
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <Modal open={open} onClose={!isSubmitting ? onClose : () => {}} title="Generate Document">
      <div className="space-y-5">
        {/* Doc type toggle */}
        <div>
          <label className="block text-xs font-medium text-slate-400 mb-2">Document Type</label>
          <div className="grid grid-cols-2 gap-2">
            {(["report", "ieee"] as const).map((t) => (
              <button
                key={t}
                id={`gen-type-${t}`}
                onClick={() => !isSubmitting && setForm((p) => ({ ...p, docType: t, targetPages: t === "ieee" ? 5 : p.targetPages }))}
                className={clsx(
                  "flex items-center gap-2 px-3 py-2.5 rounded-xl border text-xs font-medium transition-all",
                  form.docType === t
                    ? "bg-indigo-600/20 border-indigo-500/60 text-indigo-300"
                    : "bg-slate-800 border-slate-700 text-slate-400 hover:border-slate-600"
                )}
              >
                {t === "ieee" ? <BookOpen className="w-3.5 h-3.5" /> : <FileText className="w-3.5 h-3.5" />}
                {t === "ieee" ? "Research Paper" : "Project Report"}
              </button>
            ))}
          </div>
        </div>

        {/* Target pages */}
        <div>
          <label className="block text-xs font-medium text-slate-400 mb-2">
            Target Pages
            {form.docType === "ieee" && <span className="ml-1.5 text-slate-600">(locked 4–6 for Research Paper)</span>}
          </label>
          <div className="flex items-center gap-3">
            <input
              id="target-pages-slider"
              type="range"
              min={form.docType === "ieee" ? 4 : 1}
              max={form.docType === "ieee" ? 6 : 25}
              value={form.docType === "ieee" ? 5 : form.targetPages}
              disabled={form.docType === "ieee" || isSubmitting}
              onChange={(e) => setForm((p) => ({ ...p, targetPages: Number(e.target.value) }))}
              className="flex-1 accent-indigo-500 disabled:opacity-40"
            />
            <span className="text-sm font-semibold text-slate-200 w-8 text-right">
              {form.docType === "ieee" ? 5 : form.targetPages}
            </span>
          </div>
        </div>

        {/* Output format */}
        <div>
          <label className="block text-xs font-medium text-slate-400 mb-2">Output Format</label>
          <div className="grid grid-cols-2 gap-2">
            {(["pdf", "docx"] as const).map((f) => (
              <button
                key={f}
                id={`gen-format-${f}`}
                onClick={() => !isSubmitting && setForm((p) => ({ ...p, format: f }))}
                className={clsx(
                  "flex items-center justify-center gap-2 px-3 py-2 rounded-xl border text-xs font-medium transition-all",
                  form.format === f
                    ? "bg-indigo-600/20 border-indigo-500/60 text-indigo-300"
                    : "bg-slate-800 border-slate-700 text-slate-400 hover:border-slate-600"
                )}
              >
                {f === "pdf" ? <FileDown className="w-3.5 h-3.5" /> : <FileType2 className="w-3.5 h-3.5" />}
                .{f.toUpperCase()}
              </button>
            ))}
          </div>
        </div>

        {/* Start button */}
        <button
          id="start-generation-btn"
          onClick={handleStart}
          disabled={isSubmitting}
          className={clsx(
            "w-full py-2.5 rounded-xl text-sm font-semibold transition-all flex items-center justify-center gap-2",
            isSubmitting
              ? "bg-slate-700 text-slate-500 cursor-not-allowed"
              : "bg-indigo-600 hover:bg-indigo-500 text-white shadow-lg shadow-indigo-500/20"
          )}
        >
          {isSubmitting ? (
            <>
              <Loader2 className="w-4 h-4 animate-spin" />
              <span>Starting…</span>
            </>
          ) : (
            <span>Start Generation</span>
          )}
        </button>
      </div>
    </Modal>
  );
}

// ─── Document Cards ───────────────────────────────────────────────────────────

function GeneratingDocCard({ doc }: { doc: GeneratedDocument }) {
  const { stopDocument } = useWorkspace();
  const [isStopping, setIsStopping] = useState(false);

  const percent = doc.progressPercent ?? 0;
  const sectionText =
    doc.currentSection || "Synthesizing literature & drafting sections...";

  const handleStop = async (e: React.MouseEvent) => {
    e.stopPropagation();
    if (isStopping) return;
    setIsStopping(true);
    try {
      await stopDocument(doc.id);
    } finally {
      setIsStopping(false);
    }
  };

  return (
    <motion.div
      layout
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, scale: 0.96 }}
      className="p-4 rounded-xl bg-slate-800/90 border border-amber-500/30 shadow-lg shadow-amber-500/5 relative overflow-hidden"
    >
      {/* Subtle pulsing glow */}
      <div className="absolute inset-0 bg-gradient-to-r from-amber-500/5 via-indigo-500/5 to-transparent animate-pulse pointer-events-none" />

      {/* Title + badge */}
      <div className="flex items-start justify-between gap-2 mb-2 relative z-10">
        <p className="text-xs font-semibold text-slate-100 leading-tight flex-1">
          {doc.title}
        </p>
        <span
          className={clsx(
            "flex-shrink-0 px-2 py-0.5 rounded-full text-[9px] font-bold uppercase tracking-wider",
            doc.docType === "ieee"
              ? "bg-violet-500/20 text-violet-300 border border-violet-500/30"
              : "bg-sky-500/20 text-sky-300 border border-sky-500/30"
          )}
        >
          {doc.docType === "ieee" ? "Paper" : "Report"}
        </span>
      </div>

      {/* Status banner with spinner */}
      <div className="flex items-center justify-between gap-2 mb-2 relative z-10">
        <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[10px] font-medium bg-amber-500/10 text-amber-300 border border-amber-500/20 animate-pulse">
          <Loader2 className="w-3 h-3 animate-spin text-amber-400" />
          <span>Generating deliverable...</span>
        </span>
        {percent > 0 && (
          <span className="text-[10px] font-mono font-medium text-amber-400">
            {percent}%
          </span>
        )}
      </div>

      {/* Progress Bar */}
      <div className="w-full bg-slate-950/70 rounded-full h-1.5 mb-2.5 overflow-hidden border border-slate-700/50 relative z-10">
        <motion.div
          className="bg-gradient-to-r from-amber-400 to-indigo-500 h-1.5 rounded-full transition-all duration-300"
          initial={{ width: "8%" }}
          animate={{ width: `${Math.max(8, percent)}%` }}
        />
      </div>

      {/* Current step / section */}
      <div className="text-[11px] text-slate-300 leading-snug font-medium mb-3 relative z-10 flex items-start gap-1.5">
        <Sparkles className="w-3.5 h-3.5 text-amber-400 flex-shrink-0 mt-0.5" />
        <span className="line-clamp-2">{sectionText}</span>
      </div>

      {/* Metadata / Explanatory footer with Stop & Discard button */}
      <div className="flex items-center justify-between text-[10px] text-slate-400 pt-2.5 border-t border-slate-700/50 relative z-10">
        <span className="flex items-center gap-1">
          <Hash className="w-3 h-3" />
          {doc.pageCount} target pages · .{doc.format.toUpperCase()}
        </span>
        <button
          type="button"
          onClick={handleStop}
          disabled={isStopping}
          className="flex items-center gap-1 px-2 py-1 rounded-md text-[10px] font-medium bg-rose-500/10 hover:bg-rose-500/20 text-rose-400 border border-rose-500/30 transition-all disabled:opacity-50"
          title="Stop generation and remove unfinished files"
        >
          {isStopping ? (
            <>
              <Loader2 className="w-2.5 h-2.5 animate-spin" /> Stopping...
            </>
          ) : (
            <>
              <Square className="w-2.5 h-2.5 fill-current" /> Stop & Discard
            </>
          )}
        </button>
      </div>
    </motion.div>
  );
}

function FailedDocCard({ doc }: { doc: GeneratedDocument }) {
  const { deleteDocument } = useWorkspace();
  const [isDeleting, setIsDeleting] = useState(false);

  const handleDelete = async () => {
    if (isDeleting) return;
    setIsDeleting(true);
    try {
      await deleteDocument(doc.id);
    } finally {
      setIsDeleting(false);
    }
  };

  return (
    <motion.div
      layout
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, scale: 0.96 }}
      className={clsx(
        "p-3.5 rounded-xl bg-slate-800/60 border border-rose-500/30",
        isDeleting && "opacity-50 pointer-events-none"
      )}
    >
      <div className="flex items-start justify-between gap-2 mb-2">
        <p className="text-xs font-semibold text-slate-200 leading-tight flex-1">{doc.title}</p>
        <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full text-[9px] font-medium bg-rose-500/10 text-rose-400 border border-rose-500/20">
          <AlertCircle className="w-2.5 h-2.5" /> Failed
        </span>
      </div>
      <p className="text-[11px] text-rose-300/80 mb-2">
        Generation encountered an error. Please check backend logs or try again.
      </p>
      <div className="flex items-center justify-end">
        <button
          onClick={handleDelete}
          disabled={isDeleting}
          className="text-[10px] text-rose-400 hover:text-rose-300 flex items-center gap-1 font-medium disabled:opacity-50"
        >
          {isDeleting ? (
            <>
              <Loader2 className="w-3 h-3 animate-spin" /> Deleting…
            </>
          ) : (
            <>
              <Trash2 className="w-3 h-3" /> Remove
            </>
          )}
        </button>
      </div>
    </motion.div>
  );
}

function DocCard({ doc, projectId }: { doc: GeneratedDocument; projectId: string }) {
  const { downloadDocument, deleteDocument } = useWorkspace();
  const [pdfState, setPdfState] = useState<DownloadState>("idle");
  const [docxState, setDocxState] = useState<DownloadState>("idle");
  const [previewOpen, setPreviewOpen] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);

  if (doc.status === "generating" || doc.status === "compiling") {
    return <GeneratingDocCard doc={doc} />;
  }
  if (doc.status === "failed") {
    return <FailedDocCard doc={doc} />;
  }

  const handleDownload = useCallback(
    async (format: "pdf" | "docx") => {
      const state = format === "pdf" ? pdfState : docxState;
      const setState = format === "pdf" ? setPdfState : setDocxState;
      if (state !== "idle") return;
      setState("loading");
      await downloadDocument(doc, format);
      setState("done");
      setTimeout(() => setState("idle"), 2000);
    },
    [doc, downloadDocument, pdfState, docxState]
  );

  const handleDelete = async () => {
    if (isDeleting) return;
    setIsDeleting(true);
    try {
      await deleteDocument(doc.id);
    } finally {
      setIsDeleting(false);
    }
  };

  return (
    <>
      <motion.div
        layout
        initial={{ opacity: 0, y: 8 }}
        animate={{ opacity: 1, y: 0 }}
        exit={{ opacity: 0, scale: 0.96 }}
        className={clsx(
          "p-3.5 rounded-xl bg-slate-800/60 border border-slate-700/60 hover:border-slate-600 transition-colors",
          isDeleting && "opacity-50 pointer-events-none"
        )}
      >
        {/* Title + badge */}
        <div className="flex items-start justify-between gap-2 mb-2">
          <p className="text-xs font-semibold text-slate-200 leading-tight flex-1">{doc.title}</p>
          <span className={clsx(
            "flex-shrink-0 px-1.5 py-0.5 rounded-full text-[9px] font-bold uppercase tracking-wider",
            doc.docType === "ieee"
              ? "bg-violet-500/15 text-violet-400"
              : "bg-sky-500/15 text-sky-400"
          )}>
            {doc.docType === "ieee" ? "Paper" : "Report"}
          </span>
        </div>

        {/* Metadata */}
        <div className="flex items-center gap-3 text-[10px] text-slate-600 mb-3">
          <span className="flex items-center gap-1"><Clock className="w-3 h-3" />{formatDate(doc.createdAt)}</span>
          <span className="flex items-center gap-1"><Hash className="w-3 h-3" />{doc.pageCount} pages</span>
          <span className="flex items-center gap-1 uppercase">{doc.format}</span>
        </div>

        {/* Actions */}
        <div className="flex items-center gap-1.5">
          {/* View draft */}
          <button
            id={`view-draft-${doc.id}`}
            onClick={() => setPreviewOpen(true)}
            className="flex items-center gap-1 px-2 py-1.5 rounded-lg text-[10px] text-slate-400 hover:text-slate-200 bg-slate-700/50 hover:bg-slate-700 border border-slate-700 transition-all font-medium"
          >
            <Eye className="w-3 h-3" /> View
          </button>

          {/* Download PDF */}
          <DownloadBtn
            id={`dl-pdf-${doc.id}`}
            state={pdfState}
            icon={pdfState === "loading" ? <Loader2 className="w-3 h-3 animate-spin" /> : pdfState === "done" ? <CheckCircle2 className="w-3 h-3" /> : <FileDown className="w-3 h-3" />}
            label={pdfState === "loading" ? "…" : pdfState === "done" ? "✓" : "PDF"}
            title="Export as PDF"
            colorClass={pdfState === "done" ? "border-emerald-500/40 text-emerald-400" : "border-rose-500/30 text-rose-400 hover:bg-rose-500/10"}
            onClick={() => handleDownload("pdf")}
          />

          {/* Download DOCX */}
          <DownloadBtn
            id={`dl-docx-${doc.id}`}
            state={docxState}
            icon={docxState === "loading" ? <Loader2 className="w-3 h-3 animate-spin" /> : docxState === "done" ? <CheckCircle2 className="w-3 h-3" /> : <FileType2 className="w-3 h-3" />}
            label={docxState === "loading" ? "…" : docxState === "done" ? "✓" : "Word"}
            title="Export as Word (.docx)"
            colorClass={docxState === "done" ? "border-emerald-500/40 text-emerald-400" : "border-sky-500/30 text-sky-400 hover:bg-sky-500/10"}
            onClick={() => handleDownload("docx")}
          />

          {/* Delete Document */}
          <button
            id={`delete-doc-${doc.id}`}
            onClick={handleDelete}
            disabled={isDeleting}
            title="Delete document"
            className="p-1.5 ml-auto rounded-lg text-slate-500 hover:text-red-400 hover:bg-red-500/10 transition-colors disabled:opacity-50"
          >
            {isDeleting ? <Loader2 className="w-3.5 h-3.5 animate-spin text-rose-400" /> : <Trash2 className="w-3.5 h-3.5" />}
          </button>
        </div>
      </motion.div>

      {/* Actual Generated Document Preview Modal */}
      <DocumentPreviewModal
        doc={previewOpen ? doc : null}
        projectId={projectId || doc.projectId || doc.project_id || ""}
        onClose={() => setPreviewOpen(false)}
      />
    </>
  );
}

function DownloadBtn({
  id, state, icon, label, colorClass, onClick, title,
}: {
  id: string;
  state: DownloadState;
  icon: React.ReactNode;
  label: string;
  colorClass: string;
  onClick: () => void;
  title?: string;
}) {
  return (
    <button
      id={id}
      onClick={onClick}
      disabled={state !== "idle"}
      title={title || label}
      className={clsx(
        "flex items-center gap-1 px-2 py-1.5 rounded-lg text-[10px] font-medium border transition-all",
        state === "loading" && "opacity-60 cursor-not-allowed border-slate-700 text-slate-500",
        state !== "loading" && colorClass
      )}
    >
      {icon} {label}
    </button>
  );
}

// ─── Right Panel ──────────────────────────────────────────────────────────────

export default function RightPanel({ projectId }: { projectId: string }) {
  const {
    generatedDocuments,
    literature,
    isLiteratureLoading,
    fetchLiterature,
    searchLiterature,
    removeLiteratureReference,
    clearAllLiterature,
    activeProject,
  } = useWorkspace();
  const [genOpen, setGenOpen] = useState(false);
  const [litModalOpen, setLitModalOpen] = useState(false);
  const [activeTab, setActiveTab] = useState<"documents" | "literature">("documents");

  const projectDocs = useMemo(
    () => generatedDocuments.filter((d) => d.projectId === projectId),
    [generatedDocuments, projectId]
  );

  const handleRefreshLiterature = () => {
    fetchLiterature(projectId);
  };

  const handleSearchDb = async (query: string) => {
    await searchLiterature(query);
  };

  const handleClearAllLiterature = async () => {
    if (window.confirm("Are you sure you want to remove all saved references for this project completely?")) {
      await clearAllLiterature();
    }
  };

  const [isExportingBib, setIsExportingBib] = useState(false);

  const handleExportBib = async () => {
    try {
      setIsExportingBib(true);
      const bibText = await exportProjectBibtex(projectId);
      const blob = new Blob([bibText], { type: "application/x-bibtex" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `project_${projectId.slice(0, 8)}_references.bib`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
      toast.success("Consolidated .bib file exported!");
    } catch (err: any) {
      toast.error(`Export failed: ${err.message}`);
    } finally {
      setIsExportingBib(false);
    }
  };

  return (
    <aside className="flex flex-col h-full bg-slate-900 border-l border-slate-800 w-[350px] flex-shrink-0 min-h-0 overflow-hidden">
      {/* ── Top Tab Switcher ────────────────────────────────────────────────── */}
      <div className="flex items-center px-3 pt-3 pb-2 border-b border-slate-800 flex-shrink-0 bg-slate-900/90 select-none">
        <div className="flex items-center gap-1 bg-slate-950/80 p-1 rounded-xl border border-slate-800/80 w-full">
          <button
            id="tab-documents-btn"
            onClick={() => setActiveTab("documents")}
            className={clsx(
              "flex-1 flex items-center justify-center gap-1.5 py-1.5 px-2 rounded-lg text-xs font-semibold transition-all",
              activeTab === "documents"
                ? "bg-indigo-600 text-white shadow-sm"
                : "text-slate-400 hover:text-slate-200 hover:bg-slate-800/60"
            )}
          >
            <FileText className="w-3.5 h-3.5" />
            <span>Documents</span>
            {projectDocs.length > 0 && (
              <span
                className={clsx(
                  "px-1.5 py-0.2 rounded-full text-[10px] font-bold leading-tight",
                  activeTab === "documents"
                    ? "bg-white/20 text-white"
                    : "bg-slate-800 text-slate-400"
                )}
              >
                {projectDocs.length}
              </span>
            )}
          </button>

          <button
            id="tab-literature-btn"
            onClick={() => setActiveTab("literature")}
            className={clsx(
              "flex-1 flex items-center justify-center gap-1.5 py-1.5 px-2 rounded-lg text-xs font-semibold transition-all",
              activeTab === "literature"
                ? "bg-indigo-600 text-white shadow-sm"
                : "text-slate-400 hover:text-slate-200 hover:bg-slate-800/60"
            )}
          >
            <BookOpen className="w-3.5 h-3.5" />
            <span>Literature</span>
            {literature.length > 0 && (
              <span
                className={clsx(
                  "px-1.5 py-0.2 rounded-full text-[10px] font-bold leading-tight",
                  activeTab === "literature"
                    ? "bg-white/20 text-white"
                    : "bg-slate-800 text-slate-400"
                )}
              >
                {literature.length}
              </span>
            )}
          </button>
        </div>
      </div>

      {/* ── Subheader per Tab ───────────────────────────────────────────────── */}
      {activeTab === "documents" ? (
        <div className="flex items-center justify-between px-4 py-2.5 border-b border-slate-800/80 flex-shrink-0 bg-slate-900/50">
          <div className="flex items-center gap-2">
            <SlidersHorizontal className="w-3.5 h-3.5 text-indigo-400" />
            <span className="text-xs font-semibold text-slate-200">Generated Documents</span>
          </div>
          <motion.button
            id="generate-doc-btn"
            onClick={() => setGenOpen(true)}
            whileHover={{ scale: 1.03 }}
            whileTap={{ scale: 0.96 }}
            className="flex items-center gap-1 px-2.5 py-1 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold transition-colors shadow-sm"
          >
            <FilePlus2 className="w-3.5 h-3.5" />
            + Generate
          </motion.button>
        </div>
      ) : (
        <div className="flex items-center justify-between px-4 py-2.5 border-b border-slate-800/80 flex-shrink-0 bg-slate-900/50">
          <div className="flex items-center gap-2">
            <BookOpen className="w-3.5 h-3.5 text-indigo-400" />
            <span className="text-xs font-semibold text-slate-200">Saved References</span>
            <span className="text-[10px] font-semibold text-slate-500">({literature.length})</span>
          </div>
          <div className="flex items-center gap-1.5">
            {literature.length > 0 && (
              <>
                <button
                  id="export-bib-btn"
                  onClick={handleExportBib}
                  disabled={isExportingBib}
                  className="flex items-center gap-1 px-2 py-1 rounded-lg bg-indigo-600/15 hover:bg-indigo-600/25 border border-indigo-500/30 text-indigo-300 text-[11px] font-semibold transition-colors"
                  title="Download consolidated .bib file for LaTeX/Research Paper"
                >
                  <Download className="w-3 h-3" />
                  <span>{isExportingBib ? "Exporting..." : ".bib"}</span>
                </button>
                <button
                  id="clear-all-lit-btn"
                  onClick={handleClearAllLiterature}
                  className="p-1 rounded-lg text-slate-500 hover:text-red-400 hover:bg-red-500/10 transition-colors"
                  title="Remove all saved references completely"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </>
            )}
            <button
              onClick={handleRefreshLiterature}
              disabled={isLiteratureLoading}
              className="p-1 rounded-lg text-slate-400 hover:text-slate-200 hover:bg-slate-800 transition-colors"
              title="Refresh references from backend"
            >
              <RefreshCw className={clsx("w-3.5 h-3.5", isLiteratureLoading && "animate-spin text-indigo-400")} />
            </button>
            <button
              id="expand-literature-modal-btn"
              onClick={() => setLitModalOpen(true)}
              className="flex items-center gap-1 px-2 py-1 rounded-lg bg-slate-800 hover:bg-slate-750 border border-slate-700 text-slate-300 text-[11px] font-semibold transition-colors"
              title="Open expanded Literature modal with search & bulk BibTeX copy"
            >
              <Maximize2 className="w-3 h-3 text-indigo-400" />
              <span>Expand</span>
            </button>
          </div>
        </div>
      )}

      {/* ── Content View ────────────────────────────────────────────────────── */}
      <div className="flex-1 min-h-0 overflow-y-auto px-3 py-3 space-y-2.5">
        {activeTab === "documents" ? (
          <AnimatePresence>
            {projectDocs.length === 0 ? (
              <motion.div
                key="empty-docs"
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                className="flex flex-col items-center justify-center h-full text-center gap-3 py-10"
              >
                <div className="w-12 h-12 rounded-2xl bg-slate-800 border border-slate-700 flex items-center justify-center">
                  <FileText className="w-6 h-6 text-slate-700" />
                </div>
                <div>
                  <p className="text-slate-500 text-xs font-medium">No documents generated yet</p>
                  <p className="text-slate-700 text-[10px] mt-1 max-w-[200px]">
                    Chat with the copilot, upload your notes, and generate your report when ready.
                  </p>
                </div>
                <button
                  onClick={() => setGenOpen(true)}
                  className="mt-1 flex items-center gap-1.5 px-3 py-2 rounded-lg bg-indigo-600/10 border border-indigo-500/20 text-indigo-400 text-xs font-medium hover:bg-indigo-600/20 transition-colors"
                >
                  <FilePlus2 className="w-3.5 h-3.5" />
                  Generate First Document
                </button>
              </motion.div>
            ) : (
              projectDocs.map((doc) => <DocCard key={doc.id} doc={doc} projectId={projectId} />)
            )}
          </AnimatePresence>
        ) : (
          <AnimatePresence>
            {isLiteratureLoading && literature.length === 0 ? (
              <div className="flex flex-col items-center justify-center h-full text-center gap-3 py-12">
                <Loader2 className="w-6 h-6 text-indigo-400 animate-spin" />
                <p className="text-slate-400 text-xs font-medium">Fetching saved references...</p>
              </div>
            ) : literature.length === 0 ? (
              <motion.div
                key="empty-lit"
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                className="flex flex-col items-center justify-center h-full text-center gap-3 py-10 px-4"
              >
                <div className="w-12 h-12 rounded-2xl bg-slate-800 border border-slate-700 flex items-center justify-center">
                  <BookOpen className="w-6 h-6 text-slate-600" />
                </div>
                <div>
                  <p className="text-slate-300 text-xs font-semibold">No saved literature yet</p>
                  <p className="text-slate-500 text-[10px] mt-1 max-w-[220px]">
                    Discover peer-reviewed papers on arXiv and Semantic Scholar to ground your project report.
                  </p>
                </div>
                <div className="flex flex-col gap-1.5 w-full max-w-[200px]">
                  <button
                    onClick={() => setLitModalOpen(true)}
                    className="flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg bg-indigo-600/15 border border-indigo-500/30 text-indigo-300 text-xs font-semibold hover:bg-indigo-600/25 transition-colors"
                  >
                    <Sparkles className="w-3.5 h-3.5 text-amber-300" />
                    Search Literature
                  </button>
                </div>
              </motion.div>
            ) : (
              <div className="space-y-3 pb-4">
                {literature.map((paper) => (
                  <LiteratureCard
                    key={paper.id}
                    paper={paper}
                    onDelete={removeLiteratureReference}
                  />
                ))}
              </div>
            )}
          </AnimatePresence>
        )}
      </div>

      {/* Generation modal */}
      <GenerateModal
        open={genOpen}
        onClose={() => setGenOpen(false)}
        projectId={projectId}
      />

      {/* Literature Modal */}
      <LiteratureModal
        open={litModalOpen}
        onClose={() => setLitModalOpen(false)}
        literature={literature}
        isLoading={isLiteratureLoading}
        onRefresh={handleRefreshLiterature}
        onSearchDb={handleSearchDb}
        onDeletePaper={removeLiteratureReference}
        onClearAll={handleClearAllLiterature}
        projectName={activeProject?.title}
      />
    </aside>
  );
}
