import { useState, useCallback } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { CheckCircle2, AlertTriangle, Info } from "lucide-react";

export type ToastVariant = "success" | "error" | "info";

interface ToastItem {
  id: string;
  message: string;
  variant: ToastVariant;
}

const ICONS: Record<ToastVariant, React.ReactNode> = {
  success: <CheckCircle2 className="w-4 h-4 text-emerald-400 flex-shrink-0" />,
  error: <AlertTriangle className="w-4 h-4 text-red-400 flex-shrink-0" />,
  info: <Info className="w-4 h-4 text-sky-400 flex-shrink-0" />,
};

const BG: Record<ToastVariant, string> = {
  success: "bg-emerald-900/90 border-emerald-500/40 text-emerald-100",
  error: "bg-red-900/90 border-red-500/40 text-red-100",
  info: "bg-sky-900/90 border-sky-500/40 text-sky-100",
};

// ─── Singleton store via module-level ref ─────────────────────────────────────
type ShowFn = (msg: string, variant?: ToastVariant, ms?: number) => void;
let _show: ShowFn = () => {};
export const toast = {
  show: (msg: string, variant: ToastVariant = "success", ms = 3500) =>
    _show(msg, variant, ms),
  success: (msg: string) => _show(msg, "success", 3500),
  error: (msg: string) => _show(msg, "error", 4000),
  info: (msg: string) => _show(msg, "info", 3500),
};

// ─── Provider ─────────────────────────────────────────────────────────────────
export function ToastProvider() {
  const [toasts, setToasts] = useState<ToastItem[]>([]);

  const remove = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const show = useCallback<ShowFn>((message, variant = "success", ms = 3500) => {
    const id = `toast-${Date.now()}-${Math.random()}`;
    setToasts((prev) => [...prev, { id, message, variant }]);
    setTimeout(() => remove(id), ms);
  }, [remove]);

  // Register globally
  _show = show;

  return (
    <div className="fixed bottom-6 left-1/2 -translate-x-1/2 z-[100] flex flex-col items-center gap-2 pointer-events-none">
      <AnimatePresence>
        {toasts.map((t) => (
          <motion.div
            key={t.id}
            initial={{ opacity: 0, y: 14, scale: 0.95 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 14, scale: 0.95 }}
            transition={{ duration: 0.2, ease: "easeOut" }}
            className={`flex items-center gap-2.5 px-4 py-2.5 rounded-xl border shadow-2xl shadow-black/40 backdrop-blur-md ${BG[t.variant]}`}
          >
            {ICONS[t.variant]}
            <span className="text-sm font-medium">{t.message}</span>
          </motion.div>
        ))}
      </AnimatePresence>
    </div>
  );
}
