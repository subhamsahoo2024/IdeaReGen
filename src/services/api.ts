/**
 * API client for interacting with the FastAPI backend.
 * Default URL: http://localhost:8000
 */

import type { LiteratureReference, KnowledgeGraphData, ConfirmNodePayload } from "../types";

export const API_BASE_URL =
  (import.meta as any).env?.VITE_API_BASE_URL || "http://localhost:8000";

// ─── Generic Fetch Helper ──────────────────────────────────────────────────────

async function request<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
  const url = `${API_BASE_URL}${endpoint}`;
  const headers = new Headers(options.headers || {});

  // Set Content-Type to JSON if sending a JSON body and not FormData
  if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(url, {
    ...options,
    headers,
  });

  if (!response.ok) {
    let errorDetail = `HTTP ${response.status} ${response.statusText}`;
    try {
      const errorJson = await response.json();
      if (errorJson.detail) {
        errorDetail = typeof errorJson.detail === "string"
          ? errorJson.detail
          : JSON.stringify(errorJson.detail);
      }
    } catch {
      // ignore json parse error
    }
    throw new Error(errorDetail);
  }

  // Handle 204 No Content or empty bodies
  if (response.status === 204) {
    return {} as T;
  }

  return response.json() as Promise<T>;
}

// ─── API Client Methods ───────────────────────────────────────────────────────

/**
 * Checks backend health status at GET /health.
 */
