import { useState, useEffect, useMemo } from "react";
import {
  X,
  FileText,
  CheckCircle2,
  Loader2,
  Calendar,
  HardDrive,
  FileType,
  BookOpen,
  Download,
  Copy,
  Check,
  Code,
} from "lucide-react";
import { motion, AnimatePresence } from "framer-motion";
import { clsx } from "clsx";
import ReactMarkdown from "react-markdown";
import type { GeneratedDocument } from "../types";
import * as api from "../services/api";
import { useWorkspace } from "../context/WorkspaceContext";

interface DocumentPreviewModalProps {
  doc: GeneratedDocument | null;
  projectId: string;
  onClose: () => void;
}

function formatDate(iso: string) {
  try {
    return new Date(iso).toLocaleString("en-US", {
      month: "short",
      day: "numeric",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

function countWords(str: string) {
  if (!str) return 0;
  return str.trim().split(/\s+/).filter(Boolean).length;
}

export default function DocumentPreviewModal({
  doc,
  projectId,
  onClose,
}: DocumentPreviewModalProps) {
  const { downloadDocument, deleteDocument } = useWorkspace();
  const [loading, setLoading] = useState(false);
  const [activeTab, setActiveTab] = useState<"viewer" | "source">("viewer");
  const [copied, setCopied] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [previewDetails, setPreviewDetails] = useState<{
    file_url?: string;
    pdf_url?: string;
    content?: string;
    has_pdf?: boolean;
    format?: string;
    page_count?: number;
  } | null>(null);

  // Close on Escape key
  useEffect(() => {
    if (!doc) return;
    const handler = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [doc, onClose]);

  // Reset tab when doc changes
  useEffect(() => {
    setActiveTab("viewer");
    setCopied(false);
  }, [doc?.id]);

  // Fetch real document preview from backend
  useEffect(() => {
    if (!doc) {
      setPreviewDetails(null);
      return;
    }

    let isMounted = true;
    setLoading(true);

    api
      .getDocumentPreview(projectId, doc.id)
      .then((data) => {
        if (isMounted) {
          setPreviewDetails({
            file_url: data.file_url,
            pdf_url: data.pdf_url,
            content: data.content,
            has_pdf: data.has_pdf,
            format: data.format,
            page_count: data.page_count,
          });
          setLoading(false);
        }
      })
      .catch((err) => {
        console.warn("Failed to fetch generated document preview:", err);
        if (isMounted) {
          setLoading(false);
        }
      });

    return () => {
      isMounted = false;
    };
  }, [doc?.id, projectId]);

  // Normalize file URL for embedded viewing
  const pdfViewUrl = useMemo(() => {
    if (!doc) return "";
    const raw = previewDetails?.pdf_url || previewDetails?.file_url;
    if (!raw) return "";
    if (raw.startsWith("http://") || raw.startsWith("https://")) {
      return raw;
    }
    const base = api.API_BASE_URL.replace(/\/$/, "");
    const cleanPath = raw.startsWith("/") ? raw : `/${raw}`;
    return `${base}${cleanPath}`;
  }, [doc, previewDetails]);

  if (!doc) return null;

  const contentText = previewDetails?.content || doc.previewContent || "";
  const words = countWords(contentText);
  const hasPdf = previewDetails?.has_pdf || doc.format === "pdf";

  const handleCopyMarkdown = async () => {
    if (!contentText) return;
    try {
      await navigator.clipboard.writeText(contentText);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // ignore
    }
  };

  const handleDelete = async () => {
    if (isDeleting) return;
    setIsDeleting(true);
    try {
      onClose();
      await deleteDocument(doc.id);
    } finally {
      setIsDeleting(false);
    }
  };

  return (
    <AnimatePresence>
      <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
        {/* Backdrop */}
        <motion.div
          key="backdrop"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.18 }}
          onClick={onClose}
          className="fixed inset-0 bg-black/75 backdrop-blur-md"
        />

        {/* Modal Container */}
        <motion.div
          key="modal-panel"
          initial={{ opacity: 0, scale: 0.95, y: 14 }}
          animate={{ opacity: 1, scale: 1, y: 0 }}
          exit={{ opacity: 0, scale: 0.95, y: 14 }}
          transition={{ duration: 0.22, ease: "easeOut" }}
          className="relative w-full max-w-5xl bg-slate-900 border border-slate-700/60 rounded-2xl shadow-2xl shadow-black/70 overflow-hidden flex flex-col max-h-[92vh] z-10"
        >
          {/* Header */}
          <div className="flex items-center justify-between px-6 py-4 border-b border-slate-800 bg-slate-950/80">
            <div className="flex items-center gap-3 min-w-0">
              <div className="w-8 h-8 rounded-lg flex items-center justify-center flex-shrink-0 bg-indigo-500/10 text-indigo-400">
                <FileText className="w-4 h-4" />
              </div>
              <div className="min-w-0">
                <h2 className="text-sm font-semibold text-slate-100 truncate">
                  {doc.title}
                </h2>
                <div className="flex items-center gap-2 text-[11px] text-slate-400">
                  <span className="uppercase font-mono tracking-wider text-indigo-300">
                    {doc.docType === "ieee" ? "Research Paper" : "Project Report"}
                  </span>
                  <span>•</span>
                  <span>{doc.pageCount || previewDetails?.page_count || 1} pages</span>
                  <span>•</span>
                  <span>{formatDate(doc.createdAt)}</span>
                </div>
              </div>
            </div>

            {/* Status & Close */}
            <div className="flex items-center gap-3">
              <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-medium bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                <CheckCircle2 className="w-3.5 h-3.5" />
                Compiled Deliverable
              </span>

              <button
                id="close-doc-preview-btn"
                onClick={onClose}
                className="p-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800 transition-colors"
                title="Close (Esc)"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          </div>

          {/* Body Content */}
          <div className="p-6 overflow-y-auto flex-1 space-y-4">
            {/* Metadata overview */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <div className="bg-slate-950/60 border border-slate-800 rounded-xl p-3">
                <p className="text-[10px] text-slate-500 uppercase tracking-wider mb-1 flex items-center gap-1">
                  <FileType className="w-3 h-3 text-slate-400" />
                  Primary Format
                </p>
                <p className="text-xs font-semibold text-slate-200 uppercase font-mono">
                  {doc.format}
                </p>
              </div>

              <div className="bg-slate-950/60 border border-slate-800 rounded-xl p-3">
                <p className="text-[10px] text-slate-500 uppercase tracking-wider mb-1 flex items-center gap-1">
                  <HardDrive className="w-3 h-3 text-slate-400" />
                  Estimated Pages
                </p>
                <p className="text-xs font-semibold text-slate-200">
                  {doc.pageCount} pages
                </p>
              </div>

              <div className="bg-slate-950/60 border border-slate-800 rounded-xl p-3">
                <p className="text-[10px] text-slate-500 uppercase tracking-wider mb-1 flex items-center gap-1">
                  <Calendar className="w-3 h-3 text-slate-400" />
                  Generated At
                </p>
                <p className="text-xs font-semibold text-slate-200">
                  {formatDate(doc.createdAt).split(",")[0]}
                </p>
              </div>

              <div className="bg-slate-950/60 border border-slate-800 rounded-xl p-3">
                <p className="text-[10px] text-slate-500 uppercase tracking-wider mb-1 flex items-center gap-1">
                  <CheckCircle2 className="w-3 h-3 text-emerald-400" />
                  Deliverable State
                </p>
                <p className="text-xs font-semibold text-emerald-400">
                  Ready for Export
                </p>
              </div>
            </div>

            {/* Document Viewer Container */}
            <div className="rounded-xl border border-slate-800 overflow-hidden bg-slate-950 shadow-inner flex flex-col">
              {/* Toolbar */}
              <div className="flex items-center justify-between px-4 py-2.5 bg-slate-900 border-b border-slate-800">
                {/* Tabs */}
                <div className="flex items-center gap-1 bg-slate-950 p-1 rounded-lg border border-slate-800">
                  {hasPdf && (
                    <button
                      onClick={() => setActiveTab("viewer")}
                      className={clsx(
                        "flex items-center gap-1.5 px-3 py-1 rounded-md text-xs font-medium transition-colors",
                        activeTab === "viewer"
                          ? "bg-slate-800 text-indigo-400 shadow-sm"
                          : "text-slate-400 hover:text-slate-200"
                      )}
                    >
                      <BookOpen className="w-3.5 h-3.5" />
                      <span>PDF Deliverable</span>
                    </button>
                  )}

                  <button
                    onClick={() => setActiveTab("source")}
                    className={clsx(
                      "flex items-center gap-1.5 px-3 py-1 rounded-md text-xs font-medium transition-colors",
                      activeTab === "source" || !hasPdf
                        ? "bg-slate-800 text-indigo-400 shadow-sm"
                        : "text-slate-400 hover:text-slate-200"
                    )}
                  >
                    <Code className="w-3.5 h-3.5" />
                    <span>Markdown Content</span>
                  </button>
                </div>

                {/* Right stats & copy */}
                <div className="flex items-center gap-3 text-xs text-slate-400">
                  {words > 0 && (
                    <span className="hidden sm:inline-block font-mono text-[11px] text-slate-500">
                      {words.toLocaleString()} words
                    </span>
                  )}

                  {contentText && (
                    <button
                      onClick={handleCopyMarkdown}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-slate-800 hover:bg-slate-700 text-slate-300 hover:text-white text-xs font-medium transition-colors"
                    >
                      {copied ? (
                        <>
                          <Check className="w-3 h-3 text-emerald-400" />
                          <span className="text-emerald-400">Copied</span>
                        </>
                      ) : (
                        <>
                          <Copy className="w-3 h-3" />
                          <span>Copy Markdown</span>
                        </>
                      )}
                    </button>
                  )}
                </div>
              </div>

              {/* Viewport */}
              {loading ? (
                <div className="flex items-center justify-center h-[520px] gap-2 text-slate-400 text-xs">
                  <Loader2 className="w-5 h-5 animate-spin text-indigo-400" />
                  <span>Loading document deliverable…</span>
                </div>
              ) : activeTab === "viewer" && hasPdf && pdfViewUrl ? (
                /* Actual PDF Document in a window */
                <div className="w-full h-[540px] bg-slate-950 relative">
                  <iframe
                    src={`${pdfViewUrl}#toolbar=1`}
                    className="w-full h-full border-0 bg-slate-900"
                    title={doc.title}
                  />
                </div>
              ) : (
                /* Actual Full Markdown Document Reader */
                <div className="w-full h-[540px] bg-slate-950 p-6 overflow-y-auto leading-relaxed">
                  {contentText ? (
                    <div className="prose prose-sm prose-invert max-w-none prose-headings:text-slate-100 prose-p:text-slate-300 prose-code:text-indigo-300 prose-pre:bg-slate-900">
                      <ReactMarkdown>{contentText}</ReactMarkdown>
                    </div>
                  ) : (
                    <div className="flex flex-col items-center justify-center h-full text-slate-500 gap-2">
                      <FileText className="w-8 h-8 text-slate-700" />
                      <p className="text-xs">No extractable text found for this document.</p>
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>

          {/* Modal Footer with Export & Action Buttons */}
          <div className="flex items-center justify-between px-6 py-3.5 bg-slate-950 border-t border-slate-800">
            <div className="flex items-center gap-2">
              <button
                id={`modal-dl-pdf-${doc.id}`}
                onClick={() => downloadDocument(doc, "pdf")}
                className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-400 text-xs font-medium hover:bg-rose-500/20 transition-colors"
              >
                <Download className="w-3.5 h-3.5" /> Download as PDF
              </button>
              <button
                id={`modal-dl-docx-${doc.id}`}
                onClick={() => downloadDocument(doc, "docx")}
                className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-sky-500/10 border border-sky-500/30 text-sky-400 text-xs font-medium hover:bg-sky-500/20 transition-colors"
              >
                <Download className="w-3.5 h-3.5" /> Download as Word
              </button>
            </div>

            <button
              id={`modal-delete-doc-${doc.id}`}
              onClick={handleDelete}
              disabled={isDeleting}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-red-500/10 border border-red-500/30 text-red-400 text-xs font-medium hover:bg-red-500/20 transition-colors disabled:opacity-50"
            >
              {isDeleting ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  <span>Deleting…</span>
                </>
              ) : (
                <>
                  <Download className="w-3.5 h-3.5 hidden" />
                  <span>Delete Document</span>
                </>
              )}
            </button>
          </div>
        </motion.div>
      </div>
    </AnimatePresence>
  );
}
