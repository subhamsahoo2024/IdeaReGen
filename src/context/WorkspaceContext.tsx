import {
  createContext,
  useContext,
  useState,
  useCallback,
  useRef,
  useEffect,
  type ReactNode,
} from "react";
import type {
  AppView,
  Project,
  Artifact,
  ChatMessage,
  GeneratedDocument,
  CreateProjectForm,
  GenerateDocForm,
  GenerationStage,
  LiteratureReference,
  KnowledgeGraphData,
} from "../types";

import * as api from "../services/api";
import { toast } from "../components/ui/Toast";
import { save } from "@tauri-apps/plugin-dialog";
import { writeFile } from "@tauri-apps/plugin-fs";

// ─── Normalization Helpers ───────────────────────────────────────────────────

function normalizeArtifact(raw: any, projectId: string): Artifact {
  return {
    id: String(raw.id),
    projectId: raw.project_id || raw.projectId || projectId,
    project_id: raw.project_id || raw.projectId || projectId,
    fileName: raw.file_name || raw.fileName || "unnamed",
    file_name: raw.file_name || raw.fileName || "unnamed",
    fileType: raw.file_type || raw.fileType || "note",
    file_type: raw.file_type || raw.fileType || "note",
    filePath: raw.file_path || raw.filePath || "",
    file_path: raw.file_path || raw.filePath || "",
    fileSize: raw.file_size || raw.fileSize || "0 KB",
    file_size: raw.file_size || raw.fileSize || "0 KB",
    uploadedAt: raw.uploaded_at || raw.uploadedAt || new Date().toISOString(),
    uploaded_at: raw.uploaded_at || raw.uploadedAt || new Date().toISOString(),
    previewText: raw.previewText || raw.preview_text || raw.summary || undefined,
    status: (raw.status as "indexing" | "ready" | "failed") || "ready",
    summary: raw.summary || undefined,
  };
}

function normalizeChatMessage(raw: any, projectId: string): ChatMessage {
  let attached = raw.attached_files || raw.attachedFiles || [];
  if (typeof attached === "string") {
    try {
      attached = JSON.parse(attached);
    } catch {
      attached = [];
    }
  }
  return {
    id: String(raw.id),
    projectId: raw.project_id || raw.projectId || projectId,
    project_id: raw.project_id || raw.projectId || projectId,
    role: raw.role,
    content: raw.content,
    attachedFiles: attached,
    attached_files: attached,
    timestamp: raw.timestamp || new Date().toISOString(),
  };
}

function normalizeGeneratedDocument(raw: any, projectId: string): GeneratedDocument {
  const format = (raw.format || "pdf").toLowerCase() as "pdf" | "docx";
  const docType = (raw.doc_type || raw.docType || "report") as "report" | "ieee";
  const id = String(raw.id);
  const pId = raw.project_id || raw.projectId || projectId;
  const status = raw.status || "ready";
  const currentSection = raw.current_section || raw.currentSection || "";
  const progressPercent = Number(
    raw.progress_percent ?? raw.progressPercent ?? (status === "ready" ? 100 : 0)
  );

  return {
    id,
    projectId: pId,
    project_id: pId,
    title: raw.title || "Untitled Document",
    docType,
    doc_type: docType,
    format,
    pageCount: Number(raw.page_count ?? raw.pageCount ?? 1),
    page_count: Number(raw.page_count ?? raw.pageCount ?? 1),
    status,
    currentSection,
    current_section: currentSection,
    progressPercent,
    progress_percent: progressPercent,
    filePath: raw.file_path || raw.filePath || "",
    file_path: raw.file_path || raw.filePath || "",
    createdAt: raw.created_at || raw.createdAt || new Date().toISOString(),
    created_at: raw.created_at || raw.createdAt || new Date().toISOString(),
    downloadUrl: api.getDownloadUrl(pId, id),
    download_url: api.getDownloadUrl(pId, id),
    previewContent: raw.previewContent || raw.preview_content || "",
  };
}

function normalizeLiteratureReference(raw: any, projectId: string): LiteratureReference {
  let authorsList: string[] = [];
  if (Array.isArray(raw.authors)) {
    authorsList = raw.authors.map((a: any) => (typeof a === "string" ? a : a?.name || String(a)));
  } else if (typeof raw.authors === "string") {
    try {
      const parsed = JSON.parse(raw.authors);
      if (Array.isArray(parsed)) {
        authorsList = parsed.map(String);
      } else {
        authorsList = [raw.authors];
      }
    } catch {
      authorsList = raw.authors.split(",").map((s: string) => s.trim()).filter(Boolean);
    }
  }

  const citeKey = raw.citation_key || raw.citationKey || "";
  const relevance = raw.relevance_score ?? raw.relevanceScore ?? 0.0;
  const venue = raw.venue || (raw.source === "arxiv" ? "arXiv" : "Academic Publication");
  const category = raw.category || "methodology";

  return {
    id: String(raw.id),
    projectId: raw.project_id || raw.projectId || projectId,
    project_id: raw.project_id || raw.projectId || projectId,
    citationKey: citeKey,
    citation_key: citeKey,
    title: raw.title || "Untitled Paper",
    authors: authorsList,
    year: raw.year ?? raw.published_year ?? null,
    published_year: raw.year ?? raw.published_year ?? null,
    venue,
    abstract: raw.abstract || "",
    url: raw.url || "",
    doi: raw.doi || null,
    bibtex: raw.bibtex || "",
    relevanceScore: Number(relevance),
    relevance_score: Number(relevance),
    category,
    source: raw.source || "unknown",
    createdAt: raw.created_at || raw.createdAt || new Date().toISOString(),
    created_at: raw.created_at || raw.createdAt || new Date().toISOString(),
  };
}


