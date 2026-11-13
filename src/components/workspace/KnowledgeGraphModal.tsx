import { useState, useMemo, useRef, useEffect, MouseEvent as ReactMouseEvent } from "react";
import {
  X,
  Share2,
  Check,
  Trash2,
  Search,
  Sparkles,
  RefreshCw,
  ZoomIn,
  ZoomOut,
  Maximize2,
  Layers,
  FileText,
  Pencil,
  Plus,
  AlertCircle,
} from "lucide-react";
import { clsx } from "clsx";
import type { GraphNode, GraphEdge, EntityCategory } from "../../types";

interface KnowledgeGraphModalProps {
  open: boolean;
  onClose: () => void;
  graphData: { nodes: GraphNode[]; edges: GraphEdge[] } | null;
  isLoading: boolean;
  projectName: string;
  onRefresh: () => void;
  onConfirmNode: (nodeId: string, approved: boolean, updatedLabel?: string) => Promise<void>;
  onDeleteNode: (nodeId: string) => Promise<void>;
  onExtractText: (text: string) => Promise<void>;
  onRebuild: (clearExisting?: boolean) => Promise<void>;
}

// ─── Category Styles Helper ──────────────────────────────────────────────────

function getCategoryColor(category: EntityCategory | string) {
  switch (category) {
    case "ProjectIdea":
      return {
        bg: "bg-purple-500/10",
        border: "border-purple-500/30",
        text: "text-purple-300",
        pill: "bg-purple-900/30 text-purple-300 border-purple-700/50",
        dot: "bg-purple-400",
        accent: "#a855f7",
      };
    case "ResearchPaper":
      return {
        bg: "bg-sky-500/10",
        border: "border-sky-500/30",
        text: "text-sky-300",
        pill: "bg-sky-900/30 text-sky-300 border-sky-700/50",
        dot: "bg-sky-400",
        accent: "#38bdf8",
      };
    case "Technology":
      return {
        bg: "bg-emerald-500/10",
        border: "border-emerald-500/30",
        text: "text-emerald-300",
        pill: "bg-emerald-900/30 text-emerald-300 border-emerald-700/50",
        dot: "bg-emerald-400",
        accent: "#34d399",
      };
    case "Conversation":
      return {
        bg: "bg-amber-500/10",
        border: "border-amber-500/30",
        text: "text-amber-300",
        pill: "bg-amber-900/30 text-amber-300 border-amber-700/50",
        dot: "bg-amber-400",
        accent: "#fbbf24",
      };
    case "Decision":
      return {
        bg: "bg-rose-500/10",
        border: "border-rose-500/30",
        text: "text-rose-300",
        pill: "bg-rose-900/30 text-rose-300 border-rose-700/50",
        dot: "bg-rose-400",
        accent: "#f43f5e",
      };
    case "Requirement":
      return {
        bg: "bg-indigo-500/10",
        border: "border-indigo-500/30",
        text: "text-indigo-300",
        pill: "bg-indigo-900/30 text-indigo-300 border-indigo-700/50",
        dot: "bg-indigo-400",
        accent: "#818cf8",
      };
    default:
      return {
        bg: "bg-slate-800",
        border: "border-slate-700",
        text: "text-slate-300",
        pill: "bg-slate-800 text-slate-300 border-slate-700",
        dot: "bg-slate-400",
        accent: "#94a3b8",
      };
  }
}

