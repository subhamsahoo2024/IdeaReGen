/**
 * Server-Sent Events (SSE) Streaming Client Utility for Copilot Chat.
 * Reads token-by-token events from POST /api/projects/:projectId/chat/stream
 * using native fetch and ReadableStream.
 */
import { API_BASE_URL } from "./api";

export interface StreamChatParams {
  projectId: string;
  message: string;
  onToken: (token: string) => void;
  onComplete: () => void;
  onError: (err: Error) => void;
  signal?: AbortSignal;
}

/**
 * Initiates an SSE streaming connection to the agent copilot and processes incoming tokens.
 */
export async function streamChatMessage({
  projectId,
  message,
  onToken,
  onComplete,
  onError,
  signal,
}: StreamChatParams): Promise<void> {
  const url = `${API_BASE_URL}/api/projects/${encodeURIComponent(projectId)}/chat/stream`;

  try {
    const response = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "text/event-stream",
      },
      // Pass both message and content for full cross-compatibility
      body: JSON.stringify({ message, content: message }),
      signal,
    });

    if (!response.ok) {
      let errorDetail = `HTTP ${response.status} ${response.statusText}`;
      try {
        const errorJson = await response.json();
        if (errorJson.detail) {
          errorDetail =
            typeof errorJson.detail === "string"
              ? errorJson.detail
              : JSON.stringify(errorJson.detail);
        }
      } catch {
        // Response was not JSON, retain HTTP status text
      }
      throw new Error(errorDetail);
    }

    if (!response.body) {
      throw new Error("ReadableStream body is not available on response.");
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";
    let isCompleted = false;

    try {
      while (true) {
        const { done, value } = await reader.read();
        if (done) {
          break;
        }

        buffer += decoder.decode(value, { stream: true });

        // SSE events are separated by double newlines (\n\n or \r\n\r\n)
        const parts = buffer.split(/\r?\n\r?\n/);
        buffer = parts.pop() || "";

        for (const part of parts) {
          const trimmed = part.trim();
          if (!trimmed || trimmed.startsWith(":")) {
            // Ping or comment line
            continue;
          }

          const lines = trimmed.split(/\r?\n/);
          let eventType = "message";
          let dataStr = "";

          for (const line of lines) {
            if (line.startsWith("event:")) {
              eventType = line.slice(6).trim();
            } else if (line.startsWith("data:")) {
              dataStr = line.slice(5).trim();
            }
          }

          if (eventType === "token" && dataStr) {
            try {
              const parsed = JSON.parse(dataStr);
              if (parsed.token !== undefined) {
                onToken(parsed.token);
              }
            } catch {
              onToken(dataStr);
            }
          } else if (eventType === "done") {
            isCompleted = true;
            onComplete();
            return;
          } else if (eventType === "error" && dataStr) {
            let errorMsg = "Streaming copilot error";
            try {
              const parsed = JSON.parse(dataStr);
              errorMsg = parsed.error || errorMsg;
            } catch {
              errorMsg = dataStr;
            }
            onError(new Error(errorMsg));
            return;
          }
        }
      }

      // Flush any trailing event in the buffer
      if (buffer.trim()) {
        const lines = buffer.trim().split(/\r?\n/);
        let eventType = "message";
        let dataStr = "";
        for (const line of lines) {
          if (line.startsWith("event:")) {
            eventType = line.slice(6).trim();
          } else if (line.startsWith("data:")) {
            dataStr = line.slice(5).trim();
          }
        }

        if (eventType === "token" && dataStr) {
          try {
            const parsed = JSON.parse(dataStr);
            if (parsed.token !== undefined) onToken(parsed.token);
          } catch {
            onToken(dataStr);
          }
        } else if (eventType === "done") {
          isCompleted = true;
          onComplete();
          return;
        }
      }

      if (!isCompleted) {
        onComplete();
      }
    } finally {
      reader.releaseLock();
    }
  } catch (err: any) {
    if (signal?.aborted || err.name === "AbortError") {
      // User cancelled request or component unmounted
      return;
    }
    onError(err instanceof Error ? err : new Error(String(err)));
  }
}