function normalizeProject(raw: any): Project {
  const id = String(raw.id);
  const targetType = (raw.target_type || raw.targetType || "report") as "report" | "ieee";
  const createdAt = raw.created_at || raw.createdAt || new Date().toISOString();
  const lastActive = raw.updated_at || raw.lastActive || createdAt;
  const artifactCount = Number(raw.artifact_count ?? raw.artifactCount ?? raw.artifacts?.length ?? 0);
  const documentCount = Number(raw.document_count ?? raw.documentCount ?? raw.documents?.length ?? 0);

  const artifacts = (raw.artifacts || []).map((a: any) => normalizeArtifact(a, id));
  const messages = (raw.messages || []).map((m: any) => normalizeChatMessage(m, id));
  const documents = (raw.documents || []).map((d: any) => normalizeGeneratedDocument(d, id));

  return {
    id,
    title: raw.title || "Untitled",
    description: raw.description || "",
    targetType,
    target_type: targetType,
    tags: raw.tags && raw.tags.length > 0 ? raw.tags : targetType === "ieee" ? ["Research", "Paper"] : ["Engineering", "Report"],
    createdAt,
    created_at: createdAt,
    lastActive,
    status: raw.status || "active",
    artifactCount,
    artifact_count: artifactCount,
    documentCount,
    document_count: documentCount,
    artifacts,
    messages,
    documents,
  };
}

// ─── Seed Data for Offline Fallback ──────────────────────────────────────────

const SEED_PROJECTS: Project[] = [
  {
    id: "proj-1",
    title: "Autonomous Drone Swarm Navigation",
    description: "Multi-agent path planning using reinforcement learning and mesh telemetry",
    targetType: "ieee",
    target_type: "ieee",
    tags: ["Robotics", "Reinforcement Learning", "Multi-Agent"],
    createdAt: "2026-10-10T09:00:00Z",
    created_at: "2026-10-10T09:00:00Z",
    lastActive: "2026-10-22T08:30:00Z",
    status: "active",
    artifactCount: 2,
    artifact_count: 2,
    documentCount: 1,
    document_count: 1,
    artifacts: [
      {
        id: "art-1",
        projectId: "proj-1",
        project_id: "proj-1",
        fileName: "drone_arch_diagram.png",
        file_name: "drone_arch_diagram.png",
        fileType: "image",
        file_type: "image",
        filePath: "/uploads/drone_arch_diagram.png",
        file_path: "/uploads/drone_arch_diagram.png",
        fileSize: "1.2 MB",
        file_size: "1.2 MB",
        uploadedAt: "2026-10-10T10:00:00Z",
        uploaded_at: "2026-10-10T10:00:00Z",
      },
      {
        id: "art-2",
        projectId: "proj-1",
        project_id: "proj-1",
        fileName: "rl_training_results.csv",
        file_name: "rl_training_results.csv",
        fileType: "other",
        file_type: "other",
        filePath: "/uploads/rl_training_results.csv",
        file_path: "/uploads/rl_training_results.csv",
        fileSize: "48 KB",
        file_size: "48 KB",
        uploadedAt: "2026-10-11T14:00:00Z",
        uploaded_at: "2026-10-11T14:00:00Z",
        previewText: "epoch,reward,loss\n1,0.23,2.14\n2,0.31,1.98\n3,0.45,1.72",
      },
    ],
    messages: [
      {
        id: "msg-1",
        projectId: "proj-1",
        project_id: "proj-1",
        role: "user",
        content: "Summarize the uploaded architecture diagram and suggest improvements.",
        timestamp: "2026-10-11T10:05:00Z",
      },
      {
        id: "msg-2",
        projectId: "proj-1",
        project_id: "proj-1",
        role: "assistant",
        content:
          "Based on the **drone swarm architecture diagram**, I can identify the coordinator MARL node and follower mesh relays.\n\n**Suggested improvements:**\n1. Add fault-tolerant handoff protocol for dropout\n2. Consider hierarchical policy to minimize packet overhead\n3. Integrate shared replay buffer.",
        timestamp: "2026-10-11T10:06:00Z",
      },
    ],
    documents: [
      {
        id: "doc-1",
        projectId: "proj-1",
        project_id: "proj-1",
        title: "Drone_Swarm_Research_Paper_Draft_v1",
        docType: "ieee",
        doc_type: "ieee",
        format: "pdf",
        pageCount: 5,
        page_count: 5,
        createdAt: "2026-10-12T16:00:00Z",
        created_at: "2026-10-12T16:00:00Z",
        downloadUrl: "#",
        download_url: "#",
        previewContent:
          "# Autonomous Drone Swarm Navigation Using Multi-Agent Reinforcement Learning\n\n## Abstract\nThis paper proposes a novel MARL-based approach to drone swarm path planning in dynamic GPS-denied environments.",
      },
    ],
  },
  {
    id: "proj-2",
    title: "IoT-Based Smart Campus Energy Monitor",
    description: "Sensor network with ML anomaly detection for proactive energy conservation",
    targetType: "report",
    target_type: "report",
    tags: ["IoT", "GreenTech", "Anomaly Detection"],
    createdAt: "2026-10-14T13:30:00Z",
    created_at: "2026-10-14T13:30:00Z",
    lastActive: "2026-10-21T16:15:00Z",
    status: "active",
    artifactCount: 1,
    artifact_count: 1,
    documentCount: 0,
    document_count: 0,
    artifacts: [
      {
        id: "art-3",
        projectId: "proj-2",
        project_id: "proj-2",
        fileName: "energy_sensor_spec.pdf",
        file_name: "energy_sensor_spec.pdf",
        fileType: "pdf",
        file_type: "pdf",
        filePath: "/uploads/energy_sensor_spec.pdf",
        file_path: "/uploads/energy_sensor_spec.pdf",
        fileSize: "560 KB",
        file_size: "560 KB",
        uploadedAt: "2026-10-15T09:30:00Z",
        uploaded_at: "2026-10-15T09:30:00Z",
      },
    ],
    messages: [],
    documents: [],
  },
];

const AGENT_STAGES = [
  "Analyzing project context…",
  "Reviewing uploaded artifacts…",
  "Synthesizing recommendations…",
  "Ready",
];


const GEN_LABELS: Record<GenerationStage, string> = {
  idle: "",
  aggregating: "Aggregating artifacts & notes…",
  structuring: "Synthesizing literature & structure…",
  compiling: "Compiling output document…",
  done: "Document ready!",
};

// ─── Context Interface ────────────────────────────────────────────────────────

interface WorkspaceContextValue {
  // State
  currentView: AppView;
  projects: Project[];
  activeProject: Project | null;
  selectedProjectId: string | null;
  isBackendOnline: boolean;
  isBackendConnected: boolean; // alias for HomeView compatibility
  searchQuery: string;
  setSearchQuery: (query: string) => void;

