# Contributing to IdeaReGen

First off, thank you for considering contributing to **IdeaReGen - Ideate, Research, Generate**! 🎉

Whether you're fixing a bug, adding support for a new local LLM provider, refining the academic document compiler, or improving the 3-pane desktop user interface, your contributions help make academic research and engineering documentation more accessible, verifiable, and private.

---

## 📜 Code of Conduct

By participating in this project, you agree to abide by our [Code of Conduct](CODE_OF_CONDUCT.md). Please report any unacceptable behavior to [subhamsahoo12346@outlook.com](mailto:subhamsahoo12346@outlook.com).

---

## 🧭 How Can I Contribute?

### 1. Reporting Bugs
- Check the [GitHub Issues](https://github.com/subhamsahoo2024/idearegen/issues) tab to verify if the issue has already been reported.
- If not, open a new issue using the **Bug Report** template.
- Provide a clear, descriptive title and step-by-step reproduction instructions.
- Include relevant system details (OS, Node.js version, Python version, GPU/CPU specifications, Ollama version if applicable).
- Paste console logs or error stack traces (redacting any private lab data or API keys).

### 2. Suggesting Enhancements
- Open a new issue using the **Feature Request** template.
- Explain the motivation behind the suggestion and provide concrete examples or user stories.
- Specify whether the enhancement touches the frontend workspace, backend agent graphs, local LLM inference, or export pipelines.

### 3. Submitting Pull Requests
- Fork the repository and create a descriptive branch:
  - `feat/novelty-matrix-export`
  - `fix/tectonic-compilation-timeout`
  - `docs/clarify-ollama-setup`
- Keep your changes focused and atomic. Avoid combining unrelated fixes into a single PR.
- Ensure all tests and TypeScript compilation pass before opening your PR.

---

## 🛠️ Local Development Setup

### Prerequisites
- **Node.js**: v18.0.0 or higher & `npm`
- **Python**: v3.10 or higher
- **Rust & Cargo**: Required for building the Tauri desktop shell ([Install Rust](https://www.rust-lang.org/tools/install))
- *(Optional)* **Ollama**: For running local offline inference (you can configure any reasoning and vision models of your choice in `backend/.env`)

### 1. Clone & Fork
```bash
git clone https://github.com/your-username/idearegen.git
cd idearegen
```

### 2. Frontend Setup
```bash
npm install
npm run dev
```
The development UI is available at `http://localhost:1420`.

### 3. Backend Setup
```bash
# Create virtual environment
python -m venv backend/venv

# Activate virtual environment
# Windows (PowerShell):
.\backend\venv\Scripts\Activate.ps1
# Linux / macOS:
source backend/venv/bin/activate

# Install dependencies
pip install -r backend/requirements.txt

# Configure environment variables
cp backend/.env.example backend/.env

# Launch backend development server
python backend/run.py
```
The FastAPI server will start on `http://127.0.0.1:8000`.

---

## 📐 Architecture & Coding Guidelines

Contributors are expected to adhere to the core architectural principles outlined in [`AGENTS.md`](AGENTS.md):

### 1. Sandbox & File Safety
- **Strict Project Isolation:** All file reading and writing operations must be confined to `workspace/projects/{project_id}/`. Never write or access paths outside this directory.
- **Filename Sanitization:** Always sanitize user-provided file names before saving to disk to prevent directory traversal (`..` or root slash vulnerabilities).

### 2. Terminology & Branding
- **Project Name:** Always refer to the application as **IdeaReGen - Ideate, Research, Generate**.
- **Deliverable Formats:** Deliverable formats are **Research Paper** and **Project Report**. Do not use "IEEE paper" in user-facing labels, synthesis prompts, or documentation.

### 3. Code Quality & Type Safety
- **Frontend (TypeScript):** Strict TypeScript mode is enabled. Do not use `any`. Explicitly type all API payloads, responses, and UI props.
- **Backend (Python):** Use type annotations across all function signatures. Use Pydantic models for request validation and response schemas.
- **Styling:** Use Tailwind CSS utility classes. Maintain the dark-mode aesthetic (`bg-slate-950` root, `bg-slate-900` panels, `border-slate-800` borders, `text-slate-100` text). Avoid inline styles unless computing dynamic layout heights or rendering SVG diagrams.

### 4. Hardware Consciousness
- When developing local inference features, optimize for consumer-grade hardware (CPU or 16 GB RAM laptops). Use sequential model loading in Ollama and keep vector embeddings lightweight (`all-MiniLM-L6-v2`).

---

## 🧪 Testing & Verification

Before submitting a Pull Request, verify that your changes pass all checks:

### Frontend Verification
```bash
# Type check and production Vite bundle
npm run build
```

### Backend Verification
```bash
# Activate backend virtual environment
.\backend\venv\Scripts\Activate.ps1  # Windows
source backend/venv/bin/activate       # Linux/macOS

# Run the test suite
python -m unittest discover -s backend/tests -p "test_*.py"
```

---

## 📝 Commit Conventions

We follow the [Conventional Commits](https://www.conventionalcommits.org/) specification:

- `feat:` A new user-facing feature (e.g., `feat: add support for dynamic section planning`)
- `fix:` A bug fix (e.g., `fix: resolve latex math formula escaping in docx exporter`)
- `docs:` Documentation changes only (e.g., `docs: add troubleshooting steps for Ollama on Linux`)
- `refactor:` Code refactoring without changing functionality (e.g., `refactor: modularize document synthesizer graph`)
- `perf:` Performance improvements (e.g., `perf: optimize chroma embedding batching`)
- `test:` Adding or updating tests (e.g., `test: add unit tests for vision parser fallback`)
- `chore:` Maintenance tasks, dependency updates, or build configs (e.g., `chore: bump tauri plugins to latest v2`)

---

## 🚀 Pull Request Checklist

When opening your PR, please verify:
- [ ] My code adheres to the project's coding conventions and formatting guidelines.
- [ ] `npm run build` succeeds with zero TypeScript or bundling errors.
- [ ] Backend tests pass without errors.
- [ ] No secret API keys or private data files are included in the commit.
- [ ] I have updated relevant documentation if my changes modify configuration or features.
- [ ] My PR title follows Conventional Commits format.

Thank you for helping build **IdeaReGen**! 🚀

