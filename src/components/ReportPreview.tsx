import { useMemo, useState, useCallback } from "react";
import {
  FileText,
  FileDown,
  Download,
  FileType2,
  CheckCircle2,
  Loader2,
} from "lucide-react";
import ReactMarkdown from "react-markdown";
import { motion, AnimatePresence } from "framer-motion";
import { clsx } from "clsx";

// ─── Types ────────────────────────────────────────────────────────────────────

interface ReportPreviewProps {
  content: string;
}

type DownloadState = "idle" | "loading" | "done";

// ─── Toast component ─────────────────────────────────────────────────────────

interface ToastProps {
  message: string;
  visible: boolean;
}

function Toast({ message, visible }: ToastProps) {
  return (
    <AnimatePresence>
      {visible && (
        <motion.div
          initial={{ opacity: 0, y: 12, scale: 0.95 }}
          animate={{ opacity: 1, y: 0, scale: 1 }}
          exit={{ opacity: 0, y: 12, scale: 0.95 }}
          transition={{ duration: 0.22, ease: "easeOut" }}
          className="fixed bottom-6 left-1/2 -translate-x-1/2 z-50 flex items-center gap-2.5 px-4 py-2.5 rounded-xl bg-emerald-900/90 border border-emerald-500/40 shadow-2xl shadow-black/40 backdrop-blur-md"
        >
          <CheckCircle2 className="w-4 h-4 text-emerald-400 flex-shrink-0" />
          <span className="text-sm font-medium text-emerald-100">{message}</span>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

// ─── Helpers ──────────────────────────────────────────────────────────────────

function countWords(text: string): number {
  return text
    .trim()
    .split(/\s+/)
    .filter((w) => w.length > 0).length;
}

function countLines(text: string): number {
  return text.split("\n").length;
}

// ─── Main Component ───────────────────────────────────────────────────────────

export default function ReportPreview({ content }: ReportPreviewProps) {
  const wordCount = useMemo(() => countWords(content), [content]);
  const lineCount = useMemo(() => countLines(content), [content]);

  const [pdfState, setPdfState] = useState<DownloadState>("idle");
  const [wordState, setWordState] = useState<DownloadState>("idle");
  const [toastMsg, setToastMsg] = useState("");
  const [toastVisible, setToastVisible] = useState(false);

  // ── Toast helper ─────────────────────────────────────────────────────────
  const showToast = useCallback((msg: string) => {
    setToastMsg(msg);
    setToastVisible(true);
    setTimeout(() => setToastVisible(false), 3500);
  }, []);

  // ── Export (print) handler ───────────────────────────────────────────────
  const handleExport = () => {
    // In a real Tauri app this would invoke a Rust command to generate PDF.
    window.print();
  };

  // ── PDF download mock ────────────────────────────────────────────────────
  const handleDownloadPDF = useCallback(() => {
    if (pdfState !== "idle") return;
    setPdfState("loading");

    setTimeout(() => {
      // TODO: Connect to FastAPI backend endpoint to receive binary file blob
      // and save using @tauri-apps/api/dialog and @tauri-apps/api/fs.
      // Example:
      //   const blob = await fetch("/api/export/pdf", { method: "POST", body: content }).then(r => r.blob());
      //   const savePath = await save({ defaultPath: "report.pdf", filters: [{ name: "PDF", extensions: ["pdf"] }] });
      //   await writeBinaryFile(savePath, await blob.arrayBuffer());
      setPdfState("done");
      showToast("📄 PDF saved to your Downloads folder");
      setTimeout(() => setPdfState("idle"), 2000);
    }, 1200);
  }, [pdfState, showToast]);

  // ── Word download mock ───────────────────────────────────────────────────
  const handleDownloadWord = useCallback(() => {
    if (wordState !== "idle") return;
    setWordState("loading");

    setTimeout(() => {
      // TODO: Connect to FastAPI backend endpoint to receive binary file blob
      // and save using @tauri-apps/api/dialog and @tauri-apps/api/fs.
      // Example:
      //   const blob = await fetch("/api/export/docx", { method: "POST", body: content }).then(r => r.blob());
      //   const savePath = await save({ defaultPath: "report.docx", filters: [{ name: "Word", extensions: ["docx"] }] });
      //   await writeBinaryFile(savePath, await blob.arrayBuffer());
      setWordState("done");
      showToast("📝 Word document saved to your Downloads folder");
      setTimeout(() => setWordState("idle"), 2000);
    }, 1200);
  }, [wordState, showToast]);

  // ── Button label helpers ─────────────────────────────────────────────────
  const pdfLabel = pdfState === "loading" ? "Exporting…" : pdfState === "done" ? "Saved!" : "Download PDF";
  const wordLabel = wordState === "loading" ? "Exporting…" : wordState === "done" ? "Saved!" : "Download .docx";

  return (
    <section className="flex flex-col h-full bg-slate-900 border-l border-slate-700/60 relative">

      {/* ── Header ─────────────────────────────────────────────────────────── */}
      <div className="flex-shrink-0 border-b border-slate-700/60 bg-slate-900/80 backdrop-blur-sm">

        {/* Row 1: title + stats + primary export */}
        <div className="flex items-center justify-between px-4 py-2.5 gap-2">
          <div className="flex items-center gap-2">
            <FileText className="w-4 h-4 text-indigo-400 flex-shrink-0" />
            <span className="text-sm font-semibold text-slate-200 whitespace-nowrap">
              Report Preview
            </span>
          </div>
          <div className="flex items-center gap-2">
            <div className="hidden xl:flex items-center gap-1.5 text-[10px] text-slate-500">
              <span
                id="word-count-badge"
                className="bg-slate-800 px-2 py-0.5 rounded-md border border-slate-700"
              >
                {wordCount} words
              </span>
              <span className="bg-slate-800 px-2 py-0.5 rounded-md border border-slate-700">
                {lineCount} lines
              </span>
            </div>
            <motion.button
              id="export-print-btn"
              onClick={handleExport}
              whileTap={{ scale: 0.95 }}
              whileHover={{ scale: 1.03 }}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold transition-colors shadow-lg shadow-indigo-500/20 whitespace-nowrap"
            >
              <FileDown className="w-3.5 h-3.5" />
              Export PDF
            </motion.button>
          </div>
        </div>

        {/* Row 2: download buttons (always visible) */}
        <div className="flex items-center gap-2 px-4 pb-2.5 pt-0">
          <span className="text-[10px] text-slate-600 font-medium uppercase tracking-wider mr-1 whitespace-nowrap">
            Save as:
          </span>

          {/* ── Download PDF ghost button ── */}
          <DownloadButton
            id="download-pdf-btn"
            icon={
              pdfState === "loading" ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : pdfState === "done" ? (
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
              ) : (
                <Download className="w-3.5 h-3.5" />
              )
            }
            label={pdfLabel}
            state={pdfState}
            accentClass="border-rose-500/40 text-rose-400 hover:bg-rose-500/10 hover:border-rose-400/60"
            doneClass="border-emerald-500/40 text-emerald-400"
            onClick={handleDownloadPDF}
          />

          {/* ── Download Word ghost button ── */}
          <DownloadButton
            id="download-word-btn"
            icon={
              wordState === "loading" ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : wordState === "done" ? (
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
              ) : (
                <FileType2 className="w-3.5 h-3.5" />
              )
            }
            label={wordLabel}
            state={wordState}
            accentClass="border-sky-500/40 text-sky-400 hover:bg-sky-500/10 hover:border-sky-400/60"
            doneClass="border-emerald-500/40 text-emerald-400"
            onClick={handleDownloadWord}
          />
        </div>
      </div>

      {/* ── Document Paper Area ─────────────────────────────────────────────── */}
      <div className="flex-1 overflow-y-auto bg-slate-950/50 px-4 py-6">
        {content ? (
          <motion.div
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.3 }}
            id="report-document"
            className="mx-auto max-w-2xl bg-white rounded-xl shadow-2xl shadow-black/40 min-h-[calc(100vh-14rem)] px-10 py-12"
          >
            {/* Research paper header decoration */}
            <div className="mb-6 pb-4 border-b-2 border-slate-200">
              <div className="flex items-center justify-between mb-1">
                <div className="flex items-center gap-1.5">
                  <img src="/Idearegen_icon.png" alt="IdeaReGen" className="w-3.5 h-3.5 object-contain" />
                  <span className="text-[9px] uppercase tracking-widest text-slate-500 font-semibold">
                    IdeaReGen - Ideate, Research, Generate
                  </span>
                </div>
                <span className="text-[9px] text-slate-400 font-medium">Draft</span>
              </div>
            </div>

            {/* Rendered Markdown */}
            <div className="prose prose-slate max-w-none" data-testid="markdown-output">
              <ReactMarkdown
                components={{
                  h1: ({ children }) => (
                    <h1 className="text-2xl font-bold text-slate-900 text-center mb-1 mt-0">
                      {children}
                    </h1>
                  ),
                  h2: ({ children }) => (
                    <h2 className="text-base font-bold text-slate-800 uppercase tracking-wide border-b border-slate-200 pb-1 mt-6 mb-2">
                      {children}
                    </h2>
                  ),
                  h3: ({ children }) => (
                    <h3 className="text-sm font-semibold text-slate-700 mt-4 mb-1">
                      {children}
                    </h3>
                  ),
                  p: ({ children }) => (
                    <p className="text-sm text-slate-700 leading-relaxed mb-3 text-justify">
                      {children}
                    </p>
                  ),
                  ul: ({ children }) => (
                    <ul className="list-disc list-inside text-sm text-slate-700 space-y-1 mb-3 ml-4">
                      {children}
                    </ul>
                  ),
                  ol: ({ children }) => (
                    <ol className="list-decimal list-inside text-sm text-slate-700 space-y-1 mb-3 ml-4">
                      {children}
                    </ol>
                  ),
                  li: ({ children }) => (
                    <li className="text-slate-700 leading-relaxed">{children}</li>
                  ),
                  code: ({ children, className }) => {
                    const isBlock = className?.includes("language-");
                    return isBlock ? (
                      <pre className="bg-slate-100 rounded-lg p-4 overflow-x-auto text-xs text-slate-800 mb-3 border border-slate-200">
                        <code>{children}</code>
                      </pre>
                    ) : (
                      <code className="bg-slate-100 text-slate-700 rounded px-1.5 py-0.5 text-xs font-mono">
                        {children}
                      </code>
                    );
                  },
                  blockquote: ({ children }) => (
                    <blockquote className="border-l-4 border-indigo-300 pl-4 italic text-slate-500 my-3">
                      {children}
                    </blockquote>
                  ),
                  strong: ({ children }) => (
                    <strong className="font-semibold text-slate-900">{children}</strong>
                  ),
                  em: ({ children }) => (
                    <em className="italic text-slate-600">{children}</em>
                  ),
                  hr: () => <hr className="my-6 border-slate-200" />,
                  table: ({ children }) => (
                    <div className="overflow-x-auto my-4 rounded-lg border border-slate-200 shadow-sm">
                      <table className="w-full text-left text-xs text-slate-800 border-collapse">
                        {children}
                      </table>
                    </div>
                  ),
                  thead: ({ children }) => (
                    <thead className="bg-slate-100 text-xs font-semibold text-slate-900 border-b border-slate-200">
                      {children}
                    </thead>
                  ),
                  tbody: ({ children }) => (
                    <tbody className="divide-y divide-slate-100">{children}</tbody>
                  ),
                  tr: ({ children }) => (
                    <tr className="hover:bg-slate-50 transition-colors">{children}</tr>
                  ),
                  th: ({ children }) => <th className="px-3 py-2 font-semibold">{children}</th>,
                  td: ({ children }) => <td className="px-3 py-2 leading-relaxed">{children}</td>,
                }}
              >
                {content}
              </ReactMarkdown>
            </div>
          </motion.div>
        ) : (
          <div className="flex flex-col items-center justify-center h-full gap-3 text-center">
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              className="w-14 h-14 rounded-2xl bg-slate-800/60 border border-slate-700/50 flex items-center justify-center"
            >
              <FileText className="w-7 h-7 text-slate-600" />
            </motion.div>
            <p className="text-slate-500 text-sm font-medium">No report yet</p>
            <p className="text-slate-700 text-xs max-w-[200px]">
              Chat with the agent to generate your academic report.
            </p>
          </div>
        )}
      </div>

      {/* ── Toast Notification ─────────────────────────────────────────────── */}
      <Toast message={toastMsg} visible={toastVisible} />
    </section>
  );
}

// ─── Reusable ghost-style download button ─────────────────────────────────────

interface DownloadButtonProps {
  id: string;
  icon: React.ReactNode;
  label: string;
  state: DownloadState;
  accentClass: string;  // idle + hover classes
  doneClass: string;    // done state classes
  onClick: () => void;
}

function DownloadButton({
  id,
  icon,
  label,
  state,
  accentClass,
  doneClass,
  onClick,
}: DownloadButtonProps) {
  return (
    <motion.button
      id={id}
      onClick={onClick}
      disabled={state !== "idle"}
      whileTap={state === "idle" ? { scale: 0.96 } : {}}
      whileHover={state === "idle" ? { scale: 1.02 } : {}}
      className={clsx(
        "flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-xs font-medium transition-all duration-200 whitespace-nowrap",
        // Disabled / loading state
        state === "loading" && "opacity-70 cursor-not-allowed border-slate-600 text-slate-400",
        // Done state
        state === "done" && doneClass,
        // Idle state
        state === "idle" && accentClass,
      )}
    >
      {icon}
      {label}
    </motion.button>
  );
}
