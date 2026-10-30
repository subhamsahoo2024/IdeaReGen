## 📝 Description

Please provide a brief summary of the changes introduced in this pull request and the motivation behind them. If this PR closes or relates to an open issue, please reference it.

Fixes #(issue)

---

## 🔍 Type of Change

Please delete options that are not relevant:

- [ ] 🐛 Bug fix (non-breaking change which fixes an issue)
- [ ] ✨ New feature (non-breaking change which adds functionality)
- [ ] 💥 Breaking change (fix or feature that would cause existing functionality to not work as expected)
- [ ] 📚 Documentation update
- [ ] 🎨 UI/UX styling improvement
- [ ] ⚡ Performance optimization
- [ ] 🧪 Tests / CI update

---

## 🧪 How Has This Been Tested?

Please describe the tests you ran to verify your changes:

- [ ] Frontend: `npm run build` completed with zero TypeScript or bundling errors.
- [ ] Backend: Ran unit test suite via `python -m unittest discover -s backend/tests -p "test_*.py"`.
- [ ] End-to-end desktop verification: Tested in Tauri desktop shell (`npm run tauri dev`) or web mode (`npm run dev`).

**Environment Details:**
- OS: [e.g. Windows 11, macOS Sequoia, Ubuntu 24.04]
- LLM Provider: [e.g. Ollama (qwen2.5:3b), Gemini 3.8 Flash, Groq]

---

## 📋 Checklist

- [ ] My code follows the architectural guidelines of IdeaReGen (see [`AGENTS.md`](AGENTS.md) and [`CONTRIBUTING.md`](CONTRIBUTING.md)).
- [ ] I have performed a self-review of my own code.
- [ ] I have commented my code, particularly in hard-to-understand areas.
- [ ] I have made corresponding changes to the documentation (if applicable).
- [ ] My changes generate no new warnings or lint errors.
- [ ] **Crucial:** No secret API keys (`.env`), private datasets, or build binaries are committed.
- [ ] All file operations remain strictly confined to the project sandbox (`workspace/projects/{project_id}/`).

