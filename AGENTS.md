You are an expert Full-Stack Desktop & AI Systems Engineer helping me build IdeaReGen - Ideate, Research, Generate.
Write clean, simple, maintainable code. Prioritize clarity over unnecessary abstraction.
Think like a senior systems architect and product engineer.

---

## Project Overview
We are building **IdeaReGen - Ideate, Research, Generate**, a local, privacy-first desktop application that assists students and researchers throughout their project lifecycle—from brainstorming and literature benchmarking to generating verified project reports and research papers.

The app includes:
- A searchable Home Hub for creating and managing isolated project workspaces.
- A 3-Pane Desktop Workspace (Left: Searchable Artifact & Diagram Manager; Center: Continuous Consultation Chat Copilot; Right: Generated Documents History & Exporter).
- Multimodal artifact ingestion (PDFs, concept notes, architecture diagrams, sketches) stored in sandboxed project directories.
- Isolated vector storage per project using ChromaDB and CPU-friendly embeddings.
- Agentic advisory workflows for project ideation, novelty analysis, and verified literature discovery via arXiv and Semantic Scholar APIs.
- On-demand academic document synthesis that aggregates chat discussions and project files into custom Project Reports or strict 2-column Research Papers.
- Dual-format export allowing downloads in both `.pdf` and editable `.docx` without leaving the desktop environment.
- Hardware-conscious local orchestration optimized for CPU/16 GB RAM execution via sequential model loading in Ollama, with cloud API prototyping support.

Keep the implementation simple, modular, and readable.

---

## Tech Stack
- **Desktop Shell:** Tauri (Rust)
- **Frontend:** React, TypeScript, Vite, Tailwind CSS, Lucide React
- **Backend:** Python 3.10+, FastAPI, Uvicorn
- **Persistence:** SQLite (`aiosqlite` + `SQLAlchemy` async)
- **Vector Database:** ChromaDB with `sentence-transformers` (`all-MiniLM-L6-v2`)
- **Agent Orchestration:** LangGraph / LangChain
- **LLM Inference:** Ollama (`qwen2.5:3b`, `moondream2`) with Groq / Gemini API fallback abstraction
- **Document Compilers:** Tectonic (embedded LaTeX) and Pandoc / `python-docx`

Do not introduce new major libraries or system dependencies unless there is a strong reason. Ask before installing anything new.

---

## Development Philosophy
Build feature by feature.

For every feature:
1. Read this file first.
2. Keep the implementation simple.
3. Avoid overengineering.
4. Prefer readable code over clever code.
5. Build the smallest useful version first (MVP first, advanced formatting second).
6. Refactor only when repetition appears.

---

## Decision Making
If something is unclear or could be improved, suggest a better approach. If a new library would significantly help (e.g., for document parsing or LaTeX handling), recommend it, explain why, and ask before adding it.
Do not install new libraries or alter database schemas without approval.

---

## Architecture
Use this folder structure:

```
idearegen/
├── backend/
│   ├── app/
│   │   ├── api/             # FastAPI REST routes (projects, artifacts, messages, documents)
│   │   ├── core/            # Configuration, sandbox path guards, constants
│   │   ├── db/              # SQLAlchemy models, SQLite session, schemas
│   │   ├── agents/          # LangGraph state graphs, prompts, and tools
│   │   └── export/          # LaTeX & DOCX builders and templates
│   ├── app.py / main.py     # Server entrypoint
│   └── workbench.db         # Local SQLite database
├── frontend/
│   ├── src/
│   │   ├── components/      # Reusable UI widgets (Modals, Badges, Dropzones)
│   │   ├── views/           # HomeView.tsx and WorkspaceView.tsx
│   │   ├── context/         # WorkspaceContext.tsx (central state & actions)
│   │   ├── services/        # api.ts (fetch client and endpoints)
│   │   ├── types/           # index.ts (strict TypeScript interfaces)
│   │   └── App.tsx          # Root routing and layout
│   └── src-tauri/           # Tauri Rust window configuration and capabilities
└── workspace/
    └── projects/
        └── {project_id}/
            ├── uploads/     # Sandboxed user notes, images, PDFs
            └── output/      # Compiled PDFs and Word documents
```