  // Active Project Collections
  artifacts: Artifact[];
  messages: ChatMessage[];
  generatedDocuments: GeneratedDocument[];
  literature: LiteratureReference[];
  isLiteratureLoading: boolean;

  // Literature Actions
  fetchLiterature: (projectId?: string) => Promise<void>;
  searchLiterature: (query: string, maxResults?: number) => Promise<void>;
  removeLiteratureReference: (paperId: string) => Promise<void>;
  clearAllLiterature: () => Promise<void>;

  // Knowledge Graph State & Actions
  graphData: KnowledgeGraphData | null;
  isGraphLoading: boolean;
  fetchGraph: (projectId?: string) => Promise<void>;
  confirmGraphNode: (nodeId: string, approved: boolean, updatedLabel?: string) => Promise<void>;
  deleteGraphNode: (nodeId: string) => Promise<void>;
  extractGraph: (text: string, sourceType?: string, sourceName?: string) => Promise<void>;
  rebuildGraph: (projectId?: string, clearExisting?: boolean) => Promise<void>;

  // Agent State

  isAgentTyping: boolean;
  agentStatus: string;
  generationStage: GenerationStage;
  generationLabel: string;

  // Actions (Specification Names)
  handleCreateProject: (title: string, targetType: "report" | "ieee", description?: string, tags?: string[]) => Promise<Project>;
  handleSelectProject: (id: string) => Promise<void>;
  handleBackToHome: () => Promise<void>;
  handleUploadFile: (file: File) => Promise<void>;
  handleDeleteArtifact: (artifactId: string) => Promise<void>;
  handleDeleteDocument: (docId: string) => Promise<void>;
  handleStopDocument: (docId: string) => Promise<void>;
  handleSendMessage: (content: string) => Promise<void>;
  handleGenerateDoc: (config: GenerateDocForm & { title?: string }) => Promise<void>;
  handleDownloadDoc: (arg1: string, arg2?: string, arg3?: string, targetFormat?: "pdf" | "docx") => Promise<void>;
  handleRenameProject: (id: string, newTitle: string) => Promise<void>;
  addMessage: (message: ChatMessage) => void;
  registerStreamAbort: (controller: AbortController | null) => void;
  abortActiveStream: () => void;

  // Backwards-Compatible Aliases
  createProject: (form: CreateProjectForm) => void;
  selectProject: (id: string) => void;
  goHome: () => void;
  uploadArtifacts: (projectId: string, files: File[]) => void;
  deleteArtifact: (id: string) => void;
  deleteDocument: (id: string) => void;
  stopDocument: (id: string) => Promise<void>;
  sendChatMessage: (projectId: string, content: string) => void;
  generateDocument: (projectId: string, form: GenerateDocForm) => void;
  downloadDocument: (doc: GeneratedDocument, format: "pdf" | "docx") => Promise<void>;
  deleteProject: (id: string) => void;
  renameProject: (id: string, newTitle: string) => void;
  refreshProjects: () => Promise<void>;
  deleteLiterature: (paperId: string) => Promise<void>;
  deleteLiteratureReference: (paperId: string) => Promise<void>;
  refreshDocuments: (projectId?: string) => Promise<void>;
}

const WorkspaceContext = createContext<WorkspaceContextValue | null>(null);

