import { useState, useRef, useMemo } from "react";
import {
  ArrowLeft,
  Search,
  Upload,
  FileText,
  Image,
  FileCode2,
  File,
  Eye,
  Trash2,
  X,
  PencilLine,
  Table,
  Loader2,
  CheckCircle2,
  AlertCircle,
} from "lucide-react";
import { motion, AnimatePresence } from "framer-motion";
import { clsx } from "clsx";
import { useWorkspace } from "../../context/WorkspaceContext";
import { toast } from "../ui/Toast";
import ArtifactPreviewModal from "../ArtifactPreviewModal";
import type { Artifact } from "../../types";

// ─── File icon helper ─────────────────────────────────────────────────────────

function ArtifactIcon({ type, fileName }: { type: Artifact["fileType"]; fileName?: string }) {
  const cls = "w-4 h-4 flex-shrink-0";
  const ext = fileName?.split(".").pop()?.toLowerCase() ?? "";

  if (ext === "csv") return <Table className={clsx(cls, "text-emerald-400")} />;
  if (ext === "ipynb") return <FileCode2 className={clsx(cls, "text-amber-400")} />;

  switch (type) {
    case "image": return <Image className={clsx(cls, "text-purple-400")} />;
    case "pdf": return <FileText className={clsx(cls, "text-rose-400")} />;
    case "docx": return <FileText className={clsx(cls, "text-sky-400")} />;
    case "code": return <FileCode2 className={clsx(cls, "text-yellow-400")} />;
    case "note": return <PencilLine className={clsx(cls, "text-emerald-400")} />;
    default: return <File className={clsx(cls, "text-slate-400")} />;
  }
}

