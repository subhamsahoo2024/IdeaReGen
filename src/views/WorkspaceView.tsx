import { useState, useRef, useEffect } from "react";
import {
  ArrowLeft,
  ChevronRight,
  BookOpen,
  FileText,
  Pencil,
  Check,
  X,
  ChevronDown,
  Layers,
} from "lucide-react";
import { clsx } from "clsx";
import { useWorkspace } from "../context/WorkspaceContext";
import LeftPanel from "../components/workspace/LeftPanel";
import CenterPanel from "../components/workspace/CenterPanel";
import RightPanel from "../components/workspace/RightPanel";
import LiteratureModal from "../components/workspace/LiteratureModal";
import KnowledgeGraphModal from "../components/workspace/KnowledgeGraphModal";
import { Share2 } from "lucide-react";

/*
 * ═══════════════════════════════════════════════════════════════════════════
 * WORKSPACE VIEW (3-PANE DESKTOP ARCHITECTURE)
 * ═══════════════════════════════════════════════════════════════════════════
 *
 * 1. WORKSPACE HEADER:
 *    - Back to Projects button (#back-to-projects-btn)
 *    - Interactive breadcrumb navigation & quick project switcher
 *    - Inline editable title (click pencil or title to edit, Enter to save)
 *    - Target deliverable type badge (Research Paper vs Project Report)
 *
 * 2. 3-PANE LAYOUT:
 *    - Left Panel: Artifact & File Manager (Upload, Search, Preview, Delete)
 *    - Center Panel: Multi-turn Consultation & Ideation Chat with AI Agent
 *    - Right Panel: Document Generation & Live Preview / Export
 * ═══════════════════════════════════════════════════════════════════════════
 */

