import React, { useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Cloud,
  Cpu,
  Download,
  ExternalLink,
  Layers,
  RefreshCw,
  Terminal,
  X,
} from "lucide-react";
import { OllamaHealthStatus, switchBackendMode } from "../../services/ollamaHealth";

interface OllamaSetupModalProps {
  isOpen: boolean;
  onClose: () => void;
  healthStatus: OllamaHealthStatus | null;
  onRecheck: () => void;
  isChecking: boolean;
  onModeChanged?: (mode: "cloud" | "local") => void;
}

export const OllamaSetupModal: React.FC<OllamaSetupModalProps> = ({
  isOpen,
  onClose,
  healthStatus,
  onRecheck,
  isChecking,
  onModeChanged,
}) => {
  const [switching, setSwitching] = useState(false);
  const [switchFeedback, setSwitchFeedback] = useState<string | null>(null);

  if (!isOpen) return null;

  const handleSwitchToCloud = async () => {
    setSwitching(true);
    setSwitchFeedback(null);
    try {
      const res = await switchBackendMode("cloud");
      if (res.success) {
        setSwitchFeedback("Successfully switched to Cloud Mode (Gemini/Groq).");
        if (onModeChanged) onModeChanged("cloud");
        setTimeout(() => {
          onClose();
        }, 1200);
      } else {
        setSwitchFeedback(res.message || "Failed to switch backend mode.");
      }
    } catch (e) {
      setSwitchFeedback(e instanceof Error ? e.message : "Error switching mode");
    } finally {
      setSwitching(false);
    }
  };

  const isOffline = !healthStatus?.isReachable;
  const missingText = healthStatus?.isReachable && !healthStatus?.hasTextModel;
  const missingVision = healthStatus?.isReachable && !healthStatus?.hasVisionModel;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/75 backdrop-blur-sm animate-fade-in">
      <div className="relative w-full max-w-2xl bg-slate-900 border border-slate-800 rounded-2xl shadow-2xl overflow-hidden flex flex-col max-h-[90vh]">
        {/* Modal Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-slate-800 bg-slate-950/60">
          <div className="flex items-center gap-3">
            <div className="p-2 bg-indigo-500/10 border border-indigo-500/20 rounded-lg text-indigo-400">
              <Cpu className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-lg font-semibold text-slate-100 flex items-center gap-2">
                Offline AI Setup
                <span className="text-xs px-2 py-0.5 rounded-full bg-slate-800 text-slate-400 font-mono">
                  16 GB RAM Optimized
                </span>
              </h2>
              <p className="text-xs text-slate-400">
                Configure local Ollama for privacy-first, zero-cloud synthesis.
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 text-slate-400 hover:text-slate-200 hover:bg-slate-800 rounded-lg transition-colors"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Modal Body */}
        <div className="p-6 space-y-5 overflow-y-auto custom-scrollbar">
          {/* Status Banner */}
          {isOffline ? (
            <div className="p-3.5 bg-rose-950/40 border border-rose-800/60 rounded-xl flex items-start gap-3 text-rose-200">
              <AlertTriangle className="w-5 h-5 text-rose-400 shrink-0 mt-0.5" />
              <div className="text-xs">
                <span className="font-semibold block text-rose-300">
                  Ollama Service Offline
                </span>
                Could not connect to <code className="bg-rose-950/60 px-1 py-0.5 rounded">http://localhost:11434</code>. 
                Please ensure the Ollama desktop app is installed and running.
              </div>
            </div>
          ) : missingText ? (
            <div className="p-3.5 bg-amber-950/40 border border-amber-800/60 rounded-xl flex items-start gap-3 text-amber-200">
              <AlertTriangle className="w-5 h-5 text-amber-400 shrink-0 mt-0.5" />
              <div className="text-xs">
                <span className="font-semibold block text-amber-300">
                  Reasoning Model Missing
                </span>
                Ollama is running, but the recommended 4-bit SLM (<code className="bg-amber-950/60 px-1 py-0.5 rounded">qwen2.5:3b</code>) is not downloaded.
              </div>
            </div>
          ) : (
            <div className="p-3.5 bg-emerald-950/40 border border-emerald-800/60 rounded-xl flex items-start gap-3 text-emerald-200">
              <CheckCircle2 className="w-5 h-5 text-emerald-400 shrink-0 mt-0.5" />
              <div className="text-xs">
                <span className="font-semibold block text-emerald-300">
                  Ollama Connected (v{healthStatus?.version})
                </span>
                {missingVision
                  ? "Text model available. Moondream vision model can be installed for diagram analysis."
                  : "All local reasoning and vision models are ready for offline execution."}
              </div>
            </div>
          )}

          {/* Quick Setup Checklist */}
          <div className="space-y-3">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
              <Layers className="w-4 h-4 text-slate-400" /> Setup Instructions
            </h3>

            {/* Step 1: Install Ollama */}
            <div className="p-3 bg-slate-950/50 border border-slate-800 rounded-xl flex items-center justify-between">
              <div className="flex items-center gap-3">
                <div className="w-6 h-6 rounded-full bg-slate-800 text-slate-300 flex items-center justify-center text-xs font-bold shrink-0">
                  1
                </div>
                <div>
                  <div className="text-xs font-medium text-slate-200">
                    Download & Install Ollama
                  </div>
                  <div className="text-[11px] text-slate-400">
                    Official Windows installer with background service
                  </div>
                </div>
              </div>
              <a
                href="https://ollama.com/download"
                target="_blank"
                rel="noreferrer"
                className="flex items-center gap-1.5 px-3 py-1.5 bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs font-medium rounded-lg transition-colors"
              >
                <Download className="w-3.5 h-3.5" />
                <span>ollama.com</span>
                <ExternalLink className="w-3 h-3 text-slate-400" />
              </a>
            </div>

            {/* Step 2: Pull Text SLM */}
            <div className="p-3 bg-slate-950/50 border border-slate-800 rounded-xl space-y-1.5">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <div className="w-6 h-6 rounded-full bg-slate-800 text-slate-300 flex items-center justify-center text-xs font-bold shrink-0">
                    2
                  </div>
                  <div className="text-xs font-medium text-slate-200">
                    Pull Reasoning Model (qwen2.5:3b)
                  </div>
                </div>
                {healthStatus?.hasTextModel && (
                  <span className="flex items-center gap-1 text-[11px] text-emerald-400 font-medium bg-emerald-950/50 px-2 py-0.5 rounded border border-emerald-800/50">
                    <CheckCircle2 className="w-3 h-3" /> Ready
                  </span>
                )}
              </div>
              <div className="bg-slate-900 border border-slate-800/80 rounded-lg p-2 font-mono text-[11px] text-indigo-300 flex items-center justify-between">
                <span>ollama run qwen2.5:3b</span>
                <Terminal className="w-3.5 h-3.5 text-slate-500" />
              </div>
            </div>

            {/* Step 3: Pull Vision Model */}
            <div className="p-3 bg-slate-950/50 border border-slate-800 rounded-xl space-y-1.5">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <div className="w-6 h-6 rounded-full bg-slate-800 text-slate-300 flex items-center justify-center text-xs font-bold shrink-0">
                    3
                  </div>
                  <div className="text-xs font-medium text-slate-200">
                    Pull Diagram Vision Model (moondream)
                  </div>
                </div>
                {healthStatus?.hasVisionModel && (
                  <span className="flex items-center gap-1 text-[11px] text-emerald-400 font-medium bg-emerald-950/50 px-2 py-0.5 rounded border border-emerald-800/50">
                    <CheckCircle2 className="w-3 h-3" /> Ready
                  </span>
                )}
              </div>
              <div className="bg-slate-900 border border-slate-800/80 rounded-lg p-2 font-mono text-[11px] text-indigo-300 flex items-center justify-between">
                <span>ollama run moondream</span>
                <Terminal className="w-3.5 h-3.5 text-slate-500" />
              </div>
            </div>
          </div>

          {/* Sequential RAM Callout */}
          <div className="p-3 bg-indigo-950/20 border border-indigo-900/40 rounded-xl text-[11px] text-slate-300 leading-relaxed">
            <strong className="text-indigo-300 block mb-0.5">Hardware-Conscious Sequential Memory Controller:</strong>
            IdeaReGen enforces sequential RAM eviction (<code className="text-indigo-300">keep_alive: 0</code>), caps text context to 2048 tokens, and limits CPU threads to 4 cores so your 16 GB i5 avoids Out-Of-Memory thrashing.
          </div>

          {switchFeedback && (
            <div className="text-xs text-center p-2 rounded bg-slate-800/80 text-indigo-300 font-medium">
              {switchFeedback}
            </div>
          )}
        </div>

        {/* Modal Footer Actions */}
        <div className="flex items-center justify-between px-6 py-4 border-t border-slate-800 bg-slate-950/60">
          <button
            onClick={onClose}
            className="px-3.5 py-2 text-xs font-medium text-slate-400 hover:text-slate-200 hover:bg-slate-800/80 rounded-lg transition-colors"
          >
            Dismiss / Stay Local
          </button>

          <div className="flex items-center gap-2.5">
            <button
              onClick={onRecheck}
              disabled={isChecking}
              className="flex items-center gap-1.5 px-3.5 py-2 text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-200 rounded-lg border border-slate-700 transition-colors disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${isChecking ? "animate-spin" : ""}`} />
              <span>Retry Check</span>
            </button>

            <button
              onClick={handleSwitchToCloud}
              disabled={switching}
              className="flex items-center gap-1.5 px-4 py-2 text-xs font-medium bg-indigo-600 hover:bg-indigo-500 text-white rounded-lg shadow-lg shadow-indigo-600/20 transition-all disabled:opacity-50"
            >
              <Cloud className="w-3.5 h-3.5" />
              <span>{switching ? "Switching..." : "Switch to Cloud Mode"}</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};