function formatDate(iso: string) {
  return new Date(iso).toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

// ─── Left Panel ───────────────────────────────────────────────────────────────

export default function LeftPanel({ projectId }: { projectId: string }) {
  const { projects, artifacts, goHome, uploadArtifacts, deleteArtifact } = useWorkspace();
  const project = projects.find((p) => p.id === projectId);
  const [search, setSearch] = useState("");
  const [isDragging, setIsDragging] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [preview, setPreview] = useState<Artifact | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const projectArtifacts = useMemo(
    () => artifacts.filter((a) => a.projectId === projectId),
    [artifacts, projectId]
  );

  const filtered = useMemo(
    () =>
      projectArtifacts.filter((a) =>
        a.fileName.toLowerCase().includes(search.toLowerCase())
      ),
    [projectArtifacts, search]
  );

  const processFiles = (files: File[]) => {
    const allowed = ["pdf", "docx", "png", "jpg", "jpeg", "txt", "md", "py", "ipynb", "csv", "json", "ts"];
    const valid = files.filter((f) => {
      const ext = f.name.split(".").pop()?.toLowerCase() ?? "";
      return allowed.includes(ext);
    });
    if (valid.length < files.length) {
      toast.error(`${files.length - valid.length} file(s) skipped (unsupported type)`);
    }
    if (valid.length > 0) {
      uploadArtifacts(projectId, valid);
    }
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
    processFiles(Array.from(e.dataTransfer.files));
  };

  const handleDelete = async (id: string) => {
    if (deletingId) return;
    setDeletingId(id);
    try {
      await deleteArtifact(id);
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <aside className="flex flex-col h-full bg-slate-900 border-r border-slate-800 w-[300px] flex-shrink-0 min-h-0 overflow-hidden">

      {/* Back to Projects */}
      <button
        id="back-to-projects-btn"
        onClick={goHome}
        className="flex items-center gap-2 px-4 py-3 text-slate-500 hover:text-slate-200 hover:bg-slate-800 transition-all border-b border-slate-800 text-xs font-medium"
      >
        <ArrowLeft className="w-3.5 h-3.5" />
        <img src="/Idearegen_icon.png" alt="IdeaReGen" className="w-3.5 h-3.5 object-contain" />
        <span>Back to Projects Hub</span>
      </button>

      {/* Project title */}
      <div className="px-4 py-3 border-b border-slate-800">
        <p className="text-[10px] text-slate-600 uppercase tracking-wider mb-0.5">Active Project</p>
        <h2 className="text-sm font-semibold text-slate-100 line-clamp-2">
          {project?.title ?? "Untitled Project"}
        </h2>
      </div>

      {/* File search */}
      <div className="px-3 py-2.5 border-b border-slate-800">
        <div className="relative">
          <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-slate-600 pointer-events-none" />
          <input
            id="artifact-search-input"
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search files…"
            className="w-full bg-slate-800 border border-slate-700/60 rounded-lg pl-8 pr-3 py-1.5 text-xs text-slate-200 placeholder-slate-600 focus:outline-none focus:border-indigo-500 transition-colors"
          />
          {search && (
            <button onClick={() => setSearch("")} className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-600 hover:text-slate-300">
              <X className="w-3 h-3" />
            </button>
          )}
        </div>
      </div>

      {/* Drop zone */}
      <div className="px-3 py-2.5 border-b border-slate-800">
        <motion.div
          id="artifact-drop-zone"
          onDragOver={(e) => { e.preventDefault(); setIsDragging(true); }}
          onDragLeave={() => setIsDragging(false)}
          onDrop={handleDrop}
          onClick={() => inputRef.current?.click()}
          animate={{
            borderColor: isDragging ? "#6366f1" : "#1e293b",
            backgroundColor: isDragging ? "rgba(99,102,241,0.07)" : "transparent",
          }}
          className="flex items-center gap-3 px-3 py-3 rounded-xl border-2 border-dashed cursor-pointer transition-colors group"
        >
          <div className="w-7 h-7 rounded-lg bg-indigo-500/10 flex items-center justify-center flex-shrink-0">
            <Upload className={clsx("w-3.5 h-3.5 transition-colors", isDragging ? "text-indigo-400" : "text-slate-600 group-hover:text-indigo-400")} />
          </div>
          <div>
            <p className="text-xs font-medium text-slate-400 group-hover:text-slate-200 transition-colors">
              {isDragging ? "Drop to upload" : "Drop files or click"}
            </p>
            <p className="text-[10px] text-slate-600">.pdf .docx .csv .ipynb .py .png</p>
          </div>
          <input
            ref={inputRef}
            type="file"
            multiple
            accept=".pdf,.docx,.png,.jpg,.jpeg,.txt,.md,.py,.ipynb,.csv,.json,.ts"
            className="hidden"
            onChange={(e) => processFiles(Array.from(e.target.files ?? []))}
          />
        </motion.div>
      </div>

      {/* Artifacts list */}
      <div className="flex-1 min-h-0 overflow-y-auto px-3 py-2 space-y-0.5">
        <p className="text-[10px] text-slate-600 uppercase tracking-wider px-1 mb-1.5">
          {filtered.length} file{filtered.length !== 1 ? "s" : ""}
        </p>
        <AnimatePresence>
          {filtered.length === 0 ? (
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              className="flex flex-col items-center justify-center py-10 text-center gap-2"
            >
              <File className="w-8 h-8 text-slate-700" />
              <p className="text-xs text-slate-600">
                {search ? "No files match your search" : "No files uploaded yet"}
              </p>
            </motion.div>
          ) : (
            filtered.map((artifact) => (
              <motion.div
                key={artifact.id}
                initial={{ opacity: 0, x: -8 }}
                animate={{ opacity: 1, x: 0 }}
                exit={{ opacity: 0, x: -8 }}
                transition={{ duration: 0.16 }}
                className={clsx(
                  "flex items-center gap-2 px-2 py-2 rounded-lg hover:bg-slate-800 group transition-colors",
                  deletingId === artifact.id && "opacity-50 pointer-events-none"
                )}
              >
                <ArtifactIcon type={artifact.fileType} fileName={artifact.fileName} />
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-1.5 min-w-0">
                    <p className="text-xs font-medium text-slate-300 truncate">
                      {artifact.fileName}
                    </p>
                    {deletingId === artifact.id ? (
                      <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full text-[9px] font-medium bg-rose-500/10 text-rose-400 border border-rose-500/20 animate-pulse flex-shrink-0">
                        <Loader2 className="w-2.5 h-2.5 animate-spin" />
                        Deleting…
                      </span>
                    ) : artifact.status === "indexing" ||
                    artifact.status === "parsing" ||
                    artifact.status === "analyzing" ||
                    (artifact.status !== "ready" && artifact.status !== "failed") ? (
                      <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full text-[9px] font-medium bg-amber-500/10 text-amber-300 border border-amber-500/20 animate-pulse flex-shrink-0">
                        <Loader2 className="w-2.5 h-2.5 animate-spin" />
                        Analyzing…
                      </span>
                    ) : artifact.status === "failed" ? (
                      <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full text-[9px] font-medium bg-rose-500/10 text-rose-400 border border-rose-500/20 flex-shrink-0">
                        <AlertCircle className="w-2.5 h-2.5" />
                        Failed
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded-full text-[9px] font-medium bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 flex-shrink-0">
                        <CheckCircle2 className="w-2.5 h-2.5" />
                        Ready
                      </span>
                    )}
                  </div>
                  <p className="text-[10px] text-slate-500">
                    {artifact.fileSize} · {formatDate(artifact.uploadedAt)}
                  </p>
                </div>
                {/* Actions */}
                <div className="flex items-center gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
                  <button
                    id={`preview-artifact-${artifact.id}`}
                    onClick={() => setPreview(artifact)}
                    title="Preview"
                    className="p-1 rounded text-slate-400 hover:text-indigo-400 hover:bg-indigo-500/10 transition-colors"
                  >
                    <Eye className="w-3.5 h-3.5" />
                  </button>
                  <button
                    id={`delete-artifact-${artifact.id}`}
                    onClick={() => handleDelete(artifact.id)}
                    disabled={deletingId === artifact.id}
                    title="Delete file"
                    className="p-1 rounded text-slate-500 hover:text-red-400 hover:bg-red-500/10 transition-colors disabled:opacity-50"
                  >
                    {deletingId === artifact.id ? (
                      <Loader2 className="w-3.5 h-3.5 animate-spin text-rose-400" />
                    ) : (
                      <Trash2 className="w-3.5 h-3.5" />
                    )}
                  </button>
                </div>
              </motion.div>
            ))
          )}
        </AnimatePresence>
      </div>

      {/* Artifact Preview Modal */}
      <ArtifactPreviewModal
        artifact={preview}
        projectId={projectId}
        onClose={() => setPreview(null)}
      />
    </aside>
  );
}
