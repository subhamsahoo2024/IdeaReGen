// ─── Core Domain Models ────────────────────────────────────────────────────────

export interface Project {
  id: string;
  title: string;
  description: string;
  targetType: "report" | "ieee";
  target_type?: "report" | "ieee";
  tags?: string[];
  createdAt: string;
  created_at?: string;
  lastActive: string;
  status?: string;
  artifactCount: number;
  artifact_count?: number;
  documentCount: number;
  document_count?: number;
  literatureCount?: number;
  literature_count?: number;
  artifacts?: Artifact[];
  messages?: ChatMessage[];
  documents?: GeneratedDocument[];
  literature?: LiteratureReference[];
}


export interface Artifact {
  id: string;
  projectId: string;
  project_id?: string;
  fileName: string;
  file_name?: string;
  fileType: "pdf" | "docx" | "image" | "note" | "code" | "other";
  file_type?: string;
  filePath: string;
  file_path?: string;
  fileSize: string;
  file_size?: string;
  uploadedAt: string;
  uploaded_at?: string;
  previewText?: string; // excerpt for document preview
  status?: "indexing" | "parsing" | "analyzing" | "ready" | "failed" | string;
  summary?: string;
  content?: string;
}

export interface ChatMessage {
  id: string;
  projectId: string;
  project_id?: string;
  role: "user" | "assistant";
  content: string;
  attachedFiles?: string[];
  attached_files?: string[];
  timestamp: string;
}

export interface GeneratedDocument {
  id: string;
  projectId: string;
  project_id?: string;
  title: string;
  docType: "report" | "ieee";
  doc_type?: "report" | "ieee";
  format: "pdf" | "docx";
  pageCount: number;
  page_count?: number;
  status?: "generating" | "compiling" | "ready" | "failed" | string;
  currentSection?: string;
  current_section?: string;
  progressPercent?: number;
  progress_percent?: number;
  createdAt: string;
  created_at?: string;
  downloadUrl: string;
  download_url?: string;
  filePath?: string;
  file_path?: string;
  previewContent?: string; // Markdown excerpt for "View Draft" modal
}

export interface LiteratureReference {
  id: string;
  projectId: string;
  project_id?: string;
  citationKey?: string | null;
  citation_key?: string | null;
  title: string;
  authors: string[];
  year?: number | null;
  published_year?: number | null;
  venue?: string | null;
  abstract?: string | null;
  url?: string | null;
  doi?: string | null;
  bibtex?: string | null;
  relevanceScore?: number | null;
  relevance_score?: number | null;
  category?: "baseline" | "methodology" | "tangential" | string | null;
  source: string;
  createdAt?: string;
  created_at?: string;
}

// ─── UI State ──────────────────────────────────────────────────────────────────


export type AppView = "home" | "workspace";

export type DownloadState = "idle" | "loading" | "done";

export type GenerationStage =
  | "idle"
  | "aggregating"
  | "structuring"
  | "compiling"
  | "done";

// ─── Form / Modal State ─────────────────────────────────────────────────────────

export interface CreateProjectForm {
  title: string;
  targetType: "report" | "ieee";
  description: string;
  tags?: string[];
}

export interface GenerateDocForm {
  docType: "report" | "ieee";
  format: "pdf" | "docx";
  targetPages: number;
}

// ─── Knowledge Graph Types ─────────────────────────────────────────────────────

export type EntityCategory =
  | "ProjectIdea"
  | "ResearchPaper"
  | "Technology"
  | "Conversation"
  | "Decision"
  | "Requirement";

export interface GraphNodeData {
  label: string;
  category: EntityCategory;
  detail?: string;
  status: "confirmed" | "candidate";
  sources?: Array<{ source: string; page?: number | null }>;
}

export interface GraphNode {
  id: string;
  type?: string;
  position: { x: number; y: number };
  data: GraphNodeData;
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  label: string;
  data?: { source?: string; page?: number | null };
}

export interface KnowledgeGraphData {
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export interface ConfirmNodePayload {
  approved: boolean;
  updated_label?: string;
}

