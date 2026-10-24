import { useRef, useState } from "react";
import {
  FileCode2,
  FileImage,
  FileSpreadsheet,
  FileText,
  Settings,
  Upload,
  X,
  Cloud,
  Cpu,
  ChevronRight,
  Folder,
} from "lucide-react";
import { motion, AnimatePresence } from "framer-motion";
import { clsx } from "clsx";

export interface UploadedFile {
  id: string;
  name: string;
  size: number;
  type: string;
}

interface ProjectExplorerProps {
  files: UploadedFile[];
  onFilesAdded: (files: UploadedFile[]) => void;
  onFileRemove: (id: string) => void;
}

function getFileIcon(name: string) {
  const ext = name.split(".").pop()?.toLowerCase();
  const cls = "w-4 h-4 flex-shrink-0";
  switch (ext) {
    case "py":
    case "js":
    case "ts":
    case "tsx":
    case "jsx":
      return <FileCode2 className={clsx(cls, "text-yellow-400")} />;
    case "csv":
    case "xlsx":
    case "xls":
      return <FileSpreadsheet className={clsx(cls, "text-green-400")} />;
    case "png":
    case "jpg":
    case "jpeg":
    case "gif":
    case "svg":
      return <FileImage className={clsx(cls, "text-purple-400")} />;
    default:
      return <FileText className={clsx(cls, "text-slate-400")} />;
  }
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export default function ProjectExplorer({
  files,
  onFilesAdded,
  onFileRemove,
}: ProjectExplorerProps) {
  const [isDragging, setIsDragging] = useState(false);
  const [showSettings, setShowSettings] = useState(false);
  const [apiMode, setApiMode] = useState<"cloud" | "local">("cloud");
  const [apiKey, setApiKey] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);

  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(true);
  };

  const handleDragLeave = () => setIsDragging(false);

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
    const droppedFiles = Array.from(e.dataTransfer.files);
    processFiles(droppedFiles);
  };

  const processFiles = (raw: File[]) => {
    const mapped: UploadedFile[] = raw.map((f) => ({
      id: `${f.name}-${Date.now()}-${Math.random()}`,
      name: f.name,
      size: f.size,
      type: f.type,
    }));
    onFilesAdded(mapped);
  };

  return (
    <aside className="flex flex-col h-full bg-slate-900 border-r border-slate-700/60">
      {/* Header */}
      <div className="flex items-center gap-2 px-4 py-3.5 border-b border-slate-700/60">
        <Folder className="w-4 h-4 text-indigo-400" />
        <span className="text-sm font-semibold text-slate-200 tracking-wide">
          Project Explorer
        </span>
      </div>

      {/* Drop Zone */}
      <div className="px-3 pt-3 pb-2">
        <motion.div
          id="drop-zone"
          data-testid="drop-zone"
          onClick={() => inputRef.current?.click()}
          onDragOver={handleDragOver}
          onDragLeave={handleDragLeave}
          onDrop={handleDrop}
          animate={{
            borderColor: isDragging ? "#6366f1" : "#334155",
            backgroundColor: isDragging
              ? "rgba(99,102,241,0.08)"
              : "transparent",
            scale: isDragging ? 1.01 : 1,
          }}
          transition={{ duration: 0.2 }}
          className={clsx(
            "relative flex flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed cursor-pointer",
            "py-6 px-3 text-center transition-all select-none group"
          )}
        >
          <motion.div
            animate={{ y: isDragging ? -3 : 0 }}
            transition={{ duration: 0.2 }}
            className="w-9 h-9 rounded-lg bg-indigo-500/10 flex items-center justify-center"
          >
            <Upload
              className={clsx(
                "w-5 h-5 transition-colors",
                isDragging ? "text-indigo-400" : "text-slate-500 group-hover:text-indigo-400"
              )}
            />
          </motion.div>
          <div>
            <p className="text-xs font-medium text-slate-300">
              {isDragging ? "Release to upload" : "Drop files here"}
            </p>
            <p className="text-[10px] text-slate-500 mt-0.5">.py .csv .png .txt</p>
          </div>
          <input
            ref={inputRef}
            type="file"
            multiple
            className="hidden"
            onChange={(e) => processFiles(Array.from(e.target.files || []))}
          />
        </motion.div>
      </div>

      {/* File List */}
      <div className="flex-1 overflow-y-auto px-3 py-1 space-y-0.5">
        <AnimatePresence>
          {files.length === 0 ? (
            <motion.p
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              className="text-center text-xs text-slate-600 py-6"
            >
              No files yet
            </motion.p>
          ) : (
            files.map((file) => (
              <motion.div
                key={file.id}
                initial={{ opacity: 0, x: -10 }}
                animate={{ opacity: 1, x: 0 }}
                exit={{ opacity: 0, x: -10 }}
                transition={{ duration: 0.18 }}
                className="flex items-center gap-2 px-2 py-1.5 rounded-lg hover:bg-slate-800 group cursor-default"
              >
                {getFileIcon(file.name)}
                <div className="flex-1 min-w-0">
                  <p className="text-xs font-medium text-slate-300 truncate">
                    {file.name}
                  </p>
                  <p className="text-[10px] text-slate-600">
                    {formatSize(file.size)}
                  </p>
                </div>
                <button
                  id={`remove-file-${file.id}`}
                  onClick={() => onFileRemove(file.id)}
                  className="opacity-0 group-hover:opacity-100 transition-opacity text-slate-600 hover:text-red-400"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              </motion.div>
            ))
          )}
        </AnimatePresence>
      </div>

      {/* Settings Panel */}
      <div className="border-t border-slate-700/60">
        <AnimatePresence>
          {showSettings && (
            <motion.div
              initial={{ height: 0, opacity: 0 }}
              animate={{ height: "auto", opacity: 1 }}
              exit={{ height: 0, opacity: 0 }}
              transition={{ duration: 0.25 }}
              className="overflow-hidden"
            >
              <div className="px-4 py-3 space-y-3">
                <p className="text-[10px] font-semibold uppercase tracking-widest text-slate-500">
                  Settings
                </p>

                {/* API Mode Toggle */}
                <div className="flex items-center gap-2">
                  <button
                    id="cloud-api-btn"
                    onClick={() => setApiMode("cloud")}
                    className={clsx(
                      "flex items-center gap-1.5 flex-1 justify-center px-2 py-1.5 rounded-lg text-xs font-medium transition-all",
                      apiMode === "cloud"
                        ? "bg-indigo-600 text-white"
                        : "bg-slate-800 text-slate-400 hover:text-slate-200"
                    )}
                  >
                    <Cloud className="w-3.5 h-3.5" />
                    Cloud API
                  </button>
                  <button
                    id="local-ollama-btn"
                    onClick={() => setApiMode("local")}
                    className={clsx(
                      "flex items-center gap-1.5 flex-1 justify-center px-2 py-1.5 rounded-lg text-xs font-medium transition-all",
                      apiMode === "local"
                        ? "bg-indigo-600 text-white"
                        : "bg-slate-800 text-slate-400 hover:text-slate-200"
                    )}
                  >
                    <Cpu className="w-3.5 h-3.5" />
                    Local Ollama
                  </button>
                </div>

                <AnimatePresence>
                  {apiMode === "cloud" && (
                    <motion.div
                      initial={{ opacity: 0, height: 0 }}
                      animate={{ opacity: 1, height: "auto" }}
                      exit={{ opacity: 0, height: 0 }}
                    >
                      <label className="text-[10px] text-slate-500 mb-1 block">
                        API Key
                      </label>
                      <input
                        id="api-key-input"
                        type="password"
                        value={apiKey}
                        onChange={(e) => setApiKey(e.target.value)}
                        placeholder="sk-..."
                        className="w-full bg-slate-800 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 placeholder-slate-600 focus:outline-none focus:border-indigo-500 transition-colors"
                      />
                    </motion.div>
                  )}
                </AnimatePresence>
              </div>
            </motion.div>
          )}
        </AnimatePresence>

        <button
          id="settings-btn"
          onClick={() => setShowSettings((p) => !p)}
          className="flex items-center gap-2 w-full px-4 py-3 text-slate-500 hover:text-slate-200 hover:bg-slate-800 transition-all"
        >
          <Settings className="w-4 h-4" />
          <span className="text-xs font-medium">Settings</span>
          <ChevronRight
            className={clsx(
              "w-3.5 h-3.5 ml-auto transition-transform duration-200",
              showSettings && "rotate-90"
            )}
          />
        </button>
      </div>
    </aside>
  );
}
