<p align="center">
  <img src="public/IdeaReGen_logo.png" alt="IdeaReGen - Ideate, Research, Generate" width="180" style="border-radius: 20px; box-shadow: 0 10px 30px rgba(0,0,0,0.15);" />
</p>

<h1 align="center">IdeaReGen</h1>
<h3 align="center">Ideate • Research • Generate</h3>

<p align="center">
  <strong>A local, privacy-first desktop workbench that empowers students, researchers, and engineers throughout their project lifecycle—from brainstorming and literature benchmarking to synthesizing publication-grade research papers and engineering project reports.</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Desktop-Tauri_v2-24C8D8?style=flat-square&logo=tauri&logoColor=white" alt="Tauri" />
  <img src="https://img.shields.io/badge/Frontend-React_19_|_TypeScript_|_Tailwind-61DAFB?style=flat-square&logo=react&logoColor=black" alt="React" />
  <img src="https://img.shields.io/badge/Backend-FastAPI_|_Python_3.10+-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Agent_Orchestration-LangGraph_|_LangChain-1C3C3C?style=flat-square" alt="LangGraph" />
  <img src="https://img.shields.io/badge/Vector_DB-ChromaDB-FF6600?style=flat-square" alt="ChromaDB" />
  <img src="https://img.shields.io/badge/Storage-SQLite_Async-003B57?style=flat-square&logo=sqlite&logoColor=white" alt="SQLite" />
  <img src="https://img.shields.io/badge/Document_Compilers-Tectonic_LaTeX_|_Pandoc-4A154B?style=flat-square" alt="Compilers" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-yellow.svg?style=flat-square" alt="License: MIT" /></a>
</p>

---

## 📖 Overview

**IdeaReGen** bridges the gap between early-stage academic ideation and verified, publication-ready deliverables. Whether preparing an undergraduate capstone report or drafting a rigorous academic conference research paper, IdeaReGen acts as an on-demand, local research advisor and document synthesizer.

Built on top of a secure desktop shell with sandboxed local workspaces, IdeaReGen gives you full ownership over your intellectual property: all user notes, uploaded diagrams, vector embeddings, and compiled manuscripts remain safely stored on your local disk.

---

## ✨ Key Features

### 🖥️ 3-Pane Desktop Workspace
- **Left Pane — Artifact & Diagram Manager:** Drag-and-drop ingestion for research notes (`.txt`, `.md`), datasets (`.csv`), academic PDFs, source notebooks (`.ipynb`, `.py`), and architecture diagrams (`.png`, `.jpg`). Includes instant text/heading extraction and vision-based diagram inspection.
- **Center Pane — Continuous Consultation Chat Copilot:** A multi-turn AI research advisor powered by LangGraph. Brainstorms novel directions, critiques system workflows, formulates mathematical problem statements, and benchmarks concepts against your uploaded files.
- **Right Pane — Real-Time Document Synthesis & Preview:** Live document configuration with target page budgeting, real-time section-by-section generation tracking, in-app Markdown rendering, and instant export to `.pdf` and editable `.docx`.

### 🧠 Bring Your Own Model: Local & Cloud Flexibility
IdeaReGen is model-agnostic and provides a hardware-conscious abstraction layer supporting both 100% offline private execution and ultra-fast cloud inference. **You can run any model of your choice** simply by configuring its identifier in `backend/.env`:

- **Local Inference (Offline & Private via Ollama):**
  - **Reasoning & Chat Copilot:** Run any reasoning, instruction, or chat model supported by your local Ollama instance.
  - **Diagram & Architecture Vision:** Run any vision model supported by Ollama for extracting nodes, pipelines, and schematics.
  - Optimized for consumer hardware (CPU or 16 GB RAM laptops) with sequential model loading to conserve memory.
  - 100% offline; zero external network calls, keeping sensitive lab research and intellectual property strictly on your machine.
