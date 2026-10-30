/**
 * Browser URL opener helper with HTTPS upgrade and Tauri plugin-opener support.
 * Ensures all external web links (e.g., arXiv, Semantic Scholar, DOIs)
 * open in the user's default system browser rather than navigating inside the desktop app.
 */
import { openUrl } from "@tauri-apps/plugin-opener";

/**
 * Normalizes academic and web URLs:
 * - Upgrades insecure http:// to https://
 * - Converts http://arxiv.org and http://export.arxiv.org to https://arxiv.org
 */
export function cleanExternalUrl(rawUrl: string): string {
  if (!rawUrl) return "";
  let clean = rawUrl.trim();

  if (clean.startsWith("http://arxiv.org")) {
    clean = clean.replace("http://arxiv.org", "https://arxiv.org");
  } else if (clean.startsWith("http://export.arxiv.org")) {
    clean = clean.replace("http://export.arxiv.org", "https://arxiv.org");
  } else if (clean.startsWith("http://")) {
    clean = clean.replace("http://", "https://");
  }

  return clean;
}

/**
 * Opens an external URL in the operating system's default web browser.
 * Uses @tauri-apps/plugin-opener when running in the Tauri desktop environment,
 * with a seamless fallback to window.open for browser-based preview.
 */
export async function openInDefaultBrowser(rawUrl: string): Promise<void> {
  const url = cleanExternalUrl(rawUrl);
  if (!url) return;

  try {
    // Attempt Tauri plugin-opener first
    await openUrl(url);
  } catch {
    // Fallback for standard browser environment
    window.open(url, "_blank", "noopener,noreferrer");
  }
}

