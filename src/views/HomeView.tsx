import { useState, useMemo } from "react";
import {
  Plus,
  Search,
  BookOpen,
  FileText,
  Wifi,
  WifiOff,
  Trash2,
  Clock,
  PaperclipIcon,
  Tag,
  ArrowRight,
  SlidersHorizontal,
  Loader2,
} from "lucide-react";
import { motion, AnimatePresence } from "framer-motion";
import { clsx } from "clsx";
import { useWorkspace } from "../context/WorkspaceContext";
import Modal from "../components/ui/Modal";
import { toast } from "../components/ui/Toast";
import type { Project } from "../types";

// ─── Helpers ──────────────────────────────────────────────────────────────────

function formatDate(iso: string) {
  try {
    return new Date(iso).toLocaleDateString("en-US", {
      month: "short",
      day: "numeric",
      year: "numeric",
    });
  } catch {
    return "Recent";
  }
}

function formatRelativeTime(iso: string) {
  try {
    const diffMs = Date.now() - new Date(iso).getTime();
    const diffHours = Math.floor(diffMs / (1000 * 60 * 60));
    if (diffHours < 1) return "Active just now";
    if (diffHours < 24) return `Active ${diffHours}h ago`;
    const diffDays = Math.floor(diffHours / 24);
    if (diffDays === 1) return "Active yesterday";
    if (diffDays < 7) return `Active ${diffDays}d ago`;
    return `Active ${formatDate(iso)}`;
  } catch {
    return "Active recently";
  }
}

const PRESET_TAGS = [
  "Robotics",
  "Machine Learning",
  "IoT",
  "Computer Vision",
  "NLP",
  "Cybersecurity",
  "Bioinformatics",
  "Edge AI",
];

// ─── Project Card ─────────────────────────────────────────────────────────────