- **Cloud Inference (High-Performance Prototyping):**
  - **Google Gemini API:** Connect to any multimodal Gemini model for visual diagram parsing and rapid streaming consultation.
  - **Groq API Fallback:** Connect to any model hosted on Groq for ultra-low latency, high-throughput generation.
- **Automatic Fallback Architecture:** If cloud APIs hit rate limits or lose connectivity, the agent automatically pivots to your configured local models or resilient scaffolding to guarantee uninterrupted synthesis.

### 📚 Autonomous Literature Discovery & Novelty Benchmarking
- **Integrated Academic Search:** Queries both **arXiv** and **Semantic Scholar** APIs directly from consultation chat without leaving the app.
- **Anti-Hallucination Citations:** Enforces formal `\cite{citation_key}` tokens extracted only from verified published literature cached in your local SQLite store.
- **Structured Novelty Matrix:** Generates comparative Markdown matrices contrasting your proposed methodology against baseline prior art.
- **Consolidated BibTeX Exporter:** Generates a unified `references.bib` file with verified BibTeX entries ready for LaTeX compilation.

### 📝 Academic Document Synthesis & Dual-Format Exporter
- **Sequential Section-by-Section Drafting:** Outlines and budgets section lengths dynamically based on target page count (~500–800 words/page) using LangGraph state machines.
- **Two Deliverable Formats:**
  1. **Strict 2-Column Research Papers:** Publication-ready academic layouts complete with formal LaTeX math formulas, structured abstract/index terms, citation callouts, and two-column formatting.
  2. **Technical Engineering Project Reports:** Structured multi-chapter reports with executive summaries, system architectures, implementation pipelines, and evaluation metrics.
- **Dual-Engine Local Compilation:**
  - **Adobe PDF (`.pdf`):** Compiled locally via embedded **Tectonic** (LaTeX engine) or PyMuPDF vector rendering.
  - **Editable Word (`.docx`):** Rendered using **Pandoc** and `python-docx` with native OMML mathematical formulas, styled comparison tables, and clean headers.

### 🛡️ Sandboxed Workspaces & Data Privacy
- **Per-Project Isolation:** Each project workspace maintains its own isolated directories:
  - `workspace/projects/{project_id}/uploads/`: User-provided files, diagrams, and notes.
  - `workspace/projects/{project_id}/output/`: Generated `.pdf`, `.docx`, `.tex`, and `.bib` deliverables.
- **Isolated Vector Collections:** ChromaDB partitions vector embeddings per project with strict UUID isolation.
- **Zero Directory Traversal:** Strict backend path guards prevent access outside the sandboxed project directory.

---

## 🏗️ Architecture

```
IdeaReGen/
├── backend/
│   ├── app/
│   │   ├── api/             # FastAPI REST endpoints (projects, artifacts, chat, documents)
│   │   ├── core/            # Config, directory path guards, hardware settings
│   │   ├── db/              # SQLite database session, SQLAlchemy models, Pydantic schemas
│   │   ├── agents/          # LangGraph state machines, system prompts, routing nodes
│   │   ├── services/        # Parsers (PyMuPDF, Gemini Vision), literature search, planners
│   │   └── export/          # LaTeX templates, Tectonic compiler, Pandoc docx builder
│   ├── run.py               # Development server entrypoint (port 8000)
│   ├── server_entry.py      # Frozen standalone server entrypoint (with freeze_support)
│   ├── build_backend.py     # PyInstaller script bundling backend into Tauri sidecar
│   └── data/workbench.db    # Persistent SQLite database
├── frontend/
│   ├── src/
│   │   ├── components/      # Reusable UI widgets (LeftPanel, CenterPanel, RightPanel, modals)
│   │   ├── views/           # HomeView (Project Hub) & WorkspaceView (3-Pane Studio)
│   │   ├── context/         # WorkspaceContext (Central application state & API hooks)
│   │   ├── services/        # API client and Server-Sent Events (SSE) streaming handler
│   │   └── App.tsx          # Root routing and theme container
│   ├── src-tauri/           # Tauri v2 desktop shell (Rust window & security configs)
│   │   ├── src/lib.rs       # Sidecar child process spawn & exit-time termination
│   │   ├── tauri.conf.json  # Window config & externalBin sidecar bundle declaration
│   │   └── binaries/        # Bundled backend-sidecar executable per target triple
│   └── public/              # App branding (Idearegen_icon.png, IdeaReGen_logo.png)
└── workspace/
    └── projects/
        └── {project_id}/    # Sandboxed user files (uploads/ and output/)
```