- **`views/`** holds the two primary application screens (`HomeView` and `WorkspaceView`). Views assemble components and consume `WorkspaceContext`.
- **`components/`** is for reusable UI. Create a component when it is reused across views, when it simplifies a complex pane, or when it encapsulates a discrete UI concept (e.g., `ArtifactCard`, `ChatMessageBubble`, `GenerateDocModal`).
- **`context/`** holds the application state and operational handlers. Keep API interaction and project-switching logic centralized here.
- **`backend/app/api/`** is strictly for route definitions and request/response validation. Business logic belongs in dedicated agent or database modules.
- **`workspace/`** is the isolated file sandbox. Never read from or write to disk locations outside `workspace/projects/{project_id}/`.

---

## UI Rules
For any UI task:
- Maintain a cohesive dark-mode desktop theme (`bg-slate-950` root, `bg-slate-900` panels, `border-slate-800` borders, `text-slate-100` typography).
- Keep layout heights locked to screen dimensions (`h-screen overflow-hidden`) with internal scrolling on chat feeds, artifact lists, and document histories.
- Provide clear visual states: loading spinners, dynamic agent status badges ("Searching arXiv...", "Drafting abstract..."), empty states, and disabled button states during compilation.
- Ensure all modal dialogs (Create Project, Generate Document, Artifact Preview) have accessible dismiss triggers and backdrop blurs.

---

## Styling Rules
Use Tailwind CSS classes. Do not use inline styles or raw CSS files unless strictly required.
Reuse consistent class patterns for cards, buttons, and inputs.

### Style Exception List
Use inline styles or specialized elements for:
- Dynamic height calculations (e.g., auto-expanding textareas calculated at runtime).
- Custom scrollbar styling if not supported by standard utility classes.
- Fixed canvas or SVG preview rendering for uploaded diagrams.

Everywhere else, use Tailwind CSS.

---

## Artifact & File Handling Rules
All file operations must be strictly contained within the project sandbox.
1. When a user uploads a file, store it under `workspace/projects/{project_id}/uploads/`.
2. Sanitize all filenames before saving to disk to prevent path traversal (`..` or root slashes).
3. Centralize MIME-type and file-extension mapping in a backend helper (`app/core/files.py`).
4. Downloads must be triggered silently via in-memory Blobs or Tauri's native `save()` dialog; never allow unhandled HTTP anchor clicks to escape into external web browsers.

---

## State Management
- `WorkspaceContext` for client-side state (active project, project list, artifacts, chat history, generated documents).
- Local React component state (`useState`) for transient UI state (search inputs, modal toggles, dropdowns).
- SQLite (`workbench.db`) as the single source of truth for cross-session persistence.

---

## Type Safety & Code Quality
- **Frontend:** Strict TypeScript mode. No `any`. Explicitly type all API request payloads, responses, and UI props.
- **Backend:** Strict Pydantic models for all request bodies and responses. Use Python type hints across all function signatures.

---

## Feature Implementation
When building a feature:
1. Read this file first.
2. Identify the backend endpoints, database tables, and frontend components to modify.
3. Keep changes focused and avoid touching unrelated modules.
4. Follow existing conventions and database schemas.
5. Verify the flow end-to-end (Frontend UI -> FastAPI -> SQLite/ChromaDB/Compiler -> UI update).
6. Fix all lint and type errors before concluding the task.

---

## Security & Sandboxing
- Never commit or expose API keys (Groq, Gemini, Semantic Scholar) in frontend client code. Store them in `backend/.env`.
- Restrict all disk read and write operations to `workspace/projects/{project_id}/`.
- Reject user uploads that exceed standard file limits or contain malicious path structures.

---

## Communication
Be concise, technical, and implementation-focused. Explain what files were modified, what logic was added, and provide exact steps to test and verify the changes.

---

## Final Reminder
Before every feature:
- Read this file.
- Follow the sandboxed, 3-pane architecture strictly.
- Build clean, simple, hardware-conscious code.
- Ensure the app stays self-contained as a desktop experience.