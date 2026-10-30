# Security Policy

The IdeaReGen team takes the security and privacy of our users and their intellectual property seriously. As a desktop research workbench designed to process sensitive research notes, manuscripts, and project ideas, IdeaReGen implements strict sandboxing, local-first storage, and API isolation by default.

---

## 🔒 Reporting a Vulnerability

If you discover a security vulnerability, **please do not open a public issue or discuss it in public forums**. Public disclosure exposes active users until a patch is released.

Instead, please report vulnerabilities via one of the following secure channels:

1. **GitHub Security Advisory (Recommended):** Submit a private vulnerability report via [GitHub Security Advisories](https://github.com/subhamsahoo2024/idearegen/security/advisories/new).
2. **Direct Email:** Send an encrypted or direct email to [subhamsahoo12346@outlook.com](mailto:subhamsahoo12346@outlook.com) with the subject `[SECURITY] IdeaReGen Vulnerability Report`.

### What to Include in Your Report
To help us triage and resolve the issue quickly, please provide:
- A clear description of the vulnerability and its potential impact.
- Step-by-step reproduction instructions or a minimal Proof of Concept (PoC).
- The operating system and version of IdeaReGen you were testing.
- Any suggested remediation or patches (if available).

### Response Timeline
- **Initial Acknowledgment:** Within 48 hours of receipt.
- **Triage & Status Update:** Within 5 business days detailing validation results and planned resolution steps.
- **Public Disclosure:** Coordinated after a fix is developed, tested, and released to users.

---

## 🧱 Architectural Security Model

IdeaReGen is designed with security and privacy at its foundation:

1. **Strict Filesystem Sandboxing:**
   - All file uploads, extracted artifacts, and compiled documents are strictly contained within `workspace/projects/{project_id}/`.
   - Backend path guards reject path traversal attempts (`..`, root slashes, or symbolic link escapes).
2. **Zero Client Secret Leakage:**
   - Secret API keys (Gemini, Groq, Semantic Scholar) are stored solely in `backend/.env` on your local machine.
   - Frontend client bundles are strictly decoupled from provider credentials.
3. **Private Offline Inference:**
   - IdeaReGen supports 100% offline inference using local Ollama models (`qwen2.5:3b`, `moondream2`). In local mode, zero prompt tokens or user files are sent over the network.
4. **Sanitized LaTeX & Document Compilation:**
   - Document compilation is executed via embedded Tectonic or local Pandoc pipelines with strict input sanitization.