function ProjectCard({ project }: { project: Project }) {
  const { selectProject, deleteProject } = useWorkspace();
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);

  const handleDelete = async (e: React.MouseEvent) => {
    e.stopPropagation();
    if (!confirmDelete) {
      setConfirmDelete(true);
      return;
    }
    if (isDeleting) return;
    setIsDeleting(true);
    try {
      await deleteProject(project.id);
    } finally {
      setIsDeleting(false);
    }
  };

  return (
    <motion.div
      layout
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, scale: 0.95 }}
      transition={{ duration: 0.22 }}
      onClick={() => !isDeleting && selectProject(project.id)}
      className={clsx(
        "group relative flex flex-col justify-between p-5 rounded-2xl bg-slate-900 border border-slate-800/80 hover:border-indigo-500/50 hover:bg-slate-800/60 cursor-pointer transition-all duration-200 hover:shadow-xl hover:shadow-indigo-500/5 min-h-[220px]",
        isDeleting && "opacity-50 pointer-events-none"
      )}
    >
      <div>
        {/* Type badge + Delete button */}
        <div className="flex items-center justify-between gap-2 mb-3">
          <span
            className={clsx(
              "inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[10px] font-semibold uppercase tracking-wider",
              project.targetType === "ieee"
                ? "bg-violet-500/10 text-violet-300 border border-violet-500/25"
                : "bg-sky-500/10 text-sky-300 border border-sky-500/25"
            )}
          >
            {project.targetType === "ieee" ? (
              <BookOpen className="w-3 h-3 text-violet-400" />
            ) : (
              <FileText className="w-3 h-3 text-sky-400" />
            )}
            {project.targetType === "ieee" ? "Research Paper" : "Project Report"}
          </span>

          <button
            id={`delete-project-${project.id}`}
            onClick={handleDelete}
            disabled={isDeleting}
            onBlur={() => !isDeleting && setConfirmDelete(false)}
            title={confirmDelete ? "Click again to confirm" : "Delete project"}
            className={clsx(
              "flex items-center gap-1 px-2 py-1 rounded-lg text-[10px] font-medium transition-all",
              isDeleting
                ? "bg-rose-500/20 text-rose-300 border border-rose-500/40 opacity-100"
                : confirmDelete
                ? "bg-rose-500/20 text-rose-300 border border-rose-500/40 opacity-100"
                : "text-slate-500 hover:text-rose-400 hover:bg-rose-500/10 opacity-0 group-hover:opacity-100"
            )}
          >
            {isDeleting ? (
              <>
                <Loader2 className="w-3 h-3 animate-spin text-rose-400" />
                <span>Deleting…</span>
              </>
            ) : (
              <>
                <Trash2 className="w-3 h-3" />
                {confirmDelete ? "Confirm?" : ""}
              </>
            )}
          </button>
        </div>

        {/* Title */}
        <h3 className="text-base font-semibold text-slate-100 line-clamp-2 group-hover:text-white transition-colors leading-snug">
          {project.title}
        </h3>

        {/* Description */}
        {project.description && (
          <p className="text-xs text-slate-400 mt-1.5 line-clamp-2 leading-relaxed">
            {project.description}
          </p>
        )}

        {/* Domain Tags */}
        {project.tags && project.tags.length > 0 && (
          <div className="flex flex-wrap gap-1.5 mt-3">
            {project.tags.slice(0, 3).map((tag) => (
              <span
                key={tag}
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-slate-800 border border-slate-700/60 text-[10px] text-slate-400"
              >
                <Tag className="w-2.5 h-2.5 text-indigo-400" />
                {tag}
              </span>
            ))}
            {project.tags.length > 3 && (
              <span className="px-1.5 py-0.5 rounded text-[10px] text-slate-500">
                +{project.tags.length - 3}
              </span>
            )}
          </div>
        )}
      </div>

      {/* Footer metadata */}
      <div className="flex items-center justify-between text-[10px] text-slate-500 mt-4 pt-3 border-t border-slate-800/80">
        <div className="flex items-center gap-3">
          <span className="flex items-center gap-1" title={`Created ${formatDate(project.createdAt)}`}>
            <Clock className="w-3 h-3 text-slate-600" />
            {formatRelativeTime(project.lastActive || project.createdAt)}
          </span>
          <span className="flex items-center gap-1">
            <PaperclipIcon className="w-3 h-3 text-slate-600" />
            {project.artifactCount} files
          </span>
          <span className="flex items-center gap-1">
            <FileText className="w-3 h-3 text-slate-600" />
            {project.documentCount} docs
          </span>
        </div>

        <div className="flex items-center text-indigo-400 opacity-0 group-hover:opacity-100 transition-opacity font-medium">
          <span>Open</span>
          <ArrowRight className="w-3 h-3 ml-1" />
        </div>
      </div>

      {/* Gradient hover highlight */}
      <div className="absolute inset-0 rounded-2xl bg-gradient-to-br from-indigo-500/0 via-transparent to-violet-500/0 group-hover:from-indigo-500/5 group-hover:to-violet-500/5 transition-all duration-300 pointer-events-none" />
    </motion.div>
  );
}

// ─── Create Project Modal ─────────────────────────────────────────────────────

function CreateProjectModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { createProject } = useWorkspace();
  const [title, setTitle] = useState("");
  const [targetType, setTargetType] = useState<"report" | "ieee">("report");
  const [description, setDescription] = useState("");
  const [selectedTags, setSelectedTags] = useState<string[]>([]);
  const [customTagInput, setCustomTagInput] = useState("");
  const [isCreating, setIsCreating] = useState(false);

  const togglePresetTag = (tag: string) => {
    setSelectedTags((prev) =>
      prev.includes(tag) ? prev.filter((t) => t !== tag) : [...prev, tag]
    );
  };

  const handleAddCustomTag = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && customTagInput.trim()) {
      e.preventDefault();
      const trimmed = customTagInput.trim();
      if (!selectedTags.includes(trimmed)) {
        setSelectedTags((prev) => [...prev, trimmed]);
      }
      setCustomTagInput("");
    }
  };

  const removeTag = (tag: string) => {
    setSelectedTags((prev) => prev.filter((t) => t !== tag));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim() || isCreating) return;

    setIsCreating(true);
    try {
      await createProject({
        title: title.trim(),
        targetType,
        description: description.trim(),
        tags: selectedTags,
      });

      toast.success(`Project "${title.trim()}" created!`);
      onClose();
      setTitle("");
      setDescription("");
      setSelectedTags([]);
      setCustomTagInput("");
    } finally {
      setIsCreating(false);
    }
  };

  return (
    <Modal open={open} onClose={onClose} title="Create New Project" maxWidth="max-w-xl">
      <div className="flex items-center gap-3.5 pb-3.5 mb-4 border-b border-slate-800">
        <div className="w-12 h-12 rounded-xl overflow-hidden border border-slate-700/80 bg-white shadow-md flex-shrink-0 flex items-center justify-center p-1">
          <img src="/IdeaReGen_logo.png" alt="IdeaReGen Logo" className="w-full h-full object-contain" />
        </div>
        <div>
          <h3 className="text-sm font-bold text-slate-100">Launch a New Workspace</h3>
          <p className="text-xs text-slate-400">Ideate, aggregate research literature, and synthesize academic deliverables.</p>
        </div>
      </div>
      <form onSubmit={handleSubmit} className="space-y-4">
        {/* Project Title */}
        <div>
          <label className="block text-xs font-medium text-slate-300 mb-1.5">
            Project Title <span className="text-rose-400">*</span>
          </label>
          <input
            id="project-title-input"
            type="text"
            autoFocus
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="e.g., Autonomous Drone Swarm, Physics Sensor Lab"
            className="w-full bg-slate-800 border border-slate-700 rounded-xl px-3.5 py-2.5 text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:border-indigo-500 transition-colors"
          />
        </div>

        {/* Target Deliverable Selector */}
        <div>
          <label className="block text-xs font-medium text-slate-300 mb-1.5">
            Primary Target Deliverable
          </label>
          <div className="grid grid-cols-2 gap-2.5">
            <button
              type="button"
              id="target-type-report"
              onClick={() => setTargetType("report")}
              className={clsx(
                "flex items-center gap-2.5 px-3.5 py-3 rounded-xl border text-xs font-medium transition-all text-left",
                targetType === "report"
                  ? "bg-sky-500/15 border-sky-500/60 text-sky-200 shadow-md shadow-sky-500/10"
                  : "bg-slate-800 border-slate-700 text-slate-400 hover:border-slate-600"
              )}
            >
              <FileText className="w-4 h-4 text-sky-400 flex-shrink-0" />
              <div>
                <p className="font-semibold text-slate-200">Project Report</p>
                <p className="text-[10px] text-slate-400 mt-0.5">Software & Engineering format</p>
              </div>
            </button>

            <button
              type="button"
              id="target-type-ieee"
              onClick={() => setTargetType("ieee")}
              className={clsx(
                "flex items-center gap-2.5 px-3.5 py-3 rounded-xl border text-xs font-medium transition-all text-left",
                targetType === "ieee"
                  ? "bg-violet-500/15 border-violet-500/60 text-violet-200 shadow-md shadow-violet-500/10"
                  : "bg-slate-800 border-slate-700 text-slate-400 hover:border-slate-600"
              )}
            >
              <BookOpen className="w-4 h-4 text-violet-400 flex-shrink-0" />
              <div>
                <p className="font-semibold text-slate-200">Research Paper</p>
                <p className="text-[10px] text-slate-400 mt-0.5">Academic two-column standard</p>
              </div>
            </button>
          </div>
        </div>

        {/* Description / Scope */}
        <div>
          <label className="block text-xs font-medium text-slate-300 mb-1.5">
            Description / Domain Scope <span className="text-slate-500">(optional)</span>
          </label>
          <textarea
            id="project-description-input"
            rows={2}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Brief summary of research objectives, methodologies, or lab goals…"
            className="w-full bg-slate-800 border border-slate-700 rounded-xl px-3.5 py-2.5 text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:border-indigo-500 transition-colors resize-none"
          />
        </div>

        {/* Domain Tags */}
        <div>
          <label className="block text-xs font-medium text-slate-300 mb-1.5">
            Domain Tags & Keywords <span className="text-slate-500">(e.g., Robotics, ML, IoT)</span>
          </label>

          {/* Quick preset chips */}
          <div className="flex flex-wrap gap-1.5 mb-2">
            {PRESET_TAGS.map((tag) => {
              const active = selectedTags.includes(tag);
              return (
                <button
                  key={tag}
                  type="button"
                  onClick={() => togglePresetTag(tag)}
                  className={clsx(
                    "px-2.5 py-1 rounded-lg text-[11px] font-medium transition-all flex items-center gap-1",
                    active
                      ? "bg-indigo-600 text-white border border-indigo-500"
                      : "bg-slate-800 text-slate-400 border border-slate-700 hover:border-slate-600 hover:text-slate-200"
                  )}
                >
                  <span>{active ? "✓" : "+"}</span>
                  {tag}
                </button>
              );
            })}
          </div>

          {/* Custom tag input + active tag pills */}
          <div className="flex items-center gap-2">
            <input
              type="text"
              value={customTagInput}
              onChange={(e) => setCustomTagInput(e.target.value)}
              onKeyDown={handleAddCustomTag}
              placeholder="Type custom tag & press Enter…"
              className="flex-1 bg-slate-800 border border-slate-700 rounded-xl px-3 py-1.5 text-xs text-slate-200 placeholder-slate-500 focus:outline-none focus:border-indigo-500 transition-colors"
            />
          </div>

          {selectedTags.length > 0 && (
            <div className="flex flex-wrap gap-1.5 mt-2">
              {selectedTags.map((tag) => (
                <span
                  key={tag}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-indigo-500/20 text-indigo-300 border border-indigo-500/40 text-xs"
                >
                  #{tag}
                  <button
                    type="button"
                    onClick={() => removeTag(tag)}
                    className="hover:text-rose-400 ml-0.5"
                  >
                    ×
                  </button>
                </span>
              ))}
            </div>
          )}
        </div>

        {/* Modal Actions */}
        <div className="flex items-center justify-end gap-2.5 pt-3 border-t border-slate-800">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 rounded-xl border border-slate-700 text-xs font-medium text-slate-400 hover:text-slate-200 hover:border-slate-600 transition-colors"
          >
            Cancel
          </button>
          <button
            id="create-project-submit-btn"
            type="submit"
            disabled={!title.trim() || isCreating}
            className={clsx(
              "px-5 py-2 rounded-xl text-xs font-semibold transition-all flex items-center gap-1.5 shadow-lg",
              title.trim() && !isCreating
                ? "bg-indigo-600 hover:bg-indigo-500 text-white shadow-indigo-500/25 cursor-pointer"
                : "bg-slate-800 text-slate-500 border border-slate-700/60 cursor-not-allowed"
            )}
          >
            {isCreating ? (
              <>
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                <span>Creating workspace…</span>
              </>
            ) : (
              <>
                <Plus className="w-3.5 h-3.5" />
                <span>Create Project</span>
              </>
            )}
          </button>
        </div>
      </form>
    </Modal>
  );
}