export default function WorkspaceView() {
  const {
    selectedProjectId,
    activeProject: activeProjectFromContext,
    projects,
    selectProject,
    renameProject,
    goHome,
    abortActiveStream,
    literature,
    isLiteratureLoading,
    fetchLiterature,
    searchLiterature,
    removeLiteratureReference,
    clearAllLiterature,
    graphData,
    isGraphLoading,
    fetchGraph,
    confirmGraphNode,
    deleteGraphNode,
    extractGraph,
    rebuildGraph,
  } = useWorkspace();

  // Knowledge graph modal state
  const [isGraphModalOpen, setIsGraphModalOpen] = useState(false);

  // Cleanup pending stream on unmount
  useEffect(() => {
    return () => {
      abortActiveStream();
    };
  }, [abortActiveStream]);

  const activeProject = activeProjectFromContext || projects.find((p) => p.id === selectedProjectId);

  // Literature modal state
  const [isLitModalOpen, setIsLitModalOpen] = useState(false);

  // Inline rename state
  const [isEditingTitle, setIsEditingTitle] = useState(false);
  const [editTitleValue, setEditTitleValue] = useState("");
  const titleInputRef = useRef<HTMLInputElement>(null);

  // Quick switch dropdown
  const [isSwitcherOpen, setIsSwitcherOpen] = useState(false);
  const switcherRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (activeProject) {
      setEditTitleValue(activeProject.title);
    }
  }, [activeProject?.title]);

  useEffect(() => {
    if (isEditingTitle) {
      titleInputRef.current?.focus();
      titleInputRef.current?.select();
    }
  }, [isEditingTitle]);

  // Click outside to close switcher dropdown
  useEffect(() => {
    function handleClickOutside(e: MouseEvent) {
      if (switcherRef.current && !switcherRef.current.contains(e.target as Node)) {
        setIsSwitcherOpen(false);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  if (!selectedProjectId || !activeProject) return null;

  const handleSaveRename = () => {
    const trimmed = editTitleValue.trim();
    if (trimmed && trimmed !== activeProject.title) {
      renameProject(activeProject.id, trimmed);
    }
    setIsEditingTitle(false);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter") {
      handleSaveRename();
    } else if (e.key === "Escape") {
      setEditTitleValue(activeProject.title);
      setIsEditingTitle(false);
    }
  };

  return (
    <div className="flex flex-col h-full w-full overflow-hidden bg-slate-950 text-slate-100 select-none">
      {/* ── Top Navigation Bar / Workspace Header ────────────────────────── */}
      <header className="flex items-center justify-between px-4 py-2.5 bg-slate-950 border-b border-slate-800/90 z-20 flex-shrink-0">
        {/* Left: Back button + Breadcrumb / Project Switcher */}
        <div className="flex items-center gap-3 min-w-0">
          <button
            id="back-to-projects-btn"
            onClick={() => {
              abortActiveStream();
              goHome();
            }}
            className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium text-slate-400 hover:text-slate-100 hover:bg-slate-800 transition-colors border border-transparent hover:border-slate-700"
            title="Return to Projects Hub"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            <img src="/Idearegen_icon.png" alt="IdeaReGen" className="w-3.5 h-3.5 object-contain" />
            <span className="hidden sm:inline">IdeaReGen Hub</span>
          </button>

          <ChevronRight className="w-3.5 h-3.5 text-slate-700 flex-shrink-0" />

          {/* Quick Project Switcher Dropdown */}
          <div className="relative" ref={switcherRef}>
            <button
              onClick={() => setIsSwitcherOpen((prev) => !prev)}
              className="flex items-center gap-1.5 px-2 py-1 rounded-lg text-xs font-semibold text-slate-300 hover:text-white hover:bg-slate-800/80 transition-colors border border-slate-800"
            >
              <Layers className="w-3.5 h-3.5 text-indigo-400" />
              <span className="max-w-[140px] truncate">{activeProject.title}</span>
              <ChevronDown className="w-3 h-3 text-slate-500" />
            </button>

            {isSwitcherOpen && (
              <div className="absolute left-0 top-full mt-1.5 w-64 bg-slate-900 border border-slate-800 rounded-xl shadow-2xl p-1.5 z-50 animate-in fade-in slide-in-from-top-1 duration-150">
                <p className="px-2 py-1 text-[10px] font-semibold text-slate-500 uppercase tracking-wider">
                  Switch Workspace
                </p>
                <div className="space-y-0.5 max-h-48 overflow-y-auto">
                  {projects.map((p) => (
                    <button
                      key={p.id}
                      onClick={() => {
                        selectProject(p.id);
                        setIsSwitcherOpen(false);
                      }}
                      className={clsx(
                        "w-full text-left px-2.5 py-1.5 rounded-lg text-xs flex items-center justify-between transition-colors",
                        p.id === activeProject.id
                          ? "bg-indigo-600/20 text-indigo-300 font-medium"
                          : "text-slate-400 hover:bg-slate-800 hover:text-slate-200"
                      )}
                    >
                      <span className="truncate">{p.title}</span>
                      {p.id === activeProject.id && <Check className="w-3.5 h-3.5 text-indigo-400 flex-shrink-0" />}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>

          <span className="text-slate-700 hidden md:inline">|</span>

          {/* Editable Project Title */}
          <div className="flex items-center gap-1.5 min-w-0">
            {isEditingTitle ? (
              <div className="flex items-center gap-1">
                <input
                  ref={titleInputRef}
                  type="text"
                  value={editTitleValue}
                  onChange={(e) => setEditTitleValue(e.target.value)}
                  onKeyDown={handleKeyDown}
                  onBlur={handleSaveRename}
                  className="bg-slate-800 border border-indigo-500/80 rounded-md px-2 py-0.5 text-xs text-white focus:outline-none w-56 sm:w-80 font-medium"
                />
                <button
                  onClick={handleSaveRename}
                  className="p-1 rounded text-emerald-400 hover:bg-emerald-500/10"
                >
                  <Check className="w-3.5 h-3.5" />
                </button>
                <button
                  onClick={() => {
                    setEditTitleValue(activeProject.title);
                    setIsEditingTitle(false);
                  }}
                  className="p-1 rounded text-slate-400 hover:bg-slate-800"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              </div>
            ) : (
              <div
                onClick={() => setIsEditingTitle(true)}
                className="group flex items-center gap-1.5 cursor-pointer px-1.5 py-0.5 rounded hover:bg-slate-800/60 transition-colors"
                title="Click to rename project"
              >
                <span className="text-xs font-semibold text-slate-200 truncate max-w-[200px] sm:max-w-xs md:max-w-md">
                  {activeProject.title}
                </span>
                <Pencil className="w-3 h-3 text-slate-600 group-hover:text-indigo-400 transition-colors" />
              </div>
            )}
          </div>
        </div>

        {/* Right: Literature button, Deliverable Type Badge & Active Status */}
        <div className="flex items-center gap-2.5 flex-shrink-0">
          {/* Knowledge Graph Button */}
          <button
            id="open-knowledge-graph-btn"
            onClick={() => {
              if (selectedProjectId) fetchGraph(selectedProjectId);
              setIsGraphModalOpen(true);
            }}
            className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-semibold text-slate-300 hover:text-white bg-slate-900 hover:bg-slate-800 border border-slate-850 hover:border-slate-700 transition-colors shadow-sm"
            title="Inspect project knowledge graph & review decisions"
          >
            <Share2 className="w-3.5 h-3.5 text-indigo-400" />
            <span className="hidden sm:inline">Knowledge Graph</span>
            {graphData?.nodes && graphData.nodes.length > 0 && (
              <span className="px-1.5 py-0.2 rounded-full text-[10px] font-bold bg-indigo-500/20 text-indigo-300 border border-indigo-500/30">
                {graphData.nodes.length}
              </span>
            )}
            {graphData?.nodes && graphData.nodes.some((n) => n.data.status === "candidate") && (
              <span className="w-1.5 h-1.5 rounded-full bg-amber-400 animate-ping" title="Candidate decisions awaiting review" />
            )}
          </button>

          <button
            id="open-literature-modal-btn"
            onClick={() => setIsLitModalOpen(true)}
            className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-semibold text-slate-300 hover:text-white bg-slate-900 hover:bg-slate-800 border border-slate-850 hover:border-slate-700 transition-colors shadow-sm"
            title="View saved academic literature and citations"
          >
            <BookOpen className="w-3.5 h-3.5 text-indigo-400" />
            <span className="hidden sm:inline">Literature</span>
            {literature.length > 0 && (
              <span className="px-1.5 py-0.2 rounded-full text-[10px] font-bold bg-indigo-500/20 text-indigo-300 border border-indigo-500/30">
                {literature.length}
              </span>
            )}
          </button>

          <span
            className={clsx(
              "inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[10px] font-semibold uppercase tracking-wider",
              activeProject.targetType === "ieee"
                ? "bg-violet-500/10 text-violet-300 border border-violet-500/25"
                : "bg-sky-500/10 text-sky-300 border border-sky-500/25"
            )}
          >
            {activeProject.targetType === "ieee" ? (
              <BookOpen className="w-3 h-3 text-violet-400" />
            ) : (
              <FileText className="w-3 h-3 text-sky-400" />
            )}
            <span>{activeProject.targetType === "ieee" ? "Research Paper" : "Project Report"}</span>
          </span>

          <div className="hidden sm:flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-slate-900 border border-slate-800 text-[10px] text-slate-400">
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
            <span>Workspace Active</span>
          </div>
        </div>
      </header>

      {/* ── 3-Pane Desktop Layout ────────────────────────────────────────── */}
      <div className="flex flex-1 min-h-0 w-full overflow-hidden">
        {/* Left pane: Artifact Manager */}
        <LeftPanel projectId={selectedProjectId} />

        {/* Center pane: Multi-turn Chat */}
        <CenterPanel projectId={selectedProjectId} />

        {/* Right pane: Document Generation & Live Preview */}
        <RightPanel projectId={selectedProjectId} />
      </div>

      {/* ── Knowledge Graph Modal ────────────────────────────────────────── */}
      <KnowledgeGraphModal
        open={isGraphModalOpen}
        onClose={() => setIsGraphModalOpen(false)}
        graphData={graphData}
        isLoading={isGraphLoading}
        projectName={activeProject.title}
        onRefresh={() => fetchGraph(selectedProjectId)}
        onConfirmNode={confirmGraphNode}
        onDeleteNode={deleteGraphNode}
        onExtractText={(text) => extractGraph(text, "chat", "manual_input")}
        onRebuild={(clearExisting) => rebuildGraph(selectedProjectId, clearExisting)}
      />

      {/* ── Literature & References Modal ─────────────────────────────────── */}
      <LiteratureModal
        open={isLitModalOpen}
        onClose={() => setIsLitModalOpen(false)}
        literature={literature}
        isLoading={isLiteratureLoading}
        onRefresh={() => fetchLiterature(selectedProjectId)}
        onSearchDb={(query) => searchLiterature(query)}
        onDeletePaper={removeLiteratureReference}
        onClearAll={() => {
          if (window.confirm("Are you sure you want to remove all saved references for this project completely?")) {
            clearAllLiterature();
          }
        }}
        projectName={activeProject.title}
      />
    </div>
  );
}
