import { useRef, useEffect } from "react";
import { Send, Paperclip, BrainCircuit, User } from "lucide-react";
import { motion, AnimatePresence } from "framer-motion";
import { clsx } from "clsx";
import ReactMarkdown from "react-markdown";

export interface ChatMessage {
  id: string;
  role: "user" | "agent";
  content: string;
  timestamp: Date;
}

interface AgentChatProps {
  messages: ChatMessage[];
  isProcessing: boolean;
  agentStatus: string;
  inputValue: string;
  onInputChange: (val: string) => void;
  onSend: () => void;
}

const statusDots = (
  <span className="inline-flex gap-1 items-center">
    {[0, 1, 2].map((i) => (
      <motion.span
        key={i}
        className="inline-block w-1.5 h-1.5 rounded-full bg-indigo-400"
        animate={{ opacity: [0.3, 1, 0.3], scale: [0.8, 1.1, 0.8] }}
        transition={{ duration: 1.2, repeat: Infinity, delay: i * 0.25 }}
      />
    ))}
  </span>
);

export default function AgentChat({
  messages,
  isProcessing,
  agentStatus,
  inputValue,
  onInputChange,
  onSend,
}: AgentChatProps) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  // Auto-scroll when messages change
  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages, isProcessing]);

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      onSend();
    }
  };

  // Auto-resize textarea
  const handleInput = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
    onInputChange(e.target.value);
    const el = e.target;
    el.style.height = "auto";
    el.style.height = Math.min(el.scrollHeight, 120) + "px";
  };

  return (
    <section className="flex flex-col h-full bg-slate-850 relative">
      {/* Header */}
      <div className="flex items-center gap-3 px-5 py-3.5 border-b border-slate-700/60 bg-slate-900/80 backdrop-blur-sm">
        <div className="w-7 h-7 rounded-lg bg-indigo-600/20 border border-indigo-500/30 flex items-center justify-center">
          <BrainCircuit className="w-4 h-4 text-indigo-400" />
        </div>
        <div>
          <h1 className="text-sm font-semibold text-slate-100">Research Agent</h1>
          <div className="flex items-center gap-1.5">
            <span
              className={clsx(
                "inline-block w-1.5 h-1.5 rounded-full",
                isProcessing ? "bg-yellow-400 animate-pulse" : "bg-emerald-400"
              )}
            />
            <span className="text-[10px] text-slate-500">
              {isProcessing ? "Processing…" : "Ready"}
            </span>
          </div>
        </div>
      </div>

      {/* Messages */}
      <div
        ref={scrollRef}
        id="chat-scroll-area"
        className="flex-1 overflow-y-auto px-5 py-4 space-y-5 scroll-smooth"
      >
        {messages.length === 0 && (
          <div className="flex flex-col items-center justify-center h-full gap-4 text-center">
            <motion.div
              initial={{ scale: 0.8, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              transition={{ duration: 0.4 }}
              className="w-16 h-16 rounded-2xl bg-indigo-600/10 border border-indigo-500/20 flex items-center justify-center"
            >
              <BrainCircuit className="w-8 h-8 text-indigo-400" />
            </motion.div>
            <div>
              <p className="text-slate-300 font-semibold text-sm">Start your research</p>
              <p className="text-slate-600 text-xs mt-1 max-w-[240px]">
                Ask the agent about your uploaded files, research ideas, or request a report draft.
              </p>
            </div>
          </div>
        )}

        <AnimatePresence initial={false}>
          {messages.map((msg) => (
            <motion.div
              key={msg.id}
              id={`msg-${msg.id}`}
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.22 }}
              className={clsx("flex gap-3", msg.role === "user" ? "flex-row-reverse" : "flex-row")}
            >
              {/* Avatar */}
              <div
                className={clsx(
                  "w-7 h-7 flex-shrink-0 rounded-full flex items-center justify-center text-xs font-bold",
                  msg.role === "user"
                    ? "bg-indigo-600/30 border border-indigo-500/40"
                    : "bg-slate-700/60 border border-slate-600/40"
                )}
              >
                {msg.role === "user" ? (
                  <User className="w-3.5 h-3.5 text-indigo-300" />
                ) : (
                  <BrainCircuit className="w-3.5 h-3.5 text-slate-300" />
                )}
              </div>

              {/* Bubble */}
              <div
                className={clsx(
                  "max-w-[75%] rounded-2xl px-4 py-3 text-sm leading-relaxed",
                  msg.role === "user"
                    ? "bg-indigo-600 text-white rounded-tr-sm"
                    : "bg-slate-800 text-slate-200 rounded-tl-sm border border-slate-700/50"
                )}
              >
                {msg.role === "agent" ? (
                  <div className="prose prose-sm prose-invert max-w-none">
                    <ReactMarkdown>{msg.content}</ReactMarkdown>
                  </div>
                ) : (
                  <p className="whitespace-pre-wrap">{msg.content}</p>
                )}
                <p
                  className={clsx(
                    "text-[10px] mt-1.5",
                    msg.role === "user" ? "text-indigo-200/60 text-right" : "text-slate-600"
                  )}
                >
                  {msg.timestamp.toLocaleTimeString([], {
                    hour: "2-digit",
                    minute: "2-digit",
                  })}
                </p>
              </div>
            </motion.div>
          ))}
        </AnimatePresence>

        {/* Thinking Indicator */}
        <AnimatePresence>
          {isProcessing && (
            <motion.div
              id="thinking-indicator"
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: 10 }}
              transition={{ duration: 0.2 }}
              className="flex gap-3"
            >
              <div className="w-7 h-7 flex-shrink-0 rounded-full bg-indigo-600/20 border border-indigo-500/30 flex items-center justify-center">
                <BrainCircuit className="w-3.5 h-3.5 text-indigo-400" />
              </div>
              <div className="bg-slate-800 border border-slate-700/50 rounded-2xl rounded-tl-sm px-4 py-3">
                <div className="flex items-center gap-2.5">
                  {statusDots}
                  <AnimatePresence mode="wait">
                    <motion.span
                      key={agentStatus}
                      initial={{ opacity: 0, x: -6 }}
                      animate={{ opacity: 1, x: 0 }}
                      exit={{ opacity: 0, x: 6 }}
                      transition={{ duration: 0.2 }}
                      className="text-xs text-indigo-300 font-medium"
                    >
                      {agentStatus}
                    </motion.span>
                  </AnimatePresence>
                </div>
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </div>

      {/* Input Area */}
      <div className="px-4 pb-4 pt-2">
        <div className="flex items-end gap-2 bg-slate-800 border border-slate-700/60 rounded-2xl px-3 py-2.5 focus-within:border-indigo-500/60 transition-colors">
          <button
            id="attachment-btn"
            className="flex-shrink-0 text-slate-500 hover:text-indigo-400 transition-colors mb-0.5"
            title="Attach file"
          >
            <Paperclip className="w-4.5 h-4.5" />
          </button>
          <textarea
            ref={textareaRef}
            id="chat-input"
            rows={1}
            value={inputValue}
            onChange={handleInput}
            onKeyDown={handleKeyDown}
            placeholder="Ask the agent anything about your research…"
            disabled={isProcessing}
            className="flex-1 bg-transparent text-sm text-slate-200 placeholder-slate-600 resize-none focus:outline-none max-h-[120px] leading-relaxed disabled:opacity-50"
            style={{ height: "24px" }}
          />
          <button
            id="send-btn"
            onClick={onSend}
            disabled={isProcessing || !inputValue.trim()}
            className={clsx(
              "flex-shrink-0 w-8 h-8 rounded-xl flex items-center justify-center transition-all mb-0.5",
              inputValue.trim() && !isProcessing
                ? "bg-indigo-600 hover:bg-indigo-500 text-white shadow-lg shadow-indigo-500/20"
                : "bg-slate-700 text-slate-500 cursor-not-allowed"
            )}
          >
            {isProcessing ? (
              <motion.div
                animate={{ rotate: 360 }}
                transition={{ duration: 1, repeat: Infinity, ease: "linear" }}
                className="w-4 h-4 border-2 border-slate-500/30 border-t-slate-300 rounded-full"
              />
            ) : (
              <Send className="w-3.5 h-3.5" />
            )}
          </button>
        </div>
        <p className="text-center text-[10px] text-slate-700 mt-2">
          Shift+Enter for new line · Enter to send
        </p>
      </div>
    </section>
  );
}