---

## 🚀 Getting Started

### Prerequisites

Ensure you have the following installed on your machine:
- **Node.js** (v18.0.0 or higher) and `npm`
- **Python** (v3.10 or higher)
- **Rust & Cargo** (required for Tauri desktop shell: [Install Rust](https://www.rust-lang.org/tools/install))
- *(Optional for Local Offline LLM)* **[Ollama](https://ollama.com/)**
- *(Optional for Word `.docx` Export)* **[Pandoc](https://pandoc.org/installing.html)**

---

### ⚡ One-Step Automated Installation (Recommended)

IdeaReGen provides interactive installers that verify prerequisites, prompt securely for your `.env` API keys/models, compile the Python backend sidecar + Tauri v2 desktop bundle, install the native app, and register OS shortcuts:

- **macOS & Linux (`install.sh`):**
  ```bash
  chmod +x install.sh
  ./install.sh
  ```
  - **macOS:** Installs the native `IdeaReGen.app` bundle to `~/Applications/IdeaReGen.app`.
  - **Linux:** Installs the `.deb` or `.AppImage` bundle and registers a `.desktop` launcher (`~/.local/share/applications/idearegen.desktop`).

- **Windows (`install.ps1`):**
  ```powershell
  powershell -ExecutionPolicy Bypass -File .\install.ps1
  ```
  - Runs the native Windows installer and registers **Desktop** and **Start Menu** shortcuts (`IdeaReGen.lnk`).

> **Where `.env` and persistent project data are stored:**
> During installation, `.env` is written safely (restricted file permissions, never baked into the compiled binary) to both `backend/.env` and the standalone app's persistent user directory:
> - **Windows:** `%LOCALAPPDATA%\IdeaReGen\.env`
> - **macOS:** `~/Library/Application Support/IdeaReGen/.env`
> - **Linux:** `~/.local/share/idearegen/.env` (or `$XDG_DATA_HOME/idearegen/.env`)

---

### Manual Setup (From Source)

#### Step 1: Clone the Repository

```bash
git clone https://github.com/your-username/idearegen.git
cd idearegen
```

---

### Step 2: Backend Setup

1. **Create and activate a Python virtual environment:**
   ```bash
   # Windows (PowerShell)
   python -m venv backend/venv
   .\backend\venv\Scripts\Activate.ps1

   # Linux / macOS
   python3 -m venv backend/venv
   source backend/venv/bin/activate
   ```

2. **Install backend dependencies:**
   ```bash
   pip install -r backend/requirements.txt
   ```

3. **Configure environment variables:**
   Copy the example environment configuration:
   ```bash
   # Windows (PowerShell)
   Copy-Item backend\.env.example backend\.env

   # Linux / macOS
   cp backend/.env.example backend/.env
   ```

4. **Configure your chosen models in `backend/.env`:**
   IdeaReGen is designed to work with **any model of your choice**. You can configure your preferred chat and vision models in `backend/.env`:

   - **For Cloud Inference:**
     ```env
     # Enable cloud provider mode
     LLM_BACKEND=cloud

     # Google Gemini API
     GEMINI_API_KEY=your_gemini_api_key_here
     GEMINI_CHAT_MODEL=your_preferred_gemini_chat_model
     GEMINI_VISION_MODEL=your_preferred_gemini_vision_model

     # Groq API (Optional fallback)
     GROQ_API_KEY=your_groq_api_key_here
     GROQ_MODEL=your_preferred_groq_model
     ```

   - **For Local Offline Inference (Ollama):**
     Ensure Ollama is running locally, then pull any text reasoning model and vision model you prefer:
     ```bash
     ollama pull <your_chosen_chat_model>
     ollama pull <your_chosen_vision_model>
     ```
     Set your model identifiers in `backend/.env`:
     ```env
     # Enable local offline mode
     LLM_BACKEND=local

     # Local Ollama Endpoint & Model Identifiers
     OLLAMA_BASE_URL=http://localhost:11434
     OLLAMA_CHAT_MODEL=your_chosen_chat_model
     OLLAMA_VISION_MODEL=your_chosen_vision_model
     LOCAL_TEXT_MODEL=your_chosen_chat_model
     LOCAL_VISION_MODEL=your_chosen_vision_model
     ```

5. **Start the backend server:**
   ```bash
   python backend/run.py
   ```
   *The FastAPI server will launch on `http://127.0.0.1:8000` (interactive API docs available at `http://127.0.0.1:8000/docs`).*

---

### Step 3: Frontend & Desktop App Setup

In a new terminal window in the project root:

1. **Install JavaScript dependencies:**
   ```bash
   npm install
   ```

2. **Run in Desktop Mode (Tauri + Vite):**
   ```bash
   npm run tauri dev
   ```
   *This compiles the Tauri Rust wrapper and opens the native IdeaReGen desktop window with hot module reloading.*

3. **Or Run in Browser Development Mode:**
   ```bash
   npm run dev
   ```
   *Access the web UI at `http://localhost:1420`.*

---

## 📦 Production Packaging & Tauri Sidecar Architecture

IdeaReGen is engineered as a zero-dependency, self-contained desktop experience. Instead of requiring end users to manually install Python, configure virtual environments, or manage terminal windows, IdeaReGen bundles the FastAPI server directly into a native executable distributed as an integrated **Tauri Sidecar**.

```
┌─────────────────────────────────────────────────────────────────┐
│                    Tauri v2 Desktop Shell                       │
│                                                                 │
│  ┌────────────────────────┐         ┌────────────────────────┐  │
│  │  React 19 Frontend UI  │ ◄─HTTP─►│ Python Backend Sidecar │  │
│  │   (Vite / Tailwind)    │   /SSE  │  (FastAPI / PyInstaller)│  │
│  └────────────────────────┘         └───────────┬────────────┘  │
│              ▲                                  │               │
│              │ Rust Process Lifecycle           │ Sandboxed I/O │
│              │ (Spawn on launch / Kill on exit) │               │
│  ┌───────────┴────────────┐                     ▼               │
│  │   src-tauri/src/lib.rs │         ┌────────────────────────┐  │
│  │ (Child Process Manager)│         │ workspace/projects/    │  │
│  └────────────────────────┘         └────────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
```

### Sidecar Components & Architecture

- **Standalone Frozen Entrypoint (`backend/server_entry.py`)**:
  - Implements `multiprocessing.freeze_support()` at the main execution guard—a strict requirement for Windows when compiling with PyInstaller to prevent infinite recursive child process spawning.
  - Programmatically initializes Uvicorn with `reload=False`, binding directly to `127.0.0.1:8000` (or `BACKEND_PORT`) without requiring a shell or Python interpreter.

- **Automated PyInstaller Packager (`backend/build_backend.py`)**:
  - Dynamically detects the host machine's Rust target triple (e.g., `x86_64-pc-windows-msvc`, `aarch64-apple-darwin`, or `x86_64-unknown-linux-gnu`) by querying `rustc -vV`.
  - Bundles FastAPI, Uvicorn, SQLAlchemy, `aiosqlite`, ChromaDB, Sentence-Transformers, LangGraph, Tiktoken, and document export templates into a single frozen executable.
  - Places the compiled binary into `src-tauri/binaries/backend-sidecar-<triple>.exe`, adhering to Tauri v2's strict external binary naming convention.

- **Sidecar Lifecycle & Process Management (`src-tauri/tauri.conf.json` & `src-tauri/src/lib.rs`)**:
  - **Tauri Bundle Declaration (`tauri.conf.json`)**: Configures `"bundle": { "externalBin": ["binaries/backend-sidecar"] }`, ensuring the compiled backend sidecar is packaged alongside the frontend desktop application.
  - **Automatic Spawning (`lib.rs`)**: During application bootstrap (`app.setup`), Tauri locates the sidecar executable in the native resource directory and asynchronously spawns the child process in the background.
  - **Managed State (`BackendState`)**: Maintains the running child process handle in managed Rust application state (`Arc<Mutex<Option<Child>>>`).
  - **Clean Exit-Time Termination (`lib.rs`)**: Hooks directly into the `tauri::RunEvent::Exit` lifecycle event. When the user exits or closes the desktop window, Rust immediately issues `child.kill()`, guaranteeing that no orphaned Python processes or lingering server ports remain behind.

---

### 🔨 Building the Standalone Desktop Installer

To package IdeaReGen into a standalone desktop application (`.msi` / `.exe` installer on Windows, `.dmg` / `.app` on macOS, or `.deb` / `.AppImage` on Linux):

#### 1. Install Packaging Dependencies
Ensure PyInstaller is installed in your Python virtual environment:
```bash
pip install pyinstaller
```

#### 2. Build the Backend Sidecar Binary
Run the automated PyInstaller packaging script:
```bash
python backend/build_backend.py
```
*This compiles the standalone backend server into `src-tauri/binaries/backend-sidecar-x86_64-pc-windows-msvc.exe` (or your platform's target triple).*

#### 3. Compile the Desktop Bundle
Run the Tauri build command from the root directory:
```bash
npm run tauri build
```
*Tauri automatically bundles the React frontend, links the backend sidecar binary, generates application icons, and creates the installer under `src-tauri/target/release/bundle/`.*

#### 4. Run the Standalone App
Distribute and install the generated installer. When launched, the application initializes the frontend window and seamlessly manages the backend sidecar process in the background—no external terminal, Python runtime, or Node.js environment is needed on the user's system!

---

## 🎯 How to Use IdeaReGen

```mermaid
flowchart LR
    A["1. Create Project"] --> B["2. Upload Notes & Diagrams"]
    B --> C["3. Consult Copilot & Search SOTA"]
    C --> D["4. Benchmark Novelty Matrix"]
    D --> E["5. Synthesize Document"]
    E --> F["6. Export PDF & Word (.docx)"]
```

1. **Create an Isolated Project Workspace:**
   - Launch IdeaReGen and click **"+ Create New Project"** from the Project Hub.
   - Enter your study title, domain tags (e.g., *Robotics, Edge AI, IoT*), and select your primary deliverable type (**Research Paper** or **Project Report**).
2. **Ingest Project Knowledge & Architecture Sketches:**
   - In the **Left Pane**, drag and drop your research notes, baseline PDFs, system specifications, and architecture diagrams.
   - Click any uploaded file to preview extracted text chunks or review multimodal vision summaries.
3. **Conduct Consultation & State-of-the-Art Benchmarking:**
   - In the **Center Pane**, ask the IdeaReGen Copilot to evaluate your methodology, propose novel theoretical formulations, or search for related papers:
     > *"Search recent arXiv papers on decentralized drone mesh networks and benchmark my architecture against them."*
   - The copilot autonomously retrieves verified citations, summarizes related work, and adds validated citation tokens to your project's reference catalog.
4. **Synthesize Verified Academic Documents:**
   - In the **Right Pane**, choose your target page count (e.g., 4–6 pages) and deliverable format.
   - Click **"Generate Deliverable"**. Watch the live agent status updates as it plans the section outline, harvests token-budgeted context, and sequentially drafts each section.
5. **Review & Export:**
   - Review your formatted manuscript with KaTeX math and formatted Markdown in the interactive paper canvas.
   - Click **"Export PDF"** to compile a two-column research paper PDF via Tectonic or **"Download .docx"** to open an editable Word document formatted with native equations and styled tables.
   - Export your companion `.bib` file for instant bibliography integration.

---

## ⚙️ Configuration Reference (`backend/.env`)

You can run **any model** by specifying its identifier in your environment configuration:

| Variable | Description | Configuration / Value |
| :--- | :--- | :--- |
| `LLM_BACKEND` | Active provider mode: `'local'` (offline Ollama) or `'cloud'` (APIs) | `local` or `cloud` |
| `OLLAMA_BASE_URL` | Base URL for your local Ollama daemon | `http://localhost:11434` |
| `OLLAMA_CHAT_MODEL` | Local language model identifier for private chat & drafting | Any model pulled in Ollama |
| `OLLAMA_VISION_MODEL` | Local vision model identifier for diagram and architecture inspection | Any vision model in Ollama |
| `GEMINI_API_KEY` | Google AI Studio API key for multimodal vision & cloud chat | Optional (for cloud mode) |
| `GEMINI_CHAT_MODEL` | Cloud chat model identifier | Any compatible Gemini model |
| `GEMINI_VISION_MODEL` | Multimodal model identifier for diagram and architectural image parsing | Any compatible Gemini model |
| `GROQ_API_KEY` | Groq Console API key for ultra-fast generation | Optional (for cloud fallback) |
| `GROQ_MODEL` | Model identifier hosted on Groq Cloud | Any model supported on Groq |
| `SEMANTIC_SCHOLAR_API_KEY` | Optional key for higher Semantic Scholar API rate limits | Optional |
| `BACKEND_PORT` | Port for the FastAPI backend server | `8000` |

---

## 🛠️ Testing & Verification

To verify that all components of the backend and frontend are operating correctly:

### Frontend Type Safety & Production Build
```bash
npm run build
```
*Executes TypeScript strict type-checking (`tsc`) and bundles optimized production assets via Vite.*

### Backend Tests
A centralized verification CLI is available at `backend/run_tests.py`:
Ensure your Python virtual environment is activated, then run :
```powershell
# Run fast unit test suite (70 tests, < 2 minutes)
python backend/run_tests.py --unit

# Run model provider & vision tests (21 tests, ~45 seconds)
python backend/run_tests.py --backend

# Run live end-to-end synthesis pipelines (with your configured models)
python backend/run_tests.py --e2e

# Run tests with temporary backend switch to cloud (without modifying .env)
python backend/run_tests.py --backend --switch cloud

# Run complete application verification suite
python backend/run_tests.py --all
```

---

## 🔒 Security & Privacy Guarantees

- **Local-First Execution:** Your projects, uploaded documents, chat conversations, and drafts reside strictly in `backend/data/workbench.db` and the sandboxed `workspace/projects/{project_id}/` folder on your machine.
- **Private Offline Option:** By configuring your preferred local model in Ollama, zero research data, prompt tokens, or diagram pixels are transmitted to external servers.
- **No Secret Leaks:** Frontend client bundles never contain secret API keys; all external model and search calls are brokered through the sandboxed Python backend via `backend/.env`.

---

## 🤝 Contributing & Community

Contributions are what make the open source community such an amazing place to learn, inspire, and create. Any contributions you make to **IdeaReGen** are **greatly appreciated**.

- **Contributing Guidelines:** Please read our [Contributing Guide](CONTRIBUTING.md) for details on our code of conduct, development setup, and pull request process.
- **Code of Conduct:** We are committed to providing a welcoming community. See [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).
- **Security Policy:** To report security vulnerabilities or read our privacy guarantees, refer to [SECURITY.md](SECURITY.md).

---

## 📄 License

This project is open-source and licensed under the **MIT License** — see the [LICENSE](LICENSE) file for details.