// ─── Provider Component ───────────────────────────────────────────────────────

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const [currentView, setCurrentView] = useState<AppView>("home");
  const [projects, setProjects] = useState<Project[]>(SEED_PROJECTS);
  const [activeProject, setActiveProject] = useState<Project | null>(null);
  const [isBackendOnline, setIsBackendOnline] = useState<boolean>(false);
  const [searchQuery, setSearchQuery] = useState<string>("");

  const [isAgentTyping, setIsAgentTyping] = useState<boolean>(false);
  const [agentStatus, setAgentStatus] = useState<string>(AGENT_STAGES[AGENT_STAGES.length - 1]);
  const [generationStage, setGenerationStage] = useState<GenerationStage>("idle"); void setGenerationStage;
  const [literature, setLiterature] = useState<LiteratureReference[]>([]);
  const [isLiteratureLoading, setIsLiteratureLoading] = useState<boolean>(false);
  const [graphData, setGraphData] = useState<KnowledgeGraphData | null>(null);
  const [isGraphLoading, setIsGraphLoading] = useState<boolean>(false);


  const agentTimers = useRef<ReturnType<typeof setTimeout>[]>([]);
  const activeStreamAbortControllerRef = useRef<AbortController | null>(null);

  const registerStreamAbort = useCallback((controller: AbortController | null) => {
    activeStreamAbortControllerRef.current = controller;
  }, []);

  const abortActiveStream = useCallback(() => {
    if (activeStreamAbortControllerRef.current) {
      activeStreamAbortControllerRef.current.abort();
      activeStreamAbortControllerRef.current = null;
    }
  }, []);

  const addMessage = useCallback((message: ChatMessage) => {
    setActiveProject((prev) => {
      if (!prev) return null;
      return {
        ...prev,
        messages: [...(prev.messages || []), message],
      };
    });
  }, []);

  // ── Polling Backend Health ──────────────────────────────────────────────────

  const checkHealthStatus = useCallback(async () => {
    const online = await api.checkHealth();
    setIsBackendOnline(online);
    return online;
  }, []);

  useEffect(() => {
    let isMounted = true;
    checkHealthStatus().then((online) => {
      if (online && isMounted) {
        refreshProjectsList();
      }
    });

    const interval = setInterval(async () => {
      const online = await checkHealthStatus();
      if (online && isMounted && currentView === "home") {
        refreshProjectsList();
      }
    }, 6000);

    return () => {
      isMounted = false;
      clearInterval(interval);
    };
  }, [currentView, checkHealthStatus]);

  // ── Projects Refresh ────────────────────────────────────────────────────────

  const refreshProjectsList = useCallback(async () => {
    try {
      const data = await api.getProjects(searchQuery);
      if (Array.isArray(data) && data.length > 0) {
        setProjects(data.map(normalizeProject));
      } else if (Array.isArray(data) && data.length === 0 && !searchQuery) {
        // If DB is completely empty, initialize with seed data if needed or keep empty
        setProjects([]);
      }
    } catch {
      // Offline fallback: keep current in-memory projects
    }
  }, [searchQuery]);

  const refreshDocuments = useCallback(
    async (projectId?: string) => {
      const pId = projectId || activeProject?.id;
      if (!pId || !isBackendOnline) return;
      try {
        const rawDocs = await api.getDocuments(pId);
        const normalized = rawDocs.map((d: any) => normalizeGeneratedDocument(d, pId));
        setActiveProject((prev) => {
          if (!prev || prev.id !== pId) return prev;
          return {
            ...prev,
            documents: normalized,
            documentCount: normalized.length,
            document_count: normalized.length,
          };
        });
      } catch (err) {
        console.warn("Failed to refresh documents:", err);
      }
    },
    [activeProject?.id, isBackendOnline]
  );

  // Trigger search filter refresh when searchQuery changes
  useEffect(() => {
    if (isBackendOnline) {
      refreshProjectsList();
    }
  }, [searchQuery, isBackendOnline, refreshProjectsList]);

  // Reactive polling while any artifact in the active project is indexing
  useEffect(() => {
    if (!isBackendOnline || !activeProject) return;
    const hasIndexing = activeProject.artifacts?.some((a) => a.status === "indexing");
    if (!hasIndexing) return;

    const interval = setInterval(async () => {
      try {
        const details = await api.getProjectDetails(activeProject.id);
        const normalized = normalizeProject(details);
        setActiveProject((prev) => {
          if (!prev || prev.id !== activeProject.id) return prev;
          return {
            ...prev,
            artifacts: normalized.artifacts,
            artifactCount: normalized.artifactCount,
            artifact_count: normalized.artifact_count,
          };
        });
      } catch (err) {
        console.warn("Artifact indexing polling error:", err);
      }
    }, 2500);

    return () => clearInterval(interval);
  }, [isBackendOnline, activeProject?.id, activeProject?.artifacts]);

  // Reactive polling while any document in the active project is generating or compiling
  useEffect(() => {
    if (!isBackendOnline || !activeProject) return;
    const generatingDocs = activeProject.documents?.filter(
      (d) => d.status === "generating" || d.status === "compiling"
    );
    if (!generatingDocs || generatingDocs.length === 0) return;

    const interval = setInterval(async () => {
      try {
        let hasChanges = false;
        const currentDocs = activeProject.documents || [];
        const updatedDocs: (GeneratedDocument | null)[] = await Promise.all(
          currentDocs.map(async (doc) => {
            if (doc.status !== "generating" && doc.status !== "compiling") {
              return doc;
            }
            try {
              const statusData = await api.getDocumentStatus(activeProject.id, doc.id);
              if (
                statusData.status !== doc.status ||
                statusData.progress_percent !== doc.progressPercent ||
                statusData.current_section !== doc.currentSection
              ) {
                hasChanges = true;
                if (statusData.status === "ready") {
                  toast.success(`"${doc.title}" generated successfully!`);
                } else if (statusData.status === "failed") {
                  toast.error(`"${doc.title}" generation failed.`);
                }
                return {
                  ...doc,
                  status: statusData.status,
                  currentSection: statusData.current_section || doc.currentSection,
                  current_section: statusData.current_section || doc.current_section,
                  progressPercent: statusData.progress_percent ?? doc.progressPercent,
                  progress_percent: statusData.progress_percent ?? doc.progress_percent,
                };
              }
            } catch (statusErr: any) {
              if (statusErr.status === 404 || String(statusErr.message).includes("404")) {
                hasChanges = true;
                return null;
              }
            }
            return doc;
          })
        );

        if (hasChanges) {
          const filtered = updatedDocs.filter((d): d is GeneratedDocument => d !== null);
          setActiveProject((prev) => {
            if (!prev || prev.id !== activeProject.id) return prev;
            return {
              ...prev,
              documents: filtered,
              documentCount: filtered.length,
              document_count: filtered.length,
            };
          });
        }
      } catch (pollErr) {
        console.warn("Document status polling error:", pollErr);
      }
    }, 2000);

    return () => clearInterval(interval);
  }, [isBackendOnline, activeProject?.id, activeProject?.documents]);

  // ── Literature Fetching & Management ────────────────────────────────────────

  const fetchLiterature = useCallback(
    async (projectIdToFetch?: string) => {
      const targetId = projectIdToFetch || activeProject?.id;
      if (!targetId) return;
      if (!isBackendOnline) {
        setLiterature([]);
        return;
      }
      setIsLiteratureLoading(true);
      try {
        const rawRefs = await api.getProjectLiterature(targetId);
        const normalized = rawRefs.map((r) => normalizeLiteratureReference(r, targetId));
        setLiterature(normalized);
      } catch (err) {
        console.warn("Failed to fetch project literature:", err);
      } finally {
        setIsLiteratureLoading(false);
      }
    },
    [activeProject?.id, isBackendOnline]
  );

  const searchLiterature = useCallback(
    async (query: string, maxResults: number = 5) => {
      if (!activeProject?.id || !isBackendOnline) return;
      setIsLiteratureLoading(true);
      try {
        const results = await api.searchProjectLiterature(activeProject.id, query, maxResults);
        const normalized = results.map((r) => normalizeLiteratureReference(r, activeProject.id));
        setLiterature(normalized);
        toast.success(`Discovered & cached ${normalized.length} research paper(s)`);
      } catch (err: any) {
        toast.error(`Literature search failed: ${err.message || err}`);
      } finally {
        setIsLiteratureLoading(false);
      }
    },
    [activeProject?.id, isBackendOnline]
  );

  const removeLiteratureReference = useCallback(
    async (paperId: string) => {
      if (!activeProject?.id) return;
      try {
        await api.deleteProjectLiterature(activeProject.id, paperId);
        setLiterature((prev) =>
          prev.filter(
            (p) =>
              p.id !== paperId &&
              p.citation_key !== paperId &&
              p.citationKey !== paperId
          )
        );
        toast.success("Reference removed from project literature");
      } catch (err: any) {
        toast.error(`Failed to delete reference: ${err.message || err}`);
      }
    },
    [activeProject?.id]
  );

  const clearAllLiterature = useCallback(async () => {
    if (!activeProject?.id) return;
    try {
      await api.clearProjectLiterature(activeProject.id);
      setLiterature([]);
      toast.success("All saved references removed completely");
    } catch (err: any) {
      toast.error(`Failed to clear references: ${err.message || err}`);
    }
  }, [activeProject?.id]);

  // ── Knowledge Graph Handlers ───────────────────────────────────────────────
  const fetchGraph = useCallback(
    async (projectIdToFetch?: string) => {
      const targetId = projectIdToFetch || activeProject?.id;
      if (!targetId) return;
      if (!isBackendOnline) {
        setGraphData({ nodes: [], edges: [] });
        return;
      }
      setIsGraphLoading(true);
      try {
        const data = await api.getProjectGraph(targetId);
        setGraphData(data);
      } catch (err) {
        console.warn("Failed to fetch project knowledge graph:", err);
      } finally {
        setIsGraphLoading(false);
      }
    },
    [activeProject?.id, isBackendOnline]
  );

  const confirmGraphNode = useCallback(
    async (nodeId: string, approved: boolean, updatedLabel?: string) => {
      if (!activeProject?.id) return;
      try {
        await api.confirmOrRejectGraphNode(activeProject.id, nodeId, {
          approved,
          updated_label: updatedLabel,
        });
        toast.success(
          approved ? "Node confirmed in project knowledge graph" : "Candidate node rejected and removed"
        );
        await fetchGraph(activeProject.id);
      } catch (err: any) {
        toast.error(`Failed to update graph node: ${err.message}`);
      }
    },
    [activeProject?.id, fetchGraph]
  );

  const deleteGraphNode = useCallback(
    async (nodeId: string) => {
      if (!activeProject?.id) return;
      try {
        await api.deleteGraphNode(activeProject.id, nodeId);
        toast.success("Node removed from graph");
        await fetchGraph(activeProject.id);
      } catch (err: any) {
        toast.error(`Failed to delete node: ${err.message}`);
      }
    },
    [activeProject?.id, fetchGraph]
  );

  const extractGraph = useCallback(
    async (text: string, sourceType: string = "chat", sourceName: string = "manual_note") => {
      if (!activeProject?.id) return;
      try {
        const res = await api.extractProjectGraph(activeProject.id, {
          text,
          source_type: sourceType,
          source_name: sourceName,
          speaker_role: "user",
        });
        toast.success(
          `Extracted ${res.added_entities} entities and ${res.added_relations} relations`
        );
        await fetchGraph(activeProject.id);
      } catch (err: any) {
        toast.error(`Extraction error: ${err.message}`);
      }
    },
    [activeProject?.id, fetchGraph]
  );

  const rebuildGraph = useCallback(
    async (projectIdToRebuild?: string, clearExisting: boolean = false) => {
      const targetId = projectIdToRebuild || activeProject?.id;
      if (!targetId) return;
      setIsGraphLoading(true);
      try {
        const res = await api.rebuildProjectGraph(targetId, clearExisting);
        toast.success(
          `Knowledge graph updated! Generated ${res.total_nodes} nodes from ${res.artifacts_processed} artifacts & ${res.messages_processed} turns.`
        );
        await fetchGraph(targetId);
      } catch (err: any) {
        toast.error(`Failed to build graph: ${err.message}`);
      } finally {
        setIsGraphLoading(false);
      }
    },
    [activeProject?.id, fetchGraph]
  );

  // Synchronize literature & knowledge graph whenever active project changes
  useEffect(() => {
    if (activeProject?.id) {
      fetchLiterature(activeProject.id);
      fetchGraph(activeProject.id);
    } else {
      setLiterature([]);
      setGraphData(null);
    }
  }, [activeProject?.id, fetchLiterature, fetchGraph]);

  // ── Actions Implementation ──────────────────────────────────────────────────


  /**
   * 1. Create Project
   */
  const handleCreateProject = useCallback(
    async (
      title: string,
      targetType: "report" | "ieee",
      description?: string,
      tags?: string[]
    ): Promise<Project> => {
      const trimmedTitle = title.trim();
      const trimmedDesc = description?.trim() || "";

      if (isBackendOnline) {
        try {
          const raw = await api.createProject({
            title: trimmedTitle,
            target_type: targetType,
            description: trimmedDesc,
          });
          const newProj = normalizeProject({
            ...raw,
            tags: tags && tags.length > 0 ? tags : targetType === "ieee" ? ["Research", "Paper"] : ["Engineering", "Report"],
            artifacts: [],
            messages: [],
            documents: [],
          });

          setProjects((prev) => [newProj, ...prev]);
          setActiveProject(newProj);
          setCurrentView("workspace");
          return newProj;
        } catch (err: any) {
          toast.error(`Backend error: ${err.message}. Created in offline mode.`);
        }
      }

      // Offline / Fallback Creation
      const now = new Date().toISOString();
      const fallbackProj: Project = {
        id: `proj-${Date.now()}`,
        title: trimmedTitle,
        description: trimmedDesc,
        targetType,
        target_type: targetType,
        tags: tags && tags.length > 0 ? tags : targetType === "ieee" ? ["Research", "Paper"] : ["Engineering", "Report"],
        createdAt: now,
        created_at: now,
        lastActive: now,
        status: "active",
        artifactCount: 0,
        artifact_count: 0,
        documentCount: 0,
        document_count: 0,
        artifacts: [],
        messages: [],
        documents: [],
      };

      setProjects((prev) => [fallbackProj, ...prev]);
      setActiveProject(fallbackProj);
      setCurrentView("workspace");
      return fallbackProj;
    },
    [isBackendOnline]
  );

  /**
   * 2. Select Project (Fetch full details from backend)
   */
  const handleSelectProject = useCallback(
    async (id: string) => {
      if (isBackendOnline) {
        try {
          const details = await api.getProjectDetails(id);
          const normalized = normalizeProject(details);
          setActiveProject(normalized);
          setCurrentView("workspace");
          return;
        } catch (err: any) {
          console.warn("Failed to fetch project details from backend, falling back to local state", err);
        }
      }

      // Local / Offline fallback
      const found = projects.find((p) => p.id === id);
      if (found) {
        setActiveProject(found);
      }
      setCurrentView("workspace");
    },
    [isBackendOnline, projects]
  );

  /**
   * 3. Back to Home
   */
  const handleBackToHome = useCallback(async () => {
    abortActiveStream();
    setActiveProject(null);
    setCurrentView("home");
    if (isBackendOnline) {
      await refreshProjectsList();
    }
  }, [abortActiveStream, isBackendOnline, refreshProjectsList]);

  /**
   * 4. Upload File
   */
  const handleUploadFile = useCallback(
    async (file: File) => {
      if (!activeProject) return;

      if (isBackendOnline) {
        try {
          const raw = await api.uploadArtifact(activeProject.id, file);
          const newArt = normalizeArtifact(raw, activeProject.id);

          setActiveProject((prev) => {
            if (!prev) return null;
            const updatedArts = [newArt, ...(prev.artifacts || [])];
            return {
              ...prev,
              artifacts: updatedArts,
              artifactCount: updatedArts.length,
              artifact_count: updatedArts.length,
            };
          });

          setProjects((prev) =>
            prev.map((p) =>
              p.id === activeProject.id
                ? {
                    ...p,
                    artifactCount: (p.artifactCount || 0) + 1,
                    artifact_count: (p.artifact_count || 0) + 1,
                  }
                : p
            )
          );
          toast.success(`"${file.name}" uploaded successfully`);
          return;
        } catch (err: any) {
          toast.error(`Upload error: ${err.message}. Added locally.`);
        }
      }

      // Offline upload mock
      const ext = file.name.split(".").pop()?.toLowerCase() ?? "";
      const fileType =
        ext === "pdf" ? "pdf" :
        ext === "docx" ? "docx" :
        ["png", "jpg", "jpeg", "gif", "svg"].includes(ext) ? "image" :
        ["md", "txt"].includes(ext) ? "note" :
        ["py", "js", "ts", "ipynb"].includes(ext) ? "code" : "other";

      const sizeKB = file.size / 1024;
      const fileSize = sizeKB > 1024 ? `${(sizeKB / 1024).toFixed(1)} MB` : `${sizeKB.toFixed(0)} KB`;

      const fallbackArt: Artifact = {
        id: `art-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        projectId: activeProject.id,
        project_id: activeProject.id,
        fileName: file.name,
        file_name: file.name,
        fileType,
        file_type: fileType,
        filePath: `/uploads/${file.name}`,
        file_path: `/uploads/${file.name}`,
        fileSize,
        file_size: fileSize,
        uploadedAt: new Date().toISOString(),
        uploaded_at: new Date().toISOString(),
      };

      setActiveProject((prev) => {
        if (!prev) return null;
        const updatedArts = [fallbackArt, ...(prev.artifacts || [])];
        return {
          ...prev,
          artifacts: updatedArts,
          artifactCount: updatedArts.length,
          artifact_count: updatedArts.length,
        };
      });

      setProjects((prev) =>
        prev.map((p) =>
          p.id === activeProject.id
            ? {
                ...p,
                artifactCount: (p.artifactCount || 0) + 1,
                artifact_count: (p.artifact_count || 0) + 1,
              }
            : p
        )
      );
      toast.success(`"${file.name}" added to project`);
    },
    [activeProject, isBackendOnline]
  );

  /**
   * 5. Delete Artifact
   */
  const handleDeleteArtifact = useCallback(
    async (artifactId: string) => {
      if (!activeProject) return;

      if (isBackendOnline) {
        try {
          await api.deleteArtifact(activeProject.id, artifactId);
        } catch (err: any) {
          console.warn("Failed to delete artifact on backend:", err.message);
        }
      }

      setActiveProject((prev) => {
        if (!prev) return null;
        const updatedArts = (prev.artifacts || []).filter((a) => a.id !== artifactId);
        return {
          ...prev,
          artifacts: updatedArts,
          artifactCount: updatedArts.length,
          artifact_count: updatedArts.length,
        };
      });

      setProjects((prev) =>
        prev.map((p) =>
          p.id === activeProject.id
            ? {
                ...p,
                artifactCount: Math.max(0, (p.artifactCount || 0) - 1),
                artifact_count: Math.max(0, (p.artifact_count || 0) - 1),
              }
            : p
        )
      );
      toast.success("Artifact removed");
    },
    [activeProject, isBackendOnline]
  );

  /**
   * 6. Send Chat Message (Instant UI update + backend API call + 1s mock response)
   */
  const handleSendMessage = useCallback(
    async (content: string) => {
      if (!activeProject || !content.trim()) return;

      const userText = content.trim();
      const userMsgId = `msg-${Date.now()}`;
      const now = new Date().toISOString();

      const userMsg: ChatMessage = {
        id: userMsgId,
        projectId: activeProject.id,
        project_id: activeProject.id,
        role: "user",
        content: userText,
        timestamp: now,
      };

      // 1. Immediately append user message to UI
      setActiveProject((prev) => {
        if (!prev) return null;
        return {
          ...prev,
          messages: [...(prev.messages || []), userMsg],
        };
      });

      setIsAgentTyping(true);
      setAgentStatus("Analyzing project context…");

      // 2. Send to backend if online
      if (isBackendOnline) {
        try {
          await api.sendMessage(activeProject.id, userText, "user");
        } catch (err) {
          console.warn("Failed to save chat message to backend:", err);
        }
      }

      // 3. Clear existing timers and trigger 1-second automated assistant response
      agentTimers.current.forEach(clearTimeout);
      agentTimers.current = [];

      const statusTimer = setTimeout(() => {
        setAgentStatus("Synthesizing response…");
      }, 500);
      agentTimers.current.push(statusTimer);

      const responseTimer = setTimeout(async () => {
        const assistantText = `I've analyzed your input: **"${userText.slice(0, 75)}${userText.length > 75 ? "…" : ""}"**\n\nHere is how we can integrate this into your ${
          activeProject.targetType === "ieee" ? "Research Paper" : "Project Report"
        }:\n\n- **Artifact Context**: Cross-referenced with your uploaded documentation.\n- **Methodology Recommendation**: Formulate the problem statement and include mathematical definitions.\n- **Next Step**: Shall I generate an updated draft in the right pane?`;

        const assistantMsg: ChatMessage = {
          id: `msg-${Date.now()}-ai`,
          projectId: activeProject.id,
          project_id: activeProject.id,
          role: "assistant",
          content: assistantText,
          timestamp: new Date().toISOString(),
        };

        // Persist assistant response to backend if online
        if (isBackendOnline) {
          try {
            await api.sendMessage(activeProject.id, assistantText, "assistant");
          } catch {
            // ignore
          }
        }

        setActiveProject((prev) => {
          if (!prev) return null;
          return {
            ...prev,
            messages: [...(prev.messages || []), assistantMsg],
          };
        });

        setIsAgentTyping(false);
        setAgentStatus("Ready");
      }, 1000);
      agentTimers.current.push(responseTimer);
    },
    [activeProject, isBackendOnline]
  );

  /**
   * 7. Generate Document (PDF or Word deliverable)
   */
  const handleGenerateDoc = useCallback(
    async (config: GenerateDocForm & { title?: string }) => {
      if (!activeProject) return;

      const defaultTitle =
        config.title?.trim() ||
        `${config.docType === "ieee" ? "Research_Paper" : "Project_Report"}_${Date.now().toString().slice(-4)}`;

      if (isBackendOnline) {
        try {
          const raw = await api.generateDocument(activeProject.id, {
            doc_type: config.docType,
            format: config.format,
            page_count: config.targetPages,
            title: defaultTitle,
          });
          const newDoc = normalizeGeneratedDocument(raw, activeProject.id);

          setActiveProject((prev) => {
            if (!prev) return null;
            const updatedDocs = [newDoc, ...(prev.documents || [])];
            return {
              ...prev,
              documents: updatedDocs,
              documentCount: updatedDocs.length,
              document_count: updatedDocs.length,
            };
          });

          setProjects((prev) =>
            prev.map((p) =>
              p.id === activeProject.id
                ? {
                    ...p,
                    documentCount: (p.documentCount || 0) + 1,
                    document_count: (p.document_count || 0) + 1,
                  }
                : p
            )
          );

          toast.info("Document generation started in background.");
        } catch (err: any) {
          toast.error(`Generation error: ${err.message}`);
        }
      } else {
        const newDoc: GeneratedDocument = {
          id: `doc-${Date.now()}`,
          projectId: activeProject.id,
          project_id: activeProject.id,
          title: defaultTitle,
          docType: config.docType,
          doc_type: config.docType,
          format: config.format,
          pageCount: config.targetPages,
          page_count: config.targetPages,
          status: "ready",
          currentSection: "Synthesized locally",
          progressPercent: 100,
          createdAt: new Date().toISOString(),
          created_at: new Date().toISOString(),
          downloadUrl: "#",
          download_url: "#",
          previewContent: "",
        };

        setActiveProject((prev) => {
          if (!prev) return null;
          const updatedDocs = [newDoc, ...(prev.documents || [])];
          return {
            ...prev,
            documents: updatedDocs,
            documentCount: updatedDocs.length,
            document_count: updatedDocs.length,
          };
        });

        toast.success("Document generated successfully!");
      }
    },
    [activeProject, isBackendOnline]
  );

  /**
   * 8. Native Desktop File Saving (Tauri "Save As..." Dialog)
   */
  const handleDownloadDoc = useCallback(
    async (arg1: string, arg2?: string, arg3?: string, targetFormat?: "pdf" | "docx") => {
      // Support both handleDownloadDoc(docId, fileName) and handleDownloadDoc(projectId, docId, fileName, format)
      let pId = activeProject?.id || "";
      let docId = arg1;
      let fileName = arg2 || `document_${docId}.pdf`;
      let format = targetFormat;

      if (arg3 !== undefined) {
        pId = arg1;
        docId = arg2 || "";
        fileName = arg3;
      }

      if (!format) {
        const ext = fileName.split(".").pop()?.toLowerCase();
        if (ext === "pdf" || ext === "docx") {
          format = ext as "pdf" | "docx";
        }
      }

      if (!pId || !docId) {
        toast.error("Invalid document or project ID for download");
        return;
      }

      try {
        // 1. Fetch binary data from backend with format
        const url = api.getDownloadUrl(pId, docId, format);
        const response = await fetch(url);
        if (!response.ok) {
          throw new Error(`Failed to fetch file from backend (${response.status})`);
        }
        const arrayBuffer = await response.arrayBuffer();
        const uint8Array = new Uint8Array(arrayBuffer);

        // 2. Open native OS Save Dialog
        const suggestedExtension = format || fileName.split(".").pop() || "pdf";
        const filterName = suggestedExtension === "pdf" ? "PDF Document" : "Word Document (.docx)";
        const filePath = await save({
          defaultPath: fileName,
          filters: [
            {
              name: filterName,
              extensions: [suggestedExtension],
            },
          ],
        });

        // If user canceled the dialog
        if (!filePath) return;

        // 3. Write directly to the chosen disk location
        await writeFile(filePath, uint8Array);
        toast.success(`File saved successfully: ${filePath}`);
      } catch (error: any) {
        console.error("Native save error:", error);

        // Fallback to web browser anchor download if native dialog/fs is unavailable
        try {
          const url = api.getDownloadUrl(pId, docId, format);
          const link = document.createElement("a");
          link.href = url;
          link.download = fileName;
          link.target = "_blank";
          link.rel = "noopener noreferrer";
          document.body.appendChild(link);
          link.click();
          document.body.removeChild(link);
          toast.success(`Download started: ${fileName}`);
        } catch {
          toast.error("Failed to save file.");
        }
      }
    },
    [activeProject]
  );

  /**
   * 9. Delete Generated Document
   */
  const handleDeleteDocument = useCallback(
    async (docId: string) => {
      if (!activeProject) return;

      if (isBackendOnline) {
        try {
          await api.deleteDocument(activeProject.id, docId);
        } catch (err: any) {
          console.warn("Failed to delete document on backend:", err.message);
        }
      }

      setActiveProject((prev) => {
        if (!prev) return null;
        const updatedDocs = (prev.documents || []).filter((d) => d.id !== docId);
        return {
          ...prev,
          documents: updatedDocs,
          documentCount: updatedDocs.length,
          document_count: updatedDocs.length,
        };
      });

      setProjects((prev) =>
        prev.map((p) =>
          p.id === activeProject.id
            ? {
                ...p,
                documentCount: Math.max(0, (p.documentCount || 1) - 1),
                document_count: Math.max(0, (p.document_count || 1) - 1),
              }
            : p
        )
      );

      toast.success("Document deleted");
    },
    [activeProject, isBackendOnline]
  );

  /**
   * 9. Rename Project
   */
  /**
   * Stop in-progress document generation and discard partial files
   */
  const handleStopDocument = useCallback(
    async (docId: string) => {
      if (!activeProject) return;

      const targetDoc = (activeProject.documents || []).find((d) => d.id === docId);
      const docTitle = targetDoc?.title || "Document";

      if (isBackendOnline) {
        try {
          await api.stopDocument(activeProject.id, docId);
        } catch (err: any) {
          console.warn("Failed to stop document generation on backend:", err.message);
          toast.error(`Failed to stop "${docTitle}": ${err.message}`);
          return;
        }
      }

      setActiveProject((prev) => {
        if (!prev) return null;
        const updatedDocs = (prev.documents || []).filter((d) => d.id !== docId);
        return {
          ...prev,
          documents: updatedDocs,
          documentCount: updatedDocs.length,
          document_count: updatedDocs.length,
        };
      });

      setProjects((prev) =>
        prev.map((p) =>
          p.id === activeProject.id
            ? {
                ...p,
                documentCount: Math.max(0, (p.documentCount || 1) - 1),
                document_count: Math.max(0, (p.document_count || 1) - 1),
              }
            : p
        )
      );

      toast.info(`Generation for "${docTitle}" stopped and discarded.`);
    },
    [activeProject, isBackendOnline]
  );

  const handleRenameProject = useCallback(
    async (id: string, newTitle: string) => {
      const trimmed = newTitle.trim();
      if (!trimmed) return;

      if (isBackendOnline) {
        try {
          await api.updateProject(id, { title: trimmed });
        } catch (err: any) {
          console.warn("Failed to update project title on backend:", err);
        }
      }

      setProjects((prev) =>
        prev.map((p) => (p.id === id ? { ...p, title: trimmed } : p))
      );

      setActiveProject((prev) => (prev && prev.id === id ? { ...prev, title: trimmed } : prev));
      toast.success("Project title updated");
    },
    [isBackendOnline]
  );

  /**
   * 10. Delete Project
   */
  const handleDeleteProject = useCallback(
    async (id: string) => {
      if (isBackendOnline) {
        try {
          await api.deleteProject(id);
        } catch (err: any) {
          console.warn("Failed to delete project on backend:", err);
        }
      }

      setProjects((prev) => prev.filter((p) => p.id !== id));
      if (activeProject?.id === id) {
        setActiveProject(null);
        setCurrentView("home");
      }
      toast.success("Project deleted");
    },
    [activeProject, isBackendOnline]
  );

  // ── Backward-compatible Wrappers ──────────────────────────────────────────

  const createProject = useCallback(
    (form: CreateProjectForm) => {
      handleCreateProject(form.title, form.targetType, form.description, form.tags);
    },
    [handleCreateProject]
  );

  const selectProject = useCallback(
    (id: string) => {
      handleSelectProject(id);
    },
    [handleSelectProject]
  );

  const goHome = useCallback(() => {
    handleBackToHome();
  }, [handleBackToHome]);

  const uploadArtifacts = useCallback(
    (_projectId: string, files: File[]) => {
      files.forEach(handleUploadFile);
    },
    [handleUploadFile]
  );

  const deleteArtifact = useCallback(
    (id: string) => {
      handleDeleteArtifact(id);
    },
    [handleDeleteArtifact]
  );

  const sendChatMessage = useCallback(
    (_projectId: string, content: string) => {
      handleSendMessage(content);
    },
    [handleSendMessage]
  );

  const generateDocument = useCallback(
    (_projectId: string, form: GenerateDocForm) => {
      handleGenerateDoc(form);
    },
    [handleGenerateDoc]
  );

  const downloadDocument = useCallback(
    async (doc: GeneratedDocument, format: "pdf" | "docx") => {
      const fileName = `${doc.title}.${format}`;
      const pId = doc.projectId || doc.project_id || activeProject?.id || "";
      await handleDownloadDoc(pId, doc.id, fileName, format);
    },
    [handleDownloadDoc, activeProject]
  );

  const deleteDocument = useCallback(
    (id: string) => {
      handleDeleteDocument(id);
    },
    [handleDeleteDocument]
  );

  const renameProject = useCallback(
    (id: string, newTitle: string) => {
      handleRenameProject(id, newTitle);
    },
    [handleRenameProject]
  );

  const deleteProject = useCallback(
    (id: string) => {
      handleDeleteProject(id);
    },
    [handleDeleteProject]
  );

  // Computed collections scoped to active project
  const activeArtifacts = activeProject?.artifacts || [];
  const activeMessages = activeProject?.messages || [];
  const activeDocuments = activeProject?.documents || [];

  const value: WorkspaceContextValue = {
    currentView,
    projects,
    activeProject,
    selectedProjectId: activeProject?.id || null,
    isBackendOnline,
    isBackendConnected: isBackendOnline,
    searchQuery,
    setSearchQuery,

    artifacts: activeArtifacts,
    messages: activeMessages,
    generatedDocuments: activeDocuments,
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

    isAgentTyping,

    agentStatus,
    generationStage,
    generationLabel: GEN_LABELS[generationStage],

    handleCreateProject,
    handleSelectProject,
    handleBackToHome,
    handleUploadFile,
    handleDeleteArtifact,
    handleDeleteDocument,
    handleStopDocument,
    handleSendMessage,
    handleGenerateDoc,
    handleDownloadDoc,
    handleRenameProject,
    addMessage,
    registerStreamAbort,
    abortActiveStream,

    createProject,
    selectProject,
    goHome,
    uploadArtifacts,
    deleteArtifact,
    deleteDocument,
    stopDocument: handleStopDocument,
    sendChatMessage,
    generateDocument,
    downloadDocument,
    deleteProject,
    renameProject,
    refreshProjects: refreshProjectsList,
    deleteLiterature: removeLiteratureReference,
    deleteLiteratureReference: removeLiteratureReference,
    refreshDocuments,
  };

  return (
    <WorkspaceContext.Provider value={value}>
      {children}
    </WorkspaceContext.Provider>
  );
}

export function useWorkspace() {
  const ctx = useContext(WorkspaceContext);
  if (!ctx) throw new Error("useWorkspace must be used within WorkspaceProvider");
  return ctx;
}
