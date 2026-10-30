import { useState, useRef, useEffect, useMemo, useCallback } from "react";
import {
  Send,
  Sparkles,
  Lightbulb,
  BookMarked,
  GitBranch,
  RefreshCw,
  AlertCircle,
  X,
} from "lucide-react";
import { motion, AnimatePresence } from "framer-motion";
import { clsx } from "clsx";
import FormattedMessageContent, { CopyButton } from "./FormattedMessage";
import { useWorkspace } from "../../context/WorkspaceContext";
import { streamChatMessage } from "../../services/chatStream";
import { toast } from "../ui/Toast";
import type { ChatMessage } from "../../types";

const QUICK_PROMPTS = [
  { icon: <BookMarked className="w-3 h-3 text-indigo-400" />, label: "📚 Find related academic papers" },
  { icon: <Sparkles className="w-3 h-3 text-amber-400" />, label: "⚡ Evaluate project novelty" },
  { icon: <GitBranch className="w-3 h-3 text-cyan-400" />, label: "📐 Critique my architecture diagram" },
  { icon: <Lightbulb className="w-3 h-3 text-emerald-400" />, label: "Draft abstract section" },
];

function AgentStatusPill({ status, isStreaming }: { status: string; isStreaming: boolean }) {
  return (
    <div className="flex items-center gap-1.5">
      <span
        className={clsx(
          "inline-block w-1.5 h-1.5 rounded-full",
          isStreaming ? "bg-amber-400 animate-pulse" : "bg-emerald-400"
        )}
      />
      <AnimatePresence mode="wait">
        <motion.span
          key={status}
          initial={{ opacity: 0, x: -4 }}
          animate={{ opacity: 1, x: 0 }}
          exit={{ opacity: 0, x: 4 }}
          transition={{ duration: 0.18 }}
          className={clsx(
            "text-[10px] font-medium",
            isStreaming ? "text-amber-400" : "text-emerald-400"
          )}
        >
          {status}
        </motion.span>
      </AnimatePresence>
    </div>
  );
}

export default function CenterPanel({ projectId }: { projectId: string }) {
  const { messages, addMessage, registerStreamAbort, refreshDocuments } = useWorkspace();

  const [input, setInput] = useState("");
  const [streamingResponse, setStreamingResponse] = useState("");
  const [isStreaming, setIsStreaming] = useState(false);
  const [agentStatus, setAgentStatus] = useState<
    "Idle" | "Consulting project context..." | "Formulating response..." | string
  >("Idle");
  const [lastError, setLastError] = useState<{ message: string; prompt: string } | null>(null);

  const streamingResponseRef = useRef("");
  const abortControllerRef = useRef<AbortController | null>(null);
  const userScrolledUpRef = useRef(false);

  const scrollRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  // Filter messages for current active project
  const projectMessages = useMemo(
    () => messages.filter((m) => m.projectId === projectId || m.project_id === projectId),
    [messages, projectId]
  );

  // Auto-scroll handler
  const handleScroll = () => {
    if (!scrollRef.current) return;
    const { scrollTop, scrollHeight, clientHeight } = scrollRef.current;
    // If distance from bottom is > 80px, the user has actively scrolled up
    const isNearBottom = scrollHeight - scrollTop - clientHeight < 80;
    userScrolledUpRef.current = !isNearBottom;
  };

  const scrollToBottom = useCallback((smooth = true) => {
    if (scrollRef.current && !userScrolledUpRef.current) {
      scrollRef.current.scrollTo({
        top: scrollRef.current.scrollHeight,
        behavior: smooth ? "smooth" : "auto",
      });
    }
  }, []);

  // Auto-scroll whenever messages change
  useEffect(() => {
    scrollToBottom(true);
  }, [projectMessages, scrollToBottom]);

  // Cleanup on unmount or project switch
  useEffect(() => {
    return () => {
      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
        abortControllerRef.current = null;
      }
      registerStreamAbort(null);
    };
  }, [projectId, registerStreamAbort]);

  // Reset stream states when switching projects
  useEffect(() => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    setIsStreaming(false);
    setStreamingResponse("");
    streamingResponseRef.current = "";
    setAgentStatus("Idle");
    setLastError(null);
    userScrolledUpRef.current = false;
  }, [projectId]);

  // Submission Flow
  const handleSendMessage = useCallback(
    async (textToSend: string) => {
      const trimmed = textToSend.trim();
      if (!trimmed || isStreaming) return;

      setLastError(null);
      userScrolledUpRef.current = false;

      // 1. Add user message immediately to the message feed
      const userMsg: ChatMessage = {
        id: `user-${Date.now()}`,
        projectId,
        project_id: projectId,
        role: "user",
        content: trimmed,
        timestamp: new Date().toISOString(),
      };
      addMessage(userMsg);

      // 2. Clear input and set isStreaming = true
      setInput("");
      if (textareaRef.current) {
        textareaRef.current.style.height = "24px";
      }

      setIsStreaming(true);
      setAgentStatus("Consulting project context...");
      setStreamingResponse("");
      streamingResponseRef.current = "";

      // 3. Setup AbortController
      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
      }
      const controller = new AbortController();
      abortControllerRef.current = controller;
      registerStreamAbort(controller);

      // 4. Initiate live SSE stream
      try {
        await streamChatMessage({
          projectId,
          message: trimmed,
          signal: controller.signal,
          onToken: (token: string) => {
            if (!streamingResponseRef.current) {
              setAgentStatus("Formulating response...");
            }
            streamingResponseRef.current += token;
            setStreamingResponse(streamingResponseRef.current);

            // Auto-scroll to bottom on every token unless user scrolled up
            if (!userScrolledUpRef.current && scrollRef.current) {
              scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
            }
          },
          onComplete: () => {
            const fullContent = streamingResponseRef.current.trim();
            if (fullContent) {
              const assistantMsg: ChatMessage = {
                id: `assistant-${Date.now()}`,
                projectId,
                project_id: projectId,
                role: "assistant",
                content: fullContent,
                timestamp: new Date().toISOString(),
              };
              addMessage(assistantMsg);
            }

            setStreamingResponse("");
            streamingResponseRef.current = "";
            setIsStreaming(false);
            setAgentStatus("Idle");
            abortControllerRef.current = null;
            registerStreamAbort(null);
            refreshDocuments(projectId);

            setTimeout(() => {
              if (scrollRef.current) {
                scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
              }
            }, 60);
          },
          onError: (err: Error) => {
            console.error("Agent chat stream error:", err);
            toast.error(err.message || "Failed to stream copilot response");
            setLastError({
              message: err.message || "Error communicating with AI mentor.",
              prompt: trimmed,
            });
            setIsStreaming(false);
            setAgentStatus("Idle");
            abortControllerRef.current = null;
            registerStreamAbort(null);
            refreshDocuments(projectId);
          },
        });
      } catch (err: any) {
        if (!controller.signal.aborted) {
          toast.error(err.message || "Unexpected streaming failure");
          setIsStreaming(false);
          setAgentStatus("Idle");
        }
      }
    },
    [isStreaming, projectId, addMessage, registerStreamAbort, refreshDocuments]
  );

  const handleSend = () => {
    handleSendMessage(input);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  const handleTextareaChange = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
    setInput(e.target.value);
    e.target.style.height = "auto";
    e.target.style.height = Math.min(e.target.scrollHeight, 120) + "px";
  };

  const handleQuickPrompt = (label: string) => {
    if (isStreaming) return;
    setInput(label);
    handleSendMessage(label);
  };

  const handleRetry = () => {
    if (lastError && !isStreaming) {
      const promptToRetry = lastError.prompt;
      setLastError(null);
      handleSendMessage(promptToRetry);
    }
  };

  return (
    <section className="flex flex-col flex-1 min-w-0 min-h-0 h-full bg-slate-900 select-text overflow-hidden">
      {/* ── Header ─────────────────────────────────────────────────────────── */}
      <div className="flex-shrink-0 flex items-center justify-between px-5 py-3 border-b border-slate-800 bg-slate-900/80 backdrop-blur-sm select-none">
        <div className="flex items-center gap-2.5">
          <div className="w-7 h-7 rounded-lg bg-indigo-600/20 border border-indigo-500/30 flex items-center justify-center">
            <img src="/Idearegen_icon.png" alt="IdeaReGen" className="w-4 h-4 object-contain" />
          </div>
          <div>
            <p className="text-sm font-semibold text-slate-100">Consultation & Ideation Copilot</p>
            <AgentStatusPill status={agentStatus} isStreaming={isStreaming} />
          </div>
        </div>
      </div>

      {/* ── Message Feed ───────────────────────────────────────────────────── */}
      <div
        ref={scrollRef}
        id="chat-scroll-area"
        onScroll={handleScroll}
        className="flex-1 min-h-0 overflow-y-auto px-5 py-4 space-y-5 scroll-smooth"
      >
        {projectMessages.length === 0 && !isStreaming && (
          <div className="flex flex-col items-center justify-center h-full text-center gap-4 select-none">
            <motion.div
              initial={{ scale: 0.8, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              transition={{ duration: 0.4 }}
              className="w-16 h-16 rounded-2xl bg-indigo-600/10 border border-indigo-500/20 flex items-center justify-center"
            >
              <img src="/Idearegen_icon.png" alt="IdeaReGen" className="w-10 h-10 object-contain" />
            </motion.div>
            <div>
              <p className="text-slate-300 font-semibold text-sm">Start your consultation</p>
              <p className="text-slate-500 text-xs mt-1 max-w-[320px]">
                Ask the copilot to brainstorm novel directions, critique your architecture, or benchmark against uploaded notes and papers.
              </p>
            </div>
          </div>
        )}

        {/* Existing Persisted Messages */}
        <AnimatePresence initial={false}>
          {projectMessages.map((msg) => {
            if (msg.role === "user") {
              return (
                <motion.div
                  key={msg.id}
                  id={`chat-msg-${msg.id}`}
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0 }}
                  transition={{ duration: 0.2 }}
                  className="flex justify-end w-full"
                >
                  <div className="max-w-[85%] sm:max-w-xl flex flex-col items-end">
                    <div className="bg-indigo-600 text-white rounded-2xl rounded-tr-sm px-4 py-2.5 text-sm leading-relaxed shadow-md shadow-indigo-600/15 select-text">
                      <p className="whitespace-pre-wrap">{msg.content}</p>
                    </div>
                    <span className="text-[10px] text-slate-500 mt-1 select-none pr-1">
                      {new Date(msg.timestamp).toLocaleTimeString([], {
                        hour: "2-digit",
                        minute: "2-digit",
                      })}
                    </span>
                  </div>
                </motion.div>
              );
            }

            // Assistant Reply: Direct full-width canvas rendering without any chat reply box
            return (
              <motion.div
                key={msg.id}
                id={`chat-msg-${msg.id}`}
                initial={{ opacity: 0, y: 10 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0 }}
                transition={{ duration: 0.2 }}
                className="w-full flex flex-col pt-2 pb-6 border-b border-slate-800/80 last:border-b-0"
              >
                {/* Copilot Header & Actions */}
                <div className="flex items-center justify-between pb-3 mb-2 border-b border-slate-800/60 select-none">
                  <div className="flex items-center gap-2">
                    <div className="w-6 h-6 rounded-lg bg-indigo-600/20 border border-indigo-500/30 flex items-center justify-center">
                      <img src="/Idearegen_icon.png" alt="IdeaReGen" className="w-3.5 h-3.5 object-contain" />
                    </div>
                    <span className="text-xs font-semibold text-slate-200">
                      IdeaReGen Copilot
                    </span>
                    <span className="text-[10px] px-2 py-0.5 rounded-full bg-indigo-950/80 border border-indigo-800/60 text-indigo-300 font-medium">
                      Mentor Analysis
                    </span>
                  </div>
                  <div className="flex items-center gap-2.5">
                    <span className="text-[10px] text-slate-500">
                      {new Date(msg.timestamp).toLocaleTimeString([], {
                        hour: "2-digit",
                        minute: "2-digit",
                      })}
                    </span>
                    <CopyButton text={msg.content} label="Copy response" />
                  </div>
                </div>

                {/* Direct Canvas Output Rendering */}
                <div className="w-full min-w-0">
                  <FormattedMessageContent content={msg.content} />
                </div>
              </motion.div>
            );
          })}
        </AnimatePresence>

        {/* Live Streaming Response: Direct Canvas Output */}
        <AnimatePresence>
          {isStreaming && streamingResponse && (
            <motion.div
              id="chat-streaming-canvas"
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              className="w-full flex flex-col pt-2 pb-6 border-b border-slate-800/80"
            >
              <div className="flex items-center justify-between pb-3 mb-2 border-b border-slate-800/60 select-none">
                <div className="flex items-center gap-2">
                  <div className="w-6 h-6 rounded-lg bg-indigo-600/20 border border-indigo-500/30 flex items-center justify-center">
                    <img src="/Idearegen_icon.png" alt="IdeaReGen" className="w-3.5 h-3.5 object-contain" />
                  </div>
                  <span className="text-xs font-semibold text-slate-200">
                    IdeaReGen Copilot
                  </span>
                  <span className="flex items-center gap-1.5 text-[10px] px-2 py-0.5 rounded-full bg-amber-950/60 border border-amber-800/50 text-amber-300 font-medium">
                    <span className="w-1.5 h-1.5 rounded-full bg-amber-400 animate-ping" />
                    {agentStatus}
                  </span>
                </div>
                <div className="flex items-center gap-2">
                  <CopyButton text={streamingResponse} label="Copy draft" />
                </div>
              </div>

              {/* Direct Canvas Output Rendering */}
              <div className="w-full min-w-0">
                <FormattedMessageContent content={streamingResponse} isStreaming={true} />
              </div>
            </motion.div>
          )}
        </AnimatePresence>

        {/* Initial Thinking / Context Retrieval Indicator */}
        <AnimatePresence>
          {isStreaming && !streamingResponse && (
            <motion.div
              id="thinking-indicator"
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0 }}
              className="w-full flex items-center gap-3 py-3 select-none"
            >
              <div className="w-6 h-6 rounded-lg bg-indigo-600/20 border border-indigo-500/30 flex items-center justify-center flex-shrink-0">
                <img src="/Idearegen_icon.png" alt="IdeaReGen" className="w-3.5 h-3.5 object-contain" />
              </div>
              <div className="flex items-center gap-2.5 px-3.5 py-1.5 rounded-full bg-slate-800/70 border border-slate-700/60 text-xs text-indigo-300">
                {[0, 1, 2].map((i) => (
                  <motion.span
                    key={i}
                    className="w-1.5 h-1.5 rounded-full bg-indigo-400 inline-block"
                    animate={{ opacity: [0.3, 1, 0.3], scale: [0.8, 1.1, 0.8] }}
                    transition={{ duration: 1.2, repeat: Infinity, delay: i * 0.25 }}
                  />
                ))}
                <span className="text-xs text-indigo-300 font-medium">
                  {agentStatus}
                </span>
              </div>
            </motion.div>
          )}
        </AnimatePresence>

        {/* Error Notification Card with Retry Option */}
        {lastError && !isStreaming && (
          <motion.div
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            className="flex items-start gap-3 p-3.5 rounded-xl bg-red-950/40 border border-red-500/30 text-xs text-red-200"
          >
            <AlertCircle className="w-4 h-4 text-red-400 flex-shrink-0 mt-0.5" />
            <div className="flex-1 min-w-0">
              <p className="font-semibold text-red-300">Consultation Error</p>
              <p className="text-red-400/90 mt-0.5 break-words">{lastError.message}</p>
            </div>
            <div className="flex items-center gap-2 flex-shrink-0">
              <button
                onClick={handleRetry}
                className="flex items-center gap-1 px-2.5 py-1 rounded-md bg-red-900/60 hover:bg-red-900 border border-red-700/50 text-red-200 transition-colors font-medium"
              >
                <RefreshCw className="w-3 h-3" />
                Retry
              </button>
              <button
                onClick={() => setLastError(null)}
                className="p-1 text-red-400 hover:text-red-200"
                title="Dismiss"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          </motion.div>
        )}
      </div>

      {/* ── Quick Prompts ──────────────────────────────────────────────────── */}
      <div className="flex-shrink-0 px-4 pt-2 pb-0 flex gap-2 overflow-x-auto hide-scrollbar select-none">
        {QUICK_PROMPTS.map((p) => (
          <button
            key={p.label}
            id={`quick-prompt-${p.label.replace(/\s+/g, "-").toLowerCase()}`}
            onClick={() => handleQuickPrompt(p.label)}
            disabled={isStreaming}
            className="flex-shrink-0 flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-slate-800 border border-slate-700 text-xs text-slate-300 hover:text-white hover:border-indigo-500/50 hover:bg-slate-750 transition-all disabled:opacity-40 disabled:cursor-not-allowed shadow-sm"
          >
            {p.icon}
            {p.label}
          </button>
        ))}
      </div>

      {/* ── Input bar ─────────────────────────────────────────────────────── */}
      <div className="flex-shrink-0 px-4 pb-4 pt-2 select-none">
        <div className="flex items-end gap-2 bg-slate-800 border border-slate-700 rounded-2xl px-3 py-2.5 focus-within:border-indigo-500/60 transition-colors shadow-inner">
          <textarea
            ref={textareaRef}
            id="chat-input"
            rows={1}
            value={input}
            onChange={handleTextareaChange}
            onKeyDown={handleKeyDown}
            disabled={isStreaming}
            placeholder={
              isStreaming
                ? "Agent is formulating guidance..."
                : "Ask the copilot anything about your research, methodology, or novelty…"
            }
            className="flex-1 bg-transparent text-sm text-slate-200 placeholder-slate-500 resize-none focus:outline-none max-h-[120px] leading-relaxed disabled:opacity-50 select-text"
            style={{ height: "24px" }}
          />
          <button
            id="send-btn"
            onClick={handleSend}
            disabled={isStreaming || !input.trim()}
            className={clsx(
              "flex-shrink-0 w-8 h-8 rounded-xl flex items-center justify-center transition-all mb-0.5",
              input.trim() && !isStreaming
                ? "bg-indigo-600 hover:bg-indigo-500 text-white shadow-lg shadow-indigo-500/20"
                : "bg-slate-700 text-slate-500 cursor-not-allowed"
            )}
            title={isStreaming ? "Generating response..." : "Send message (Enter)"}
          >
            {isStreaming ? (
              <motion.div
                animate={{ rotate: 360 }}
                transition={{ duration: 1, repeat: Infinity, ease: "linear" }}
                className="w-4 h-4 border-2 border-indigo-400/30 border-t-indigo-400 rounded-full"
              />
            ) : (
              <Send className="w-3.5 h-3.5" />
            )}
          </button>
        </div>
        <p className="text-center text-[10px] text-slate-600 mt-1.5">
          Enter to send · Shift+Enter for new line
        </p>
      </div>
    </section>
  );
}