export async function checkHealth(): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE_URL}/health`, {
      method: "GET",
      headers: { Accept: "application/json" },
    });
    if (!res.ok) return false;
    const data = await res.json();
    return data?.status === "ok";
  } catch {
    return false;
  }
}

/**
 * Retrieves the list of all projects with artifact and document counts.
 * Optional query parameter `search` filters by title or description.
 */
export async function getProjects(search?: string): Promise<any[]> {
  const params = search && search.trim() ? `?search=${encodeURIComponent(search.trim())}` : "";
  return request<any[]>(`/api/projects${params}`, {
    method: "GET",
  });
}

/**
 * Creates a new research project on the backend and disk storage.
 */
export async function createProject(data: {
  title: string;
  target_type: "report" | "ieee";
  description?: string;
}): Promise<any> {
  return request<any>("/api/projects", {
    method: "POST",
    body: JSON.stringify({
      title: data.title,
      target_type: data.target_type,
      description: data.description || null,
    }),
  });
}

/**
 * Fetches complete project details including all artifacts, chat messages, and documents.
 */
export async function getProjectDetails(projectId: string): Promise<any> {
  return request<any>(`/api/projects/${encodeURIComponent(projectId)}`, {
    method: "GET",
  });
}

/**
 * Renames or updates project metadata.
 */
export async function updateProject(
  projectId: string,
  data: { title?: string; description?: string; target_type?: "report" | "ieee" }
): Promise<any> {
  return request<any>(`/api/projects/${encodeURIComponent(projectId)}`, {
    method: "PATCH",
    body: JSON.stringify(data),
  });
}

/**
 * Deletes a project from the DB and wipes its disk directory.
 */
export async function deleteProject(projectId: string): Promise<{ status: string; id: string }> {
  return request<{ status: string; id: string }>(
    `/api/projects/${encodeURIComponent(projectId)}`,
    {
      method: "DELETE",
    }
  );
}

/**
 * Uploads an artifact file (PDF, DOCX, image, code, notes) via multipart FormData.
 */
export async function uploadArtifact(projectId: string, file: File): Promise<any> {
  const formData = new FormData();
  formData.append("file", file, file.name);

  return request<any>(`/api/projects/${encodeURIComponent(projectId)}/artifacts`, {
    method: "POST",
    body: formData,
  });
}

/**
 * Fetches all artifacts for a project.
 */
export async function getArtifacts(projectId: string): Promise<any[]> {
  return request<any[]>(`/api/projects/${encodeURIComponent(projectId)}/artifacts`, {
    method: "GET",
  });
}

/**
 * Retrieves artifact preview details including AI summary and file URL.
 */
export async function getArtifactPreview(
  projectId: string,
  artifactId: string
): Promise<any> {
  return request<any>(
    `/api/projects/${encodeURIComponent(projectId)}/artifacts/${encodeURIComponent(artifactId)}/preview`,
    {
      method: "GET",
    }
  );
}

/**
 * Retrieves real-time artifact processing status and chunk metrics.
 */
export async function getArtifactStatus(
  projectId: string,
  artifactId: string
): Promise<{ id: string; project_id: string; file_name: string; status: string; summary?: string }> {
  return request<any>(
    `/api/projects/${encodeURIComponent(projectId)}/artifacts/${encodeURIComponent(artifactId)}/status`,
    {
      method: "GET",
    }
  );
}


/**
 * Returns direct URL for downloading or rendering the raw artifact file.
 */
export function getArtifactFileUrl(projectId: string, artifactId: string): string {
  return `${API_BASE_URL}/api/projects/${encodeURIComponent(projectId)}/artifacts/${encodeURIComponent(artifactId)}/file`;
}

/**
 * Deletes an artifact by ID from both disk and the database.
 */
export async function deleteArtifact(
  projectId: string,
  artifactId: string
): Promise<{ status: string; id: string }> {
  return request<{ status: string; id: string }>(
    `/api/projects/${encodeURIComponent(projectId)}/artifacts/${encodeURIComponent(artifactId)}`,
    {
      method: "DELETE",
    }
  );
}

export { streamChatMessage, type StreamChatParams } from "./chatStream";

/**
 * Posts a chat message to the copilot consultation session (legacy non-streaming).
 */
export async function sendMessage(
  projectId: string,
  content: string,
  role: "user" | "assistant" = "user",
  attachedFiles: string[] = []
): Promise<any> {
  return request<any>(`/api/projects/${encodeURIComponent(projectId)}/messages`, {
    method: "POST",
    body: JSON.stringify({
      role,
      content,
      attached_files: attachedFiles,
    }),
  });
}

/**
 * Generates a compiled document deliverable (PDF or DOCX).
 */
export async function generateDocument(
  projectId: string,
  payload: {
    doc_type: "report" | "ieee";
    format: "pdf" | "docx";
    page_count: number;
    title?: string;
  }
): Promise<any> {
  return request<any>(`/api/projects/${encodeURIComponent(projectId)}/documents/generate`, {
    method: "POST",
    body: JSON.stringify({
      doc_type: payload.doc_type,
      format: payload.format,
      page_count: payload.page_count,
      title: payload.title || undefined,
    }),
  });
}

/**
 * Fetches real-time generation progress status for an active document.
 */
export async function getDocumentStatus(
  projectId: string,
  docId: string
): Promise<{
  document_id: string;
  status: "generating" | "compiling" | "ready" | "failed" | string;
  current_section?: string;
  progress_percent?: number;
  error?: string | null;
}> {
  return request<any>(
    `/api/projects/${encodeURIComponent(projectId)}/documents/${encodeURIComponent(docId)}/status`
  );
}

/**
 * Fetches all generated documents for a project.
 */
export async function getDocuments(projectId: string): Promise<any[]> {
  return request<any[]>(`/api/projects/${encodeURIComponent(projectId)}/documents`);
}

/**
 * Retrieves preview details including inline viewer file URL and actual markdown content for a generated document.
 */
export async function getDocumentPreview(
  projectId: string,
  docId: string
): Promise<{
  id: string;
  project_id: string;
  title: string;
  doc_type: string;
  format: string;
  page_count: number;
  status: string;
  file_url: string;
  pdf_url?: string;
  content: string;
  has_pdf: boolean;
  created_at?: string;
}> {
  return request<any>(
    `/api/projects/${encodeURIComponent(projectId)}/documents/${encodeURIComponent(docId)}/preview`
  );
}

/**
 * Returns the direct URL for downloading a generated document with optional format override.
 */
export function getDownloadUrl(projectId: string, docId: string, format?: "pdf" | "docx" | "tex" | "md"): string {
  const query = format ? `?format=${encodeURIComponent(format)}` : "";
  return `${API_BASE_URL}/api/projects/${encodeURIComponent(projectId)}/documents/${encodeURIComponent(docId)}/download${query}`;
}

/**
 * Deletes a generated document by ID from disk and database.
 */
export async function deleteDocument(
  projectId: string,
  docId: string
): Promise<{ status: string; id: string }> {
  return request<{ status: string; id: string }>(
    `/api/projects/${encodeURIComponent(projectId)}/documents/${encodeURIComponent(docId)}`,
    {
      method: "DELETE",
    }
  );
}

/**
 * Stops an in-progress document generation and purges all partial files and database records.
 */
export async function stopDocument(
  projectId: string,
  docId: string
): Promise<{ status: string; id: string; title?: string; message: string }> {
  return request<{ status: string; id: string; title?: string; message: string }>(
    `/api/projects/${encodeURIComponent(projectId)}/documents/${encodeURIComponent(docId)}/stop`,
    {
      method: "POST",
    }
  );
}

/**
 * Fetches validated academic literature and references cached for a project.
 */
export async function getProjectLiterature(
  projectId: string,
  limit: number = 100
): Promise<LiteratureReference[]> {
  return request<LiteratureReference[]>(
    `/api/projects/${encodeURIComponent(projectId)}/literature?limit=${limit}`,
    {
      method: "GET",
    }
  );
}

/**
 * Searches academic databases (arXiv, Semantic Scholar) and caches literature on-demand.
 */
export async function searchProjectLiterature(
  projectId: string,
  query: string,
  maxResults: number = 5,
  sources: ("arxiv" | "semantic_scholar")[] = ["arxiv", "semantic_scholar"]
): Promise<LiteratureReference[]> {
  return request<LiteratureReference[]>(
    `/api/projects/${encodeURIComponent(projectId)}/literature/search`,
    {
      method: "POST",
      body: JSON.stringify({
        query,
        max_results: maxResults,
        sources,
      }),
    }
  );
}

/**
 * Exports consolidated .bib file for project references.
 */
export async function exportProjectBibtex(projectId: string): Promise<string> {
  const url = `${API_BASE_URL}/api/projects/${encodeURIComponent(projectId)}/literature/export-bib`;
  const resp = await fetch(url);
  if (!resp.ok) {
    throw new Error(`Failed to export bibtex (${resp.status})`);
  }
  return await resp.text();
}

/**
 * Removes an academic paper from the project literature cache.
 */
export async function deleteProjectLiterature(
  projectId: string,
  paperId: string
): Promise<{ status: string; paper_id: string }> {
  return request<{ status: string; paper_id: string }>(
    `/api/projects/${encodeURIComponent(projectId)}/literature/${encodeURIComponent(paperId)}`,
    {
      method: "DELETE",
    }
  );
}

/**
 * Clears all saved academic literature references for a project completely.
 */
export async function clearProjectLiterature(
  projectId: string
): Promise<{ status: string; deleted_count: number; project_id: string }> {
  return request<{ status: string; deleted_count: number; project_id: string }>(
    `/api/projects/${encodeURIComponent(projectId)}/literature`,
    {
      method: "DELETE",
    }
  );
}

// ─── Knowledge Graph API Client ───────────────────────────────────────────────

/**
 * Retrieves the Knowledge Graph for a project in React Flow format.
 */
export async function getProjectGraph(projectId: string): Promise<KnowledgeGraphData> {
  return request<KnowledgeGraphData>(
    `/api/projects/${encodeURIComponent(projectId)}/graph`,
    {
      method: "GET",
    }
  );
}

/**
 * Extracts entities and relationships into the project's knowledge graph.
 */
export async function extractProjectGraph(
  projectId: string,
  payload: {
    text: string;
    source_type?: string;
    source_name?: string;
    page_number?: number | null;
    speaker_role?: string;
  }
): Promise<{ status: string; added_entities: number; added_relations: number }> {
  return request<{ status: string; added_entities: number; added_relations: number }>(
    `/api/projects/${encodeURIComponent(projectId)}/graph/extract`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    }
  );
}

/**
 * Confirms or rejects a candidate decision/requirement node in the knowledge graph.
 */
export async function confirmOrRejectGraphNode(
  projectId: string,
  nodeId: string,
  payload: ConfirmNodePayload
): Promise<{ status: string; node_id: string; approved: boolean }> {
  return request<{ status: string; node_id: string; approved: boolean }>(
    `/api/projects/${encodeURIComponent(projectId)}/graph/nodes/${encodeURIComponent(nodeId)}`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    }
  );
}

/**
 * Deletes a specific node and its connected edges from the knowledge graph.
 */
export async function deleteGraphNode(
  projectId: string,
  nodeId: string
): Promise<{ status: string; node_id: string }> {
  return request<{ status: string; node_id: string }>(
    `/api/projects/${encodeURIComponent(projectId)}/graph/nodes/${encodeURIComponent(nodeId)}`,
    {
      method: "DELETE",
    }
  );
}

/**
 * Backfills and rebuilds the knowledge graph for a preexisting project
 * from its saved artifacts (PDFs, notes, diagrams) and chat messages.
 */
export async function rebuildProjectGraph(
  projectId: string,
  clearExisting: boolean = false
): Promise<{
  status: string;
  project_id: string;
  artifacts_processed: number;
  messages_processed: number;
  total_nodes: number;
  total_edges: number;
}> {
  return request(
    `/api/projects/${encodeURIComponent(projectId)}/graph/rebuild?clear_existing=${clearExisting}`,
    {
      method: "POST",
    }
  );
}



