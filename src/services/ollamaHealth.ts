/**
 * Ollama Health & Backend Mode Service
 * Inspects Ollama daemon reachability, model availability, and controls cloud/local provider mode.
 */

export interface OllamaHealthStatus {
  isReachable: boolean;
  hasTextModel: boolean;
  hasVisionModel: boolean;
  version?: string;
  models: string[];
  error?: string;
}

export interface BackendStatus {
  backend: "cloud" | "local";
  ollama_base_url: string;
  local_text_model: string;
  local_vision_model: string;
  num_ctx: number;
  num_thread: number;
}

const BACKEND_BASE_URL = "http://127.0.0.1:8000";
const OLLAMA_DEFAULT_URL = "http://localhost:11434";

/**
 * Pings Ollama directly on localhost:11434 or via backend proxy
 */
export async function checkOllamaHealth(
  expectedTextModel = "qwen2.5:3b",
  expectedVisionModel = "moondream"
): Promise<OllamaHealthStatus> {
  // Strategy 1: Attempt direct browser fetch to Ollama
  try {
    const versionRes = await fetch(`${OLLAMA_DEFAULT_URL}/api/version`, {
      method: "GET",
      signal: AbortSignal.timeout(2000),
    });

    if (versionRes.ok) {
      const verData = await versionRes.json();
      let models: string[] = [];

      try {
        const tagsRes = await fetch(`${OLLAMA_DEFAULT_URL}/api/tags`, {
          method: "GET",
          signal: AbortSignal.timeout(2000),
        });
        if (tagsRes.ok) {
          const tagsData = await tagsRes.json();
          models = (tagsData.models || []).map(
            (m: { name?: string; model?: string }) => m.name || m.model || ""
          );
        }
      } catch {
        // Tag listing non-fatal
      }

      const hasTextModel = models.some((m) =>
        m.toLowerCase().includes(expectedTextModel.toLowerCase())
      );
      const hasVisionModel = models.some((m) =>
        m.toLowerCase().includes(expectedVisionModel.toLowerCase())
      );

      return {
        isReachable: true,
        version: verData.version || "unknown",
        models,
        hasTextModel,
        hasVisionModel,
      };
    }
  } catch {
    // Direct fetch failed, fallback to backend proxy check
  }

  // Strategy 2: Call FastAPI /api/system/ollama-status
  try {
    const res = await fetch(`${BACKEND_BASE_URL}/api/system/ollama-status`, {
      method: "GET",
      signal: AbortSignal.timeout(3000),
    });

    if (res.ok) {
      const data = await res.json();
      return {
        isReachable: Boolean(data.running),
        version: data.version,
        models: data.models || [],
        hasTextModel: Boolean(data.has_text_model),
        hasVisionModel: Boolean(data.has_vision_model),
        error: data.error,
      };
    }
  } catch (backendErr) {
    return {
      isReachable: false,
      hasTextModel: false,
      hasVisionModel: false,
      models: [],
      error: `Could not reach Ollama: ${backendErr instanceof Error ? backendErr.message : "Service offline"}`,
    };
  }

  return {
    isReachable: false,
    hasTextModel: false,
    hasVisionModel: false,
    models: [],
    error: "Ollama is not running on http://localhost:11434",
  };
}

/**
 * Retrieves active backend mode ('cloud' or 'local')
 */
export async function getBackendStatus(): Promise<BackendStatus | null> {
  try {
    const res = await fetch(`${BACKEND_BASE_URL}/api/system/backend-status`, {
      method: "GET",
      signal: AbortSignal.timeout(3000),
    });
    if (res.ok) {
      return (await res.json()) as BackendStatus;
    }
  } catch {
    // Offline or starting up
  }
  return null;
}

/**
 * Switches backend mode dynamically ('cloud' | 'local')
 */
export async function switchBackendMode(
  mode: "cloud" | "local"
): Promise<{ success: boolean; message: string }> {
  try {
    const res = await fetch(`${BACKEND_BASE_URL}/api/system/backend-mode`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode }),
      signal: AbortSignal.timeout(3000),
    });
    if (res.ok) {
      const data = await res.json();
      return { success: true, message: data.message || "Mode updated" };
    }
    const err = await res.json();
    return { success: false, message: err.detail || "Failed to switch mode" };
  } catch (exc) {
    return {
      success: false,
      message: exc instanceof Error ? exc.message : "Network error",
    };
  }
}

