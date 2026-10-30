import { useState, useEffect, useMemo } from "react";
import {
  X,
  FileText,
  Image as ImageIcon,
  CheckCircle2,
  Loader2,
  AlertCircle,
  Sparkles,
  ExternalLink,
  Layers,
  Calendar,
  HardDrive,
  FileType,
  BookOpen,
} from "lucide-react";
import { motion, AnimatePresence } from "framer-motion";
import { clsx } from "clsx";
import type { Artifact } from "../types";
import * as api from "../services/api";

interface ArtifactPreviewModalProps {
  artifact: Artifact | null;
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

function getDocStats(text: string) {
  if (!text) return { words: 0, chars: 0 };
  const words = text.trim().split(/\s+/).filter(Boolean).length;
  return { words, chars: text.length };
}

export default function ArtifactPreviewModal({
  artifact,
  projectId,
  onClose,
}: ArtifactPreviewModalProps) {
  const [loading, setLoading] = useState(false);
  const [imageError, setImageError] = useState(false);
  const [docTab, setDocTab] = useState<"viewer" | "summary">("viewer");
  const [previewDetails, setPreviewDetails] = useState<{
    summary?: string;
    status?: string;
    file_url?: string;
    content?: string;
  } | null>(null);

  // Close on Escape key
  useEffect(() => {
    if (!artifact) return;
    const handler = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [artifact, onClose]);

  // Reset tab and error states when artifact changes
  useEffect(() => {
    setImageError(false);
    setDocTab("viewer");
  }, [artifact?.id]);

  // Fetch full preview details from backend when opened
  useEffect(() => {
    if (!artifact) {
      setPreviewDetails(null);
      return;
    }

    let isMounted = true;
    setLoading(true);
    setImageError(false);

    api
      .getArtifactPreview(projectId, artifact.id)
      .then((data) => {
        if (isMounted) {
          setPreviewDetails({
            summary: data.summary || artifact.summary,
            status: data.status || artifact.status,
            file_url: data.file_url || api.getArtifactFileUrl(projectId, artifact.id),
            content: data.content || (artifact as any).content,
          });
          setLoading(false);
        }
      })
      .catch(() => {
        if (isMounted) {
          // Fallback to local artifact state
          setPreviewDetails({
            summary: artifact.summary || artifact.previewText,
            status: artifact.status || "ready",
            file_url: api.getArtifactFileUrl(projectId, artifact.id),
            content: (artifact as any).content,
          });
          setLoading(false);
        }
      });

    return () => {
      isMounted = false;
    };
  }, [artifact?.id, projectId]);

  // Derived readiness & status state
  const isImage = artifact?.fileType === "image";
  const rawStatus = (previewDetails?.status || artifact?.status || "").toLowerCase();
  const isFailed = rawStatus === "failed";
  const hasSummary = Boolean(previewDetails?.summary || artifact?.summary);
  const isReady = rawStatus === "ready" && (!isImage || hasSummary);
  const isAnalyzing = !isFailed && !isReady;

  // Real-time polling when artifact analysis is in progress
  useEffect(() => {
    if (!artifact || !isAnalyzing) return;

    const intervalId = setInterval(() => {
      api
        .getArtifactPreview(projectId, artifact.id)
        .then((data) => {
          setPreviewDetails({
            summary: data.summary,
            status: data.status,
            file_url: data.file_url,
            content: data.content,
          });
        })
        .catch(() => {
          // Keep current state on transient error
        });
    }, 2000);

    return () => clearInterval(intervalId);
  }, [artifact?.id, projectId, isAnalyzing]);

  // Normalize file URL to absolute URL targeting backend
  const fileUrl = useMemo(() => {
    if (!artifact) return "";
    const raw = previewDetails?.file_url || api.getArtifactFileUrl(projectId, artifact.id);
    if (raw.startsWith("http://") || raw.startsWith("https://")) {
      return raw;
    }
    const base = api.API_BASE_URL.replace(/\/$/, "");
    const cleanPath = raw.startsWith("/") ? raw : `/${raw}`;
    return `${base}${cleanPath}`;
  }, [artifact, previewDetails?.file_url, projectId]);

  if (!artifact) return null;

  const isPdf =
    artifact.fileType === "pdf" || artifact.fileName.toLowerCase().endsWith(".pdf");
  const isTextOrCode =
    ["note", "code"].includes(artifact.fileType) ||
    [".txt", ".md", ".py", ".ts", ".js", ".json", ".csv"].some((ext) =>
      artifact.fileName.toLowerCase().endsWith(ext)
    );

  const summaryText =
    previewDetails?.summary ||
    artifact.summary ||
    artifact.previewText ||
    "No preview or AI analysis available.";

  const fullContent =
    previewDetails?.content ||
    (artifact as any).content ||
    previewDetails?.summary ||
    artifact.summary ||
    artifact.previewText ||
    "";

  const stats = getDocStats(fullContent);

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
              <div
                className={clsx(
                  "w-8 h-8 rounded-lg flex items-center justify-center flex-shrink-0",
                  isImage
                    ? "bg-purple-500/10 text-purple-400"
                    : isPdf
                    ? "bg-rose-500/10 text-rose-400"
                    : "bg-sky-500/10 text-sky-400"
                )}
              >
                {isImage ? (
                  <ImageIcon className="w-4 h-4" />
                ) : (
                  <FileText className="w-4 h-4" />
                )}
              </div>
              <div className="min-w-0">
                <h2 className="text-sm font-semibold text-slate-100 truncate">
                  {artifact.fileName}
                </h2>
                <div className="flex items-center gap-2 text-[11px] text-slate-400">
                  <span className="uppercase font-mono tracking-wider">
                    {artifact.fileType}
                  </span>
                  <span>•</span>
                  <span>{artifact.fileSize}</span>
                  <span>•</span>
                  <span>{formatDate(artifact.uploadedAt)}</span>
                </div>
              </div>
            </div>

            {/* Status & Close button */}
            <div className="flex items-center gap-3">
              {isAnalyzing ? (
                <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium bg-amber-500/10 text-amber-300 border border-amber-500/20 animate-pulse">
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  Analyzing…
                </span>
              ) : isReady ? (
                <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-medium bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  Ready
                </span>
              ) : (
                <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-medium bg-rose-500/10 text-rose-400 border border-rose-500/20">
                  <AlertCircle className="w-3.5 h-3.5" />
                  Failed
                </span>
              )}

              <button
                id="close-artifact-preview-btn"
                onClick={onClose}
                className="p-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800 transition-colors"
                title="Close (Esc)"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          </div>

          {/* Body Content */}
          <div className="p-6 overflow-y-auto flex-1">
            {isImage ? (
              /* Two-Column Responsive Layout for Images */
              <div className="grid grid-cols-1 md:grid-cols-12 gap-6 items-start">
                {/* Left Column: Image Canvas / Viewport */}
                <div className="md:col-span-6 flex flex-col items-center justify-center bg-slate-950 border border-slate-800/80 rounded-xl p-4 overflow-hidden group">
                  <div className="w-full flex items-center justify-center min-h-[300px] max-h-[500px]">
                    {imageError ? (
                      <div className="flex flex-col items-center justify-center py-16 text-center text-slate-500 gap-2">
                        <AlertCircle className="w-8 h-8 text-rose-400" />
                        <p className="text-xs text-slate-300 font-medium">
                          Unable to render image inline
                        </p>
                        <p className="text-[11px] text-slate-500 font-mono">
                          {artifact.fileName}
                        </p>
                        <a
                          href={fileUrl}
                          target="_blank"
                          rel="noreferrer"
                          className="mt-2 inline-flex items-center gap-1 text-xs text-indigo-400 hover:text-indigo-300 underline"
                        >
                          Open raw image <ExternalLink className="w-3 h-3" />
                        </a>
                      </div>
                    ) : (
                      <img
                        key={fileUrl}
                        src={fileUrl}
                        alt={artifact.fileName}
                        className="max-h-[460px] w-auto max-w-full object-contain rounded-lg shadow-md transition-transform duration-200 group-hover:scale-[1.01]"
                        onError={() => setImageError(true)}
                      />
                    )}
                  </div>
                  <div className="w-full mt-3 pt-3 border-t border-slate-900 flex items-center justify-between text-[11px] text-slate-500">
                    <span className="flex items-center gap-1.5">
                      <ImageIcon className="w-3.5 h-3.5 text-purple-400" />
                      Visual Diagram Asset
                    </span>
                    <a
                      href={fileUrl}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 text-indigo-400 hover:text-indigo-300 transition-colors"
                    >
                      <span>Open full image</span>
                      <ExternalLink className="w-3 h-3" />
                    </a>
                  </div>
                </div>

                {/* Right Column: AI Vision Breakdown & Technical Summary */}
                <div className="md:col-span-6 flex flex-col gap-4">
                  <div className="flex items-center gap-2">
                    <div className="w-7 h-7 rounded-lg bg-indigo-500/10 flex items-center justify-center">
                      <Sparkles className="w-4 h-4 text-indigo-400" />
                    </div>
                    <div>
                      <h3 className="text-xs font-semibold text-slate-200 uppercase tracking-wider">
                        AI Vision Analysis
                      </h3>
                      <p className="text-[11px] text-slate-500">
                        Senior Systems Architect & Academic Breakdown
                      </p>
                    </div>
                  </div>

                  {/* Summary Text Box */}
                  <div className="bg-slate-950/70 border border-slate-800 rounded-xl p-4 flex-1">
                    {isAnalyzing ? (
                      <div className="flex flex-col items-center justify-center py-12 gap-3 text-center">
                        <Loader2 className="w-6 h-6 animate-spin text-amber-400" />
                        <div>
                          <p className="text-xs font-medium text-slate-200">
                            AI Vision Analysis in Progress…
                          </p>
                          <p className="text-[11px] text-slate-400 mt-1 max-w-xs">
                            Extracting architectural nodes, data flows, and hardware specifications using configured vision model.
                          </p>
                        </div>
                      </div>
                    ) : loading ? (
                      <div className="flex items-center justify-center py-12 gap-2 text-slate-400 text-xs">
                        <Loader2 className="w-4 h-4 animate-spin text-indigo-400" />
                        <span>Fetching vision analysis…</span>
                      </div>
                    ) : isFailed ? (
                      <div className="flex flex-col items-center justify-center py-12 gap-2 text-center text-slate-400 text-xs">
                        <AlertCircle className="w-5 h-5 text-rose-400" />
                        <span className="text-rose-300">Image analysis failed</span>
                        <p className="text-[11px] text-slate-500 max-w-xs">
                          The vision model was unable to process this image diagram.
                        </p>
                      </div>
                    ) : (
                      <div className="space-y-3">
                        <div className="text-xs text-slate-300 leading-relaxed whitespace-pre-wrap font-sans">
                          {summaryText}
                        </div>
                      </div>
                    )}
                  </div>

                  {/* Metadata Chips */}
                  <div className="grid grid-cols-2 gap-2 text-[11px]">
                    <div className="bg-slate-800/50 border border-slate-800 rounded-lg p-2.5 flex items-center gap-2 text-slate-400">
                      <Layers className="w-3.5 h-3.5 text-slate-500" />
                      <span>ChromaDB Vector Chunks: {isReady ? "Indexed" : isAnalyzing ? "Analyzing…" : "Pending"}</span>
                    </div>
                    <div className="bg-slate-800/50 border border-slate-800 rounded-lg p-2.5 flex items-center gap-2 text-slate-400">
                      <HardDrive className="w-3.5 h-3.5 text-slate-500" />
                      <span>Sandbox: Isolated Workspace</span>
                    </div>
                  </div>
                </div>
              </div>
            ) : (
              /* Enhanced Document Viewer Window */
              <div className="space-y-4">
                {/* Metadata cards */}
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                  <div className="bg-slate-950/60 border border-slate-800 rounded-xl p-3">
                    <p className="text-[10px] text-slate-500 uppercase tracking-wider mb-1 flex items-center gap-1">
                      <FileType className="w-3 h-3 text-slate-400" />
                      Document Format
                    </p>
                    <p className="text-xs font-semibold text-slate-200 uppercase">
                      {artifact.fileType}
                    </p>
                  </div>

                  <div className="bg-slate-950/60 border border-slate-800 rounded-xl p-3">
                    <p className="text-[10px] text-slate-500 uppercase tracking-wider mb-1 flex items-center gap-1">
                      <HardDrive className="w-3 h-3 text-slate-400" />
                      File Size
                    </p>
                    <p className="text-xs font-semibold text-slate-200">
                      {artifact.fileSize}
                    </p>
                  </div>

                  <div className="bg-slate-950/60 border border-slate-800 rounded-xl p-3">
                    <p className="text-[10px] text-slate-500 uppercase tracking-wider mb-1 flex items-center gap-1">
                      <Calendar className="w-3 h-3 text-slate-400" />
                      Ingested At
                    </p>
                    <p className="text-xs font-semibold text-slate-200">
                      {formatDate(artifact.uploadedAt).split(",")[0]}
                    </p>
                  </div>

                  <div className="bg-slate-950/60 border border-slate-800 rounded-xl p-3">
                    <p className="text-[10px] text-slate-500 uppercase tracking-wider mb-1 flex items-center gap-1">
                      <Layers className="w-3 h-3 text-slate-400" />
                      ChromaDB Status
                    </p>
                    <p className="text-xs font-semibold text-emerald-400 flex items-center gap-1">
                      <CheckCircle2 className="w-3 h-3" />
                      Ready & Embedded
                    </p>
                  </div>
                </div>

                {/* Document Viewer Window with Toolbar */}
                <div className="rounded-xl border border-slate-800 overflow-hidden bg-slate-950 shadow-inner flex flex-col">
                  {/* Toolbar */}
                  <div className="flex items-center justify-between px-4 py-2.5 bg-slate-900 border-b border-slate-800">
                    {/* View Mode Tabs */}
                    <div className="flex items-center gap-1 bg-slate-950 p-1 rounded-lg border border-slate-800">
                      <button
                        onClick={() => setDocTab("viewer")}
                        className={clsx(
                          "flex items-center gap-1.5 px-3 py-1 rounded-md text-xs font-medium transition-colors",
                          docTab === "viewer"
                            ? "bg-slate-800 text-indigo-400 shadow-sm"
                            : "text-slate-400 hover:text-slate-200"
                        )}
                      >
                        <BookOpen className="w-3.5 h-3.5" />
                        <span>Document Viewer</span>
                      </button>

                      <button
                        onClick={() => setDocTab("summary")}
                        className={clsx(
                          "flex items-center gap-1.5 px-3 py-1 rounded-md text-xs font-medium transition-colors",
                          docTab === "summary"
                            ? "bg-slate-800 text-indigo-400 shadow-sm"
                            : "text-slate-400 hover:text-slate-200"
                        )}
                      >
                        <Sparkles className="w-3.5 h-3.5" />
                        <span>AI Summary & Analysis</span>
                      </button>
                    </div>

                    {/* Stats & Actions */}
                    <div className="flex items-center gap-3 text-xs text-slate-400">
                      {!isPdf && stats.words > 0 && (
                        <span className="hidden sm:inline-block font-mono text-[11px] text-slate-500">
                          {stats.words.toLocaleString()} words · {stats.chars.toLocaleString()} chars
                        </span>
                      )}

                      <a
                        href={fileUrl}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-slate-800 hover:bg-slate-700 text-indigo-400 hover:text-indigo-300 text-xs font-medium transition-colors"
                      >
                        <span>Open Raw File</span>
                        <ExternalLink className="w-3 h-3" />
                      </a>
                    </div>
                  </div>

                  {/* Window Content */}
                  {docTab === "viewer" ? (
                    isPdf ? (
                      /* Actual PDF Document in a window */
                      <div className="w-full h-[520px] bg-slate-950 relative">
                        <iframe
                          src={`${fileUrl}#toolbar=1`}
                          className="w-full h-full border-0 bg-slate-900"
                          title={artifact.fileName}
                        />
                      </div>
                    ) : (
                      /* Actual Full Document Reader for DOCX, notes, code, and text */
                      <div className="w-full h-[520px] bg-slate-950 p-5 overflow-y-auto leading-relaxed">
                        {loading ? (
                          <div className="flex items-center justify-center h-full gap-2 text-slate-400 text-xs">
                            <Loader2 className="w-4 h-4 animate-spin text-indigo-400" />
                            <span>Loading document content…</span>
                          </div>
                        ) : fullContent ? (
                          <div
                            className={clsx(
                              "text-xs leading-relaxed selection:bg-indigo-500/30 whitespace-pre-wrap",
                              isTextOrCode
                                ? "font-mono text-slate-300"
                                : "font-sans text-slate-200"
                            )}
                          >
                            {fullContent}
                          </div>
                        ) : (
                          <div className="flex flex-col items-center justify-center h-full text-slate-500 gap-2">
                            <FileText className="w-8 h-8 text-slate-700" />
                            <p className="text-xs">No extractable text found in this document.</p>
                            <a
                              href={fileUrl}
                              target="_blank"
                              rel="noreferrer"
                              className="text-xs text-indigo-400 hover:text-indigo-300 inline-flex items-center gap-1"
                            >
                              Download raw file <ExternalLink className="w-3 h-3" />
                            </a>
                          </div>
                        )}
                      </div>
                    )
                  ) : (
                    /* AI Summary & Synthesis View */
                    <div className="w-full h-[520px] bg-slate-950 p-5 overflow-y-auto space-y-4">
                      <div className="flex items-center gap-2">
                        <Sparkles className="w-4 h-4 text-indigo-400" />
                        <h4 className="text-xs font-semibold text-slate-200 uppercase tracking-wider">
                          AI Semantic Analysis & Ingestion Summary
                        </h4>
                      </div>

                      {isAnalyzing ? (
                        <div className="flex items-center justify-center py-12 gap-2 text-slate-400 text-xs bg-slate-900/60 p-4 rounded-xl border border-slate-800">
                          <Loader2 className="w-4 h-4 animate-spin text-amber-400" />
                          <span>Document analysis & indexing in progress…</span>
                        </div>
                      ) : (
                        <div className="text-xs text-slate-300 leading-relaxed whitespace-pre-wrap font-sans bg-slate-900/60 p-4 rounded-xl border border-slate-800">
                          {summaryText}
                        </div>
                      )}

                      <div className="grid grid-cols-2 gap-3 pt-2">
                        <div className="bg-slate-900/40 border border-slate-800 rounded-lg p-3 text-xs text-slate-400">
                          <p className="text-[10px] text-slate-500 uppercase tracking-wider mb-1">
                            Vector Indexing
                          </p>
                          <p className="text-slate-200 font-medium">
                            Overlapping chunks indexed into ChromaDB
                          </p>
                        </div>
                        <div className="bg-slate-900/40 border border-slate-800 rounded-lg p-3 text-xs text-slate-400">
                          <p className="text-[10px] text-slate-500 uppercase tracking-wider mb-1">
                            Project Isolation
                          </p>
                          <p className="text-slate-200 font-medium font-mono text-[11px]">
                            workspace/projects/{projectId}/
                          </p>
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>

          {/* Footer */}
          <div className="px-6 py-3.5 border-t border-slate-800 bg-slate-950/80 flex items-center justify-between">
            <span className="text-[11px] text-slate-500">
              Artifact ID: <span className="font-mono text-slate-400">{artifact.id}</span>
            </span>
            <button
              onClick={onClose}
              className="px-4 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-medium text-slate-200 transition-colors"
            >
              Close
            </button>
          </div>
        </motion.div>
      </div>
    </AnimatePresence>
  );
}