// ─── Home View ────────────────────────────────────────────────────────────────

type FilterType = "all" | "report" | "ieee";

export default function HomeView() {
  const {
    projects,
    isBackendOnline,
    searchQuery,
    setSearchQuery,
  } = useWorkspace();
  const [filterType, setFilterType] = useState<FilterType>("all");
  const [createOpen, setCreateOpen] = useState(false);

  // Counts for filter pills
  const counts = useMemo(() => {
    return {
      all: projects.length,
      report: projects.filter((p) => p.targetType === "report" || p.target_type === "report").length,
      ieee: projects.filter((p) => p.targetType === "ieee" || p.target_type === "ieee").length,
    };
  }, [projects]);

  // Client-side search & filtering
  const filteredProjects = useMemo(() => {
    return projects.filter((p) => {
      // Type filter
      const pType = p.target_type || p.targetType || "report";
      if (filterType !== "all" && pType !== filterType) {
        return false;
      }
      // Search term
      if (!searchQuery.trim()) return true;
      const q = searchQuery.toLowerCase();
      const inTitle = p.title.toLowerCase().includes(q);
      const inDesc = p.description?.toLowerCase().includes(q);
      const inTags = p.tags?.some((t) => t.toLowerCase().includes(q));
      return inTitle || inDesc || inTags;
    });
  }, [projects, searchQuery, filterType]);

  return (
    <div className="flex flex-col h-full min-h-0 bg-slate-950 text-slate-100 overflow-y-auto">
      {/* ── Header ────────────────────────────────────────────────────────── */}
      <header className="sticky top-0 z-30 flex items-center justify-between px-8 py-4 bg-slate-950/80 backdrop-blur-md border-b border-slate-800/80">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-gradient-to-tr from-indigo-600/30 via-indigo-500/20 to-violet-500/30 border border-indigo-500/30 flex items-center justify-center shadow-lg shadow-indigo-500/20 p-1">
            <img src="/Idearegen_icon.png" alt="IdeaReGen Icon" className="w-6 h-6 object-contain" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-sm font-bold text-slate-100 tracking-tight">
                IdeaReGen
              </h1>
              <span className="px-1.5 py-0.5 rounded text-[9px] font-semibold bg-indigo-500/10 text-indigo-400 border border-indigo-500/20">
                v0.1.0
              </span>
            </div>
            <p className="text-[11px] text-slate-400 mt-0.5 font-medium">
              IdeaReGen - Ideate, Research, Generate
            </p>
          </div>
        </div>

        <div className="flex items-center gap-3">
          {/* Backend Status Badge */}
          <div
            className={clsx(
              "flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-medium border transition-colors",
              isBackendOnline
                ? "bg-emerald-500/10 text-emerald-400 border-emerald-500/20"
                : "bg-slate-900 text-slate-400 border-slate-800"
            )}
          >
            {isBackendOnline ? (
              <Wifi className="w-3.5 h-3.5 text-emerald-400" />
            ) : (
              <WifiOff className="w-3.5 h-3.5 text-slate-500" />
            )}
            <span>{isBackendOnline ? "Online" : "Offline"}</span>
          </div>

          {/* "+ Create New Project" Primary Button */}
          <motion.button
            id="create-project-btn"
            onClick={() => setCreateOpen(true)}
            whileHover={{ scale: 1.02 }}
            whileTap={{ scale: 0.98 }}
            className="flex items-center gap-2 px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold transition-colors shadow-lg shadow-indigo-500/20"
          >
            <Plus className="w-4 h-4" />
            <span>Create New Project</span>
          </motion.button>
        </div>
      </header>

      {/* ── Main Project Hub Content ──────────────────────────────────────── */}
      <main className="flex-1 px-8 py-8 max-w-6xl mx-auto w-full">
        {/* Controls Toolbar: Title, Filter Chips, Search Input */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-7">
          <div>
            <h2 className="text-xl font-bold text-slate-100 tracking-tight flex items-center gap-2">
              <span>Your Research Projects</span>
              <span className="text-xs font-medium px-2 py-0.5 rounded-full bg-slate-800 text-slate-400 border border-slate-700/60">
                {counts.all}
              </span>
            </h2>
            <p className="text-xs text-slate-500 mt-1">
              Select an ongoing study or launch a new workspace to synthesize artifacts.
            </p>
          </div>

          {/* Search bar */}
          <div className="relative w-full sm:w-72">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-500 pointer-events-none" />
            <input
              id="project-search-input"
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search by title, tag, or description…"
              className="w-full bg-slate-900 border border-slate-800 rounded-xl pl-9 pr-3.5 py-2 text-xs text-slate-200 placeholder-slate-500 focus:outline-none focus:border-indigo-500 transition-colors"
            />
          </div>
        </div>

        {/* Filter Chips Toolbar */}
        <div className="flex items-center gap-2 mb-6 border-b border-slate-800/80 pb-4">
          <button
            id="filter-chip-all"
            onClick={() => setFilterType("all")}
            className={clsx(
              "flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-medium transition-all",
              filterType === "all"
                ? "bg-indigo-600 text-white shadow-md shadow-indigo-500/20"
                : "bg-slate-900 text-slate-400 hover:text-slate-200 hover:bg-slate-800 border border-slate-800"
            )}
          >
            <span>All Projects</span>
            <span
              className={clsx(
                "px-1.5 py-0.2 rounded-full text-[10px]",
                filterType === "all" ? "bg-indigo-500 text-white" : "bg-slate-800 text-slate-500"
              )}
            >
              {counts.all}
            </span>
          </button>

          <button
            id="filter-chip-reports"
            onClick={() => setFilterType("report")}
            className={clsx(
              "flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-medium transition-all",
              filterType === "report"
                ? "bg-sky-600 text-white shadow-md shadow-sky-500/20"
                : "bg-slate-900 text-slate-400 hover:text-slate-200 hover:bg-slate-800 border border-slate-800"
            )}
          >
            <FileText className="w-3.5 h-3.5" />
            <span>Project Reports</span>
            <span
              className={clsx(
                "px-1.5 py-0.2 rounded-full text-[10px]",
                filterType === "report" ? "bg-sky-500 text-white" : "bg-slate-800 text-slate-500"
              )}
            >
              {counts.report}
            </span>
          </button>

          <button
            id="filter-chip-ieee"
            onClick={() => setFilterType("ieee")}
            className={clsx(
              "flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-medium transition-all",
              filterType === "ieee"
                ? "bg-violet-600 text-white shadow-md shadow-violet-500/20"
                : "bg-slate-900 text-slate-400 hover:text-slate-200 hover:bg-slate-800 border border-slate-800"
            )}
          >
            <BookOpen className="w-3.5 h-3.5" />
            <span>Research Papers</span>
            <span
              className={clsx(
                "px-1.5 py-0.2 rounded-full text-[10px]",
                filterType === "ieee" ? "bg-violet-500 text-white" : "bg-slate-800 text-slate-500"
              )}
            >
              {counts.ieee}
            </span>
          </button>
        </div>

        {/* ── Project Cards Grid ────────────────────────────────────────────── */}
        <AnimatePresence mode="popLayout">
          {filteredProjects.length > 0 ? (
            <motion.div
              layout
              className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-5"
            >
              {filteredProjects.map((project) => (
                <ProjectCard key={project.id} project={project} />
              ))}
            </motion.div>
          ) : (
            /* ── Empty State ──────────────────────────────────────────────── */
            <motion.div
              key="empty"
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0 }}
              className="flex flex-col items-center justify-center py-20 px-4 text-center rounded-2xl border border-dashed border-slate-800 bg-slate-900/30"
            >
              <div className="w-20 h-20 rounded-2xl bg-white border border-slate-700/80 flex items-center justify-center shadow-xl shadow-indigo-500/10 mb-4 p-1.5 overflow-hidden">
                <img src="/IdeaReGen_logo.png" alt="IdeaReGen Logo" className="w-full h-full object-contain" />
              </div>
              <h3 className="text-base font-semibold text-slate-200">
                {searchQuery || filterType !== "all"
                  ? "No matching projects found"
                  : "No research projects yet"}
              </h3>
              <p className="text-xs text-slate-500 mt-1 max-w-sm leading-relaxed">
                {searchQuery || filterType !== "all"
                  ? "Try broadening your query, resetting your deliverable filter, or creating a new project."
                  : "Organize research papers, experimental datasets, and source code in a dedicated workspace."}
              </p>
              <button
                onClick={() => {
                  if (searchQuery || filterType !== "all") {
                    setSearchQuery("");
                    setFilterType("all");
                  } else {
                    setCreateOpen(true);
                  }
                }}
                className="mt-5 flex items-center gap-2 px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold transition-colors shadow-md shadow-indigo-500/20"
              >
                {searchQuery || filterType !== "all" ? (
                  <>
                    <SlidersHorizontal className="w-3.5 h-3.5" />
                    Reset Search & Filters
                  </>
                ) : (
                  <>
                    <Plus className="w-3.5 h-3.5" />
                    Create Your First Project
                  </>
                )}
              </button>
            </motion.div>
          )}
        </AnimatePresence>
      </main>

      {/* Create Project Modal */}
      <CreateProjectModal open={createOpen} onClose={() => setCreateOpen(false)} />
    </div>
  );
}