export default function KnowledgeGraphModal({
  open,
  onClose,
  graphData,
  isLoading,
  projectName,
  onRefresh,
  onConfirmNode,
  onDeleteNode,
  onExtractText,
  onRebuild,
}: KnowledgeGraphModalProps) {
  const [search, setSearch] = useState("");
  const [selectedCategory, setSelectedCategory] = useState<string>("ALL");
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [editingNodeId, setEditingNodeId] = useState<string | null>(null);
  const [editLabelValue, setEditLabelValue] = useState("");
  const [isRebuilding, setIsRebuilding] = useState(false);

  // Canvas Viewport Pan & Zoom State
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 40, y: 40 });
  const [isPanning, setIsPanning] = useState(false);
  const [panStart, setPanStart] = useState({ x: 0, y: 0 });

  // Custom node positions state (for dragging)
  const [customPositions, setCustomPositions] = useState<Record<string, { x: number; y: number }>>({});
  const [draggingNodeId, setDraggingNodeId] = useState<string | null>(null);
  const [dragOffset, setDragOffset] = useState({ x: 0, y: 0 });

  // Manual Ingestion Input
  const [isExtractOpen, setIsExtractOpen] = useState(false);
  const [manualText, setManualText] = useState("");
  const [isExtracting, setIsExtracting] = useState(false);

  const containerRef = useRef<HTMLDivElement>(null);

  const nodes = useMemo(() => graphData?.nodes || [], [graphData]);
  const edges = useMemo(() => graphData?.edges || [], [graphData]);

  // Compute stats
  const candidateCount = useMemo(
    () => nodes.filter((n) => n.data.status === "candidate").length,
    [nodes]
  );
  const confirmedCount = useMemo(
    () => nodes.filter((n) => n.data.status === "confirmed").length,
    [nodes]
  );

  // Active node position getter
  const getNodePos = (node: GraphNode) => {
    if (customPositions[node.id]) {
      return customPositions[node.id];
    }
    return node.position || { x: 0, y: 0 };
  };

  // Filtered nodes
  const filteredNodes = useMemo(() => {
    return nodes.filter((node) => {
      const matchCat =
        selectedCategory === "ALL"
          ? true
          : selectedCategory === "CANDIDATE"
          ? node.data.status === "candidate"
          : node.data.category === selectedCategory;
      const matchSearch =
        !search.trim() ||
        node.data.label.toLowerCase().includes(search.toLowerCase()) ||
        (node.data.detail && node.data.detail.toLowerCase().includes(search.toLowerCase()));
      return matchCat && matchSearch;
    });
  }, [nodes, selectedCategory, search]);

  const selectedNode = useMemo(() => {
    return nodes.find((n) => n.id === selectedNodeId) || null;
  }, [nodes, selectedNodeId]);

  // Candidate nodes for quick governance drawer
  const candidateNodes = useMemo(() => {
    return nodes.filter((n) => n.data.status === "candidate");
  }, [nodes]);

  // Reset viewport
  const resetView = () => {
    setZoom(1);
    setPan({ x: 60, y: 60 });
  };

  // Keyboard escape
  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape" && open) {
        onClose();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  // ── Mouse Dragging & Pan Handlers ──────────────────────────────────────────

  const handleMouseDownCanvas = (e: ReactMouseEvent) => {
    if ((e.target as HTMLElement).closest(".knowledge-node-card")) return;
    setIsPanning(true);
    setPanStart({ x: e.clientX - pan.x, y: e.clientY - pan.y });
  };

  const handleMouseMove = (e: ReactMouseEvent) => {
    if (isPanning) {
      setPan({
        x: e.clientX - panStart.x,
        y: e.clientY - panStart.y,
      });
    } else if (draggingNodeId) {
      setCustomPositions((prev) => ({
        ...prev,
        [draggingNodeId]: {
          x: (e.clientX - pan.x) / zoom - dragOffset.x,
          y: (e.clientY - pan.y) / zoom - dragOffset.y,
        },
      }));
    }
  };

  const handleMouseUp = () => {
    setIsPanning(false);
    setDraggingNodeId(null);
  };

  const handleNodeMouseDown = (e: ReactMouseEvent, node: GraphNode) => {
    e.stopPropagation();
    setSelectedNodeId(node.id);
    const pos = getNodePos(node);
    const mouseGraphX = (e.clientX - pan.x) / zoom;
    const mouseGraphY = (e.clientY - pan.y) / zoom;
    setDragOffset({
      x: mouseGraphX - pos.x,
      y: mouseGraphY - pos.y,
    });
    setDraggingNodeId(node.id);
  };

  const handleTriggerExtract = async () => {
    if (!manualText.trim() || isExtracting) return;
    setIsExtracting(true);
    try {
      await onExtractText(manualText.trim());
      setManualText("");
      setIsExtractOpen(false);
    } finally {
      setIsExtracting(false);
    }
  };

  const handleRebuild = async (clearExisting = false) => {
    setIsRebuilding(true);
    try {
      await onRebuild(clearExisting);
    } finally {
      setIsRebuilding(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-3 sm:p-6 bg-slate-950/80 backdrop-blur-md animate-in fade-in duration-200"
      onMouseMove={handleMouseMove}
      onMouseUp={handleMouseUp}
    >
      <div className="relative flex flex-col w-full h-full max-w-7xl max-h-[92vh] bg-slate-950 border border-slate-800 rounded-2xl shadow-2xl overflow-hidden text-slate-100 select-none">
        {/* ── Top Header Bar ─────────────────────────────────────────────── */}
        <header className="flex items-center justify-between px-5 py-3.5 bg-slate-900 border-b border-slate-800/90 z-20 flex-shrink-0">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-lg bg-indigo-600/20 border border-indigo-500/30 flex items-center justify-center text-indigo-400">
              <Share2 className="w-4 h-4" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-sm font-bold text-white tracking-tight">Project Knowledge Graph</h2>
                <span className="text-[10px] uppercase font-semibold tracking-wider px-2 py-0.5 rounded-full bg-slate-800 text-slate-400 border border-slate-700">
                  {projectName}
                </span>
              </div>
              <p className="text-[11px] text-slate-400">
                Verified relational network of decisions, requirements, technologies, and academic literature.
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            {/* Candidate Review Alert Pill */}
            {candidateCount > 0 && (
              <button
                onClick={() => setSelectedCategory("CANDIDATE")}
                className="flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-amber-500/15 text-amber-300 border border-amber-500/30 hover:bg-amber-500/25 transition-colors animate-pulse"
                title="Review AI proposed decisions awaiting your approval"
              >
                <AlertCircle className="w-3.5 h-3.5 text-amber-400" />
                <span>{candidateCount} AI Decision{candidateCount > 1 ? "s" : ""} to Review</span>
              </button>
            )}

            {/* Rebuild / Backfill Preexisting Project Assets Button */}
            <button
              onClick={() => handleRebuild(false)}
              disabled={isLoading || isRebuilding}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-emerald-600/20 hover:bg-emerald-600/30 text-emerald-300 border border-emerald-500/30 transition-colors shadow-sm disabled:opacity-50"
              title="Scan all preexisting uploaded PDFs, diagrams, and chat discussions to generate knowledge graph"
            >
              <Sparkles className={clsx("w-3.5 h-3.5 text-emerald-400", isRebuilding && "animate-spin")} />
              <span>{isRebuilding ? "Building Graph..." : "Build from Project Assets"}</span>
            </button>

            {/* Ingestion button */}
            <button
              onClick={() => setIsExtractOpen((prev) => !prev)}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white transition-colors shadow-sm"
              title="Manually extract entities from text snippet"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>Extract From Note</span>
            </button>

            {/* Refresh */}
            <button
              onClick={onRefresh}
              disabled={isLoading}
              className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 border border-slate-800 transition-colors"
              title="Refresh Graph"
            >
              <RefreshCw className={clsx("w-4 h-4", isLoading && "animate-spin text-indigo-400")} />
            </button>

            {/* Close */}
            <button
              onClick={onClose}
              className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 border border-slate-800 transition-colors"
              title="Close (Esc)"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </header>

        {/* ── Subheader Controls (Filters & Search) ───────────────────────── */}
        <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-2.5 bg-slate-900/60 border-b border-slate-800/80 z-20 flex-shrink-0 text-xs">
          {/* Category Filter Pills */}
          <div className="flex items-center gap-1.5 overflow-x-auto py-0.5">
            {[
              { id: "ALL", label: "All Nodes", count: nodes.length },
              { id: "Decision", label: "Decisions", count: nodes.filter((n) => n.data.category === "Decision").length },
              { id: "Requirement", label: "Requirements", count: nodes.filter((n) => n.data.category === "Requirement").length },
              { id: "Technology", label: "Technologies", count: nodes.filter((n) => n.data.category === "Technology").length },
              { id: "ResearchPaper", label: "Papers", count: nodes.filter((n) => n.data.category === "ResearchPaper").length },
              { id: "ProjectIdea", label: "Project Ideas", count: nodes.filter((n) => n.data.category === "ProjectIdea").length },
              ...(candidateCount > 0 ? [{ id: "CANDIDATE", label: "Candidate", count: candidateCount }] : []),
            ].map((tab) => (
              <button
                key={tab.id}
                onClick={() => setSelectedCategory(tab.id)}
                className={clsx(
                  "flex items-center gap-1.5 px-2.5 py-1 rounded-lg font-medium transition-colors border",
                  selectedCategory === tab.id
                    ? "bg-indigo-600/20 text-indigo-300 border-indigo-500/40"
                    : "bg-slate-900/80 text-slate-400 border-slate-800 hover:text-slate-200 hover:bg-slate-800"
                )}
              >
                <span>{tab.label}</span>
                <span className="px-1.5 py-0.2 rounded-full text-[10px] bg-slate-800 border border-slate-700/60 text-slate-300">
                  {tab.count}
                </span>
              </button>
            ))}
          </div>

          {/* Search bar + Zoom Controls */}
          <div className="flex items-center gap-2">
            <div className="relative">
              <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-500" />
              <input
                type="text"
                placeholder="Search nodes or details..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="w-48 sm:w-60 pl-8 pr-2.5 py-1 rounded-lg bg-slate-950 border border-slate-800 text-xs text-slate-200 placeholder:text-slate-600 focus:outline-none focus:border-indigo-500"
              />
              {search && (
                <button
                  onClick={() => setSearch("")}
                  className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-500 hover:text-slate-300"
                >
                  <X className="w-3 h-3" />
                </button>
              )}
            </div>

            <div className="flex items-center bg-slate-950 border border-slate-800 rounded-lg p-0.5">
              <button
                onClick={() => setZoom((z) => Math.min(z + 0.15, 2.5))}
                className="p-1 hover:bg-slate-800 rounded text-slate-400 hover:text-white"
                title="Zoom In"
              >
                <ZoomIn className="w-3.5 h-3.5" />
              </button>
              <button
                onClick={() => setZoom((z) => Math.max(z - 0.15, 0.4))}
                className="p-1 hover:bg-slate-800 rounded text-slate-400 hover:text-white"
                title="Zoom Out"
              >
                <ZoomOut className="w-3.5 h-3.5" />
              </button>
              <button
                onClick={resetView}
                className="p-1 hover:bg-slate-800 rounded text-slate-400 hover:text-white"
                title="Reset Canvas View"
              >
                <Maximize2 className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        </div>

        {/* ── Candidate Decision Review Alert Shelf ──────────────────────── */}
        {candidateNodes.length > 0 && selectedCategory !== "CANDIDATE" && (
          <div className="flex items-center justify-between px-5 py-2 bg-amber-500/10 border-b border-amber-500/20 text-xs text-amber-200 z-10 flex-shrink-0">
            <div className="flex items-center gap-2">
              <AlertCircle className="w-4 h-4 text-amber-400 flex-shrink-0" />
              <span>
                <strong>{candidateNodes.length} candidate decision{candidateNodes.length > 1 ? "s" : ""}</strong> proposed
                by your AI copilot need review. Approved items become confirmed anchors for report & paper synthesis.
              </span>
            </div>
            <button
              onClick={() => setSelectedCategory("CANDIDATE")}
              className="text-xs font-semibold text-amber-300 underline hover:text-amber-100 ml-4 flex-shrink-0"
            >
              Review Now
            </button>
          </div>
        )}

        {/* ── On-Demand Note Extraction Panel (Collapsible) ─────────────── */}
        {isExtractOpen && (
          <div className="px-5 py-3 bg-slate-900 border-b border-slate-800 text-xs z-20 flex-shrink-0 space-y-2">
            <div className="flex items-center justify-between">
              <span className="font-semibold text-slate-200 flex items-center gap-1.5">
                <Sparkles className="w-3.5 h-3.5 text-indigo-400" />
                Extract Technical Facts from Text Excerpt
              </span>
              <button
                onClick={() => setIsExtractOpen(false)}
                className="text-slate-400 hover:text-white"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
            <textarea
              rows={3}
              placeholder="Paste notes, paper abstracts, or system decisions (e.g. 'We decided to use FastAPI and NetworkX because of fast graph traversal and low memory footprint')..."
              value={manualText}
              onChange={(e) => setManualText(e.target.value)}
              className="w-full p-2.5 bg-slate-950 border border-slate-800 rounded-lg text-slate-200 focus:outline-none focus:border-indigo-500"
            />
            <div className="flex justify-end gap-2">
              <button
                onClick={() => setIsExtractOpen(false)}
                className="px-3 py-1 rounded-lg text-slate-400 hover:bg-slate-800"
              >
                Cancel
              </button>
              <button
                onClick={handleTriggerExtract}
                disabled={!manualText.trim() || isExtracting}
                className="flex items-center gap-1.5 px-3 py-1 rounded-lg font-semibold bg-indigo-600 hover:bg-indigo-500 text-white disabled:opacity-50"
              >
                {isExtracting ? (
                  <>
                    <RefreshCw className="w-3 h-3 animate-spin" />
                    <span>Extracting Triples...</span>
                  </>
                ) : (
                  <>
                    <Sparkles className="w-3 h-3" />
                    <span>Extract Knowledge</span>
                  </>
                )}
              </button>
            </div>
          </div>
        )}

        {/* ── Main Canvas & Inspector Area ───────────────────────────────── */}
        <div className="relative flex-1 min-h-0 w-full overflow-hidden flex">
          {/* Visual Graph Viewport */}
          <div
            ref={containerRef}
            onMouseDown={handleMouseDownCanvas}
            className={clsx(
              "relative flex-1 h-full w-full overflow-hidden bg-slate-950 cursor-grab active:cursor-grabbing",
              isPanning && "cursor-grabbing"
            )}
            style={{
              backgroundImage: `radial-gradient(circle at 1px 1px, rgba(51, 65, 85, 0.25) 1px, transparent 0)`,
              backgroundSize: "28px 28px",
            }}
          >
            {/* SVG Layer for Directed Relationship Edges */}
            <svg
              className="absolute inset-0 w-full h-full pointer-events-none"
              style={{
                transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
                transformOrigin: "0 0",
              }}
            >
              <defs>
                <marker
                  id="arrowhead"
                  viewBox="0 0 10 10"
                  refX="18"
                  refY="5"
                  markerWidth="6"
                  markerHeight="6"
                  orient="auto-start-reverse"
                >
                  <path d="M 0 1 L 10 5 L 0 9 z" fill="#64748b" />
                </marker>
                <marker
                  id="arrowhead-active"
                  viewBox="0 0 10 10"
                  refX="18"
                  refY="5"
                  markerWidth="7"
                  markerHeight="7"
                  orient="auto-start-reverse"
                >
                  <path d="M 0 1 L 10 5 L 0 9 z" fill="#818cf8" />
                </marker>
              </defs>

              {edges.map((edge) => {
                const sourceNode = nodes.find((n) => n.id === edge.source);
                const targetNode = nodes.find((n) => n.id === edge.target);
                if (!sourceNode || !targetNode) return null;

                const srcPos = getNodePos(sourceNode);
                const tgtPos = getNodePos(targetNode);

                // Approximate center of node cards (card size is approx 240px x 100px)
                const sx = srcPos.x + 120;
                const sy = srcPos.y + 50;
                const tx = tgtPos.x + 120;
                const ty = tgtPos.y + 50;

                const isConnectedToSelected =
                  selectedNodeId && (edge.source === selectedNodeId || edge.target === selectedNodeId);

                // Midpoint for relation label
                const mx = (sx + tx) / 2;
                const my = (sy + ty) / 2;

                return (
                  <g key={edge.id} className="transition-opacity duration-200">
                    <line
                      x1={sx}
                      y1={sy}
                      x2={tx}
                      y2={ty}
                      stroke={isConnectedToSelected ? "#818cf8" : "#475569"}
                      strokeWidth={isConnectedToSelected ? 2.5 : 1.5}
                      strokeDasharray={isConnectedToSelected ? "none" : "4 2"}
                      markerEnd={isConnectedToSelected ? "url(#arrowhead-active)" : "url(#arrowhead)"}
                    />
                    {edge.label && (
                      <text
                        x={mx}
                        y={my - 6}
                        textAnchor="middle"
                        fill={isConnectedToSelected ? "#c7d2fe" : "#94a3b8"}
                        fontSize="10"
                        fontWeight="600"
                        className="select-none bg-slate-900"
                      >
                        {edge.label}
                      </text>
                    )}
                  </g>
                );
              })}
            </svg>

            {/* DOM Layer for Interactive Node Cards */}
            <div
              className="absolute inset-0 pointer-events-auto"
              style={{
                transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
                transformOrigin: "0 0",
              }}
            >
              {filteredNodes.map((node) => {
                const pos = getNodePos(node);
                const color = getCategoryColor(node.data.category);
                const isSelected = selectedNodeId === node.id;
                const isCandidate = node.data.status === "candidate";

                return (
                  <div
                    key={node.id}
                    onMouseDown={(e) => handleNodeMouseDown(e, node)}
                    style={{
                      left: `${pos.x}px`,
                      top: `${pos.y}px`,
                      width: "240px",
                    }}
                    className={clsx(
                      "knowledge-node-card absolute p-3 rounded-xl border shadow-lg transition-shadow cursor-pointer select-none",
                      "bg-slate-900/95 backdrop-blur-sm",
                      color.border,
                      isSelected ? "ring-2 ring-indigo-500 shadow-indigo-500/20" : "hover:border-slate-600",
                      isCandidate && "border-amber-500/60 ring-1 ring-amber-500/40"
                    )}
                  >
                    {/* Header: Category + Status Badge */}
                    <div className="flex items-center justify-between mb-1.5">
                      <span className={clsx("text-[10px] uppercase font-bold tracking-wider px-2 py-0.5 rounded-md border", color.pill)}>
                        {node.data.category}
                      </span>

                      {isCandidate ? (
                        <span className="flex items-center gap-1 text-[10px] font-semibold text-amber-400 bg-amber-500/15 border border-amber-500/30 px-1.5 py-0.5 rounded-full">
                          <span className="w-1.5 h-1.5 rounded-full bg-amber-400 animate-ping" />
                          Candidate
                        </span>
                      ) : (
                        <span className="flex items-center gap-1 text-[10px] font-medium text-emerald-400">
                          <Check className="w-3 h-3" />
                          Confirmed
                        </span>
                      )}
                    </div>

                    {/* Label */}
                    <h3 className="text-xs font-bold text-slate-100 line-clamp-2 leading-snug">
                      {node.data.label}
                    </h3>

                    {/* Excerpt / Detail */}
                    {node.data.detail && (
                      <p className="text-[11px] text-slate-400 line-clamp-2 mt-1 leading-normal">
                        {node.data.detail}
                      </p>
                    )}

                    {/* Provenance footer */}
                    <div className="flex items-center justify-between mt-2 pt-1.5 border-t border-slate-800/80 text-[10px] text-slate-500">
                      <span className="truncate max-w-[150px]">
                        {node.data.sources && node.data.sources.length > 0
                          ? `${node.data.sources[0].source}${node.data.sources[0].page ? `, p.${node.data.sources[0].page}` : ""}`
                          : "Project Context"}
                      </span>
                      {node.data.sources && node.data.sources.length > 1 && (
                        <span className="text-[9px] px-1 rounded bg-slate-800 text-slate-400">
                          +{node.data.sources.length - 1} docs
                        </span>
                      )}
                    </div>

                    {/* Quick Approve / Reject bar for Candidate nodes right on card */}
                    {isCandidate && (
                      <div className="flex items-center gap-1.5 mt-2 pt-1.5 border-t border-amber-500/20">
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            onConfirmNode(node.id, true);
                          }}
                          className="flex-1 flex items-center justify-center gap-1 py-1 rounded bg-emerald-600/20 hover:bg-emerald-600/30 text-emerald-300 border border-emerald-500/30 text-[10px] font-semibold transition-colors"
                          title="Confirm and keep in project knowledge graph"
                        >
                          <Check className="w-3 h-3" />
                          Approve
                        </button>
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            onConfirmNode(node.id, false);
                          }}
                          className="flex-1 flex items-center justify-center gap-1 py-1 rounded bg-rose-600/20 hover:bg-rose-600/30 text-rose-300 border border-rose-500/30 text-[10px] font-semibold transition-colors"
                          title="Reject and delete node"
                        >
                          <Trash2 className="w-3 h-3" />
                          Reject
                        </button>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>

            {/* Empty State / Preexisting Project Backfill Prompt */}
            {filteredNodes.length === 0 && (
              <div className="absolute inset-0 flex flex-col items-center justify-center text-center p-6 pointer-events-none">
                <div className="w-14 h-14 rounded-2xl bg-slate-900 border border-slate-800 flex items-center justify-center text-indigo-400 mb-3 pointer-events-auto shadow-md">
                  <Share2 className="w-7 h-7" />
                </div>
                <h4 className="text-base font-bold text-slate-200 mb-1 pointer-events-auto">
                  {search ? "No matching nodes found" : "No Knowledge Graph Created Yet"}
                </h4>
                <p className="text-xs text-slate-400 max-w-md mb-4 leading-relaxed pointer-events-auto">
                  {search
                    ? "Try clearing your search query or selecting another category filter."
                    : "For preexisting projects, you can automatically extract and construct the relational Knowledge Graph by scanning all existing PDFs, notes, diagrams, and chat discussions."}
                </p>
                {!search && (
                  <div className="flex items-center gap-2.5 pointer-events-auto">
                    <button
                      onClick={() => handleRebuild(false)}
                      disabled={isRebuilding || isLoading}
                      className="flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-bold bg-indigo-600 hover:bg-indigo-500 text-white shadow-lg shadow-indigo-600/20 transition-all disabled:opacity-50"
                    >
                      <Sparkles className={clsx("w-4 h-4", isRebuilding && "animate-spin")} />
                      <span>{isRebuilding ? "Scanning & Building Graph..." : "Build Graph from Existing Assets"}</span>
                    </button>
                    {nodes.length > 0 && (
                      <button
                        onClick={() => {
                          if (window.confirm("Clean rebuild will reset the graph before scanning. Proceed?")) {
                            handleRebuild(true);
                          }
                        }}
                        disabled={isRebuilding || isLoading}
                        className="px-3 py-2 rounded-xl text-xs font-semibold bg-slate-900 hover:bg-slate-800 text-slate-400 border border-slate-800 transition-colors"
                      >
                        Clean Rebuild
                      </button>
                    )}
                  </div>
                )}
              </div>
            )}
          </div>

          {/* ── Right Inspector & Candidate Governance Sidebar ─────────────── */}
          {selectedNode && (
            <aside className="w-80 sm:w-96 h-full bg-slate-900 border-l border-slate-800 p-5 flex flex-col overflow-y-auto z-20 flex-shrink-0 animate-in slide-in-from-right duration-200">
              <div className="flex items-center justify-between pb-3 border-b border-slate-800">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  Node Inspector
                </span>
                <button
                  onClick={() => setSelectedNodeId(null)}
                  className="p-1 rounded text-slate-500 hover:text-slate-300 hover:bg-slate-800"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              </div>

              {/* Node Details */}
              <div className="space-y-4 my-4 flex-1">
                <div>
                  <div className="flex items-center gap-2 mb-1.5">
                    <span
                      className={clsx(
                        "text-[10px] uppercase font-bold tracking-wider px-2 py-0.5 rounded-md border",
                        getCategoryColor(selectedNode.data.category).pill
                      )}
                    >
                      {selectedNode.data.category}
                    </span>
                    <span
                      className={clsx(
                        "text-[10px] font-semibold px-2 py-0.5 rounded-full border",
                        selectedNode.data.status === "candidate"
                          ? "bg-amber-500/15 text-amber-300 border-amber-500/30"
                          : "bg-emerald-500/15 text-emerald-300 border-emerald-500/30"
                      )}
                    >
                      {selectedNode.data.status === "candidate" ? "Candidate (Needs Approval)" : "Confirmed Fact"}
                    </span>
                  </div>

                  {editingNodeId === selectedNode.id ? (
                    <div className="space-y-1.5 mt-2">
                      <input
                        type="text"
                        value={editLabelValue}
                        onChange={(e) => setEditLabelValue(e.target.value)}
                        className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950 border border-indigo-500 text-xs text-white focus:outline-none"
                      />
                      <div className="flex justify-end gap-1.5">
                        <button
                          onClick={() => setEditingNodeId(null)}
                          className="px-2 py-0.5 rounded text-[11px] text-slate-400 hover:bg-slate-800"
                        >
                          Cancel
                        </button>
                        <button
                          onClick={async () => {
                            if (editLabelValue.trim()) {
                              await onConfirmNode(selectedNode.id, true, editLabelValue.trim());
                              setEditingNodeId(null);
                            }
                          }}
                          className="px-2.5 py-0.5 rounded text-[11px] font-semibold bg-indigo-600 text-white hover:bg-indigo-500"
                        >
                          Save
                        </button>
                      </div>
                    </div>
                  ) : (
                    <div className="flex items-start justify-between gap-2">
                      <h3 className="text-sm font-bold text-white">{selectedNode.data.label}</h3>
                      <button
                        onClick={() => {
                          setEditingNodeId(selectedNode.id);
                          setEditLabelValue(selectedNode.data.label);
                        }}
                        className="p-1 rounded text-slate-500 hover:text-indigo-400 hover:bg-slate-800"
                        title="Edit canonical label"
                      >
                        <Pencil className="w-3 h-3" />
                      </button>
                    </div>
                  )}
                </div>

                {/* Detail / Context */}
                {selectedNode.data.detail && (
                  <div>
                    <h4 className="text-[11px] font-semibold text-slate-400 mb-1">Detail & Context</h4>
                    <p className="text-xs text-slate-300 bg-slate-950 p-2.5 rounded-lg border border-slate-800 leading-relaxed">
                      {selectedNode.data.detail}
                    </p>
                  </div>
                )}

                {/* Sources & Provenance */}
                <div>
                  <h4 className="text-[11px] font-semibold text-slate-400 mb-1.5 flex items-center gap-1.5">
                    <FileText className="w-3 h-3 text-indigo-400" />
                    Document & Turn Provenance
                  </h4>
                  {selectedNode.data.sources && selectedNode.data.sources.length > 0 ? (
                    <div className="space-y-1.5">
                      {selectedNode.data.sources.map((src, i) => (
                        <div
                          key={i}
                          className="flex items-center justify-between p-2 rounded-lg bg-slate-950 border border-slate-800 text-[11px]"
                        >
                          <span className="font-medium text-slate-300 truncate max-w-[200px]">
                            {src.source}
                          </span>
                          {src.page && (
                            <span className="text-[10px] px-1.5 py-0.2 rounded bg-slate-800 text-slate-400 border border-slate-700">
                              Page {src.page}
                            </span>
                          )}
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="text-[11px] text-slate-500">Synthesized during conversation turns.</p>
                  )}
                </div>

                {/* Connected Relationships in Graph */}
                <div>
                  <h4 className="text-[11px] font-semibold text-slate-400 mb-1.5 flex items-center gap-1.5">
                    <Layers className="w-3 h-3 text-sky-400" />
                    Connected Relationships
                  </h4>
                  <div className="space-y-1.5 max-h-48 overflow-y-auto">
                    {edges
                      .filter((e) => e.source === selectedNode.id || e.target === selectedNode.id)
                      .map((e) => {
                        const isOutgoing = e.source === selectedNode.id;
                        const otherNodeId = isOutgoing ? e.target : e.source;
                        const otherNode = nodes.find((n) => n.id === otherNodeId);
                        return (
                          <div
                            key={e.id}
                            className="p-2 rounded-lg bg-slate-950 border border-slate-800 text-[11px] flex items-center justify-between"
                          >
                            <span className="text-[10px] font-bold text-indigo-400 px-1 rounded bg-indigo-950/60 border border-indigo-800/40">
                              {isOutgoing ? e.label : `IS_${e.label}_BY`}
                            </span>
                            <span className="font-medium text-slate-200 truncate ml-2">
                              {otherNode ? otherNode.data.label : otherNodeId}
                            </span>
                          </div>
                        );
                      })}
                  </div>
                </div>
              </div>

              {/* Footer Actions */}
              <div className="pt-3 border-t border-slate-800 space-y-2">
                {selectedNode.data.status === "candidate" ? (
                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => onConfirmNode(selectedNode.id, true)}
                      className="flex-1 flex items-center justify-center gap-1.5 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold shadow-sm transition-colors"
                    >
                      <Check className="w-3.5 h-3.5" />
                      Approve as Confirmed
                    </button>
                    <button
                      onClick={() => onConfirmNode(selectedNode.id, false)}
                      className="flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg bg-rose-600/20 hover:bg-rose-600/30 text-rose-300 border border-rose-500/30 text-xs font-semibold transition-colors"
                      title="Reject and delete node"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                      Reject
                    </button>
                  </div>
                ) : (
                  <button
                    onClick={() => onDeleteNode(selectedNode.id)}
                    className="w-full flex items-center justify-center gap-1.5 py-2 rounded-lg bg-rose-600/10 hover:bg-rose-600/20 text-rose-400 border border-rose-500/20 text-xs font-semibold transition-colors"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                    Delete From Knowledge Graph
                  </button>
                )}
              </div>
            </aside>
          )}
        </div>

        {/* ── Footer Status Bar ──────────────────────────────────────────── */}
        <footer className="flex items-center justify-between px-5 py-2 bg-slate-900 border-t border-slate-800 text-[11px] text-slate-400 flex-shrink-0">
          <div className="flex items-center gap-4">
            <span className="flex items-center gap-1.5">
              <span className="w-2 h-2 rounded-full bg-emerald-400" />
              <strong>{confirmedCount}</strong> Confirmed Node{confirmedCount !== 1 ? "s" : ""}
            </span>
            <span className="flex items-center gap-1.5">
              <span className="w-2 h-2 rounded-full bg-amber-400" />
              <strong>{candidateCount}</strong> Candidate Node{candidateCount !== 1 ? "s" : ""}
            </span>
            <span className="flex items-center gap-1.5">
              <span className="w-2 h-2 rounded-full bg-indigo-400" />
              <strong>{edges.length}</strong> Semantic Relation{edges.length !== 1 ? "s" : ""}
            </span>
          </div>

          <div className="flex items-center gap-2 text-slate-500">
            <span>Drag nodes to rearrange • Click to inspect • 2-Hop retrieval active in RAG</span>
          </div>
        </footer>
      </div>
    </div>
  );
}
