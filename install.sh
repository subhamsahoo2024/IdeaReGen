#!/usr/bin/env bash
set -euo pipefail

# ==============================================================================
# IdeaReGen - Ideate, Research, Generate
# Cross-Platform Installer for macOS & Linux
# ==============================================================================

REPO_URL="https://github.com/subhamsahoo2024/IdeaReGen.git"
APP_NAME="IdeaReGen"

# ─── Colors & Logging ──────────────────────────────────────────────────────────
if [[ -t 1 && -z "${NO_COLOR:-}" ]]; then
  BOLD="\033[1m"
  CYAN="\033[36m"
  GREEN="\033[32m"
  YELLOW="\033[33m"
  RED="\033[31m"
  DIM="\033[2m"
  RESET="\033[0m"
else
  BOLD="" CYAN="" GREEN="" YELLOW="" RED="" DIM="" RESET=""
fi

info()    { echo -e "${CYAN}[INFO]${RESET} $*"; }
success() { echo -e "${GREEN}[OK]${RESET}   $*"; }
warn()    { echo -e "${YELLOW}[WARN]${RESET} $*"; }
error()   { echo -e "${RED}[ERR]${RESET}  $*" >&2; }
header()  { echo -e "\n${BOLD}${CYAN}==> $*${RESET}"; }

# ─── TTY-Safe Prompt Helpers (works even under curl | bash) ────────────────────
read_tty() {
  local __var_name="$1"
  local __prompt="$2"
  local __val=""
  if [[ -t 0 ]]; then
    read -r -p "$__prompt" __val
  elif [[ -r /dev/tty ]]; then
    read -r -p "$__prompt" __val </dev/tty
  else
    error "Interactive terminal required for prompting. Please run ./install.sh in a terminal."
    exit 1
  fi
  printf -v "$__var_name" '%s' "$__val"
}

read_secret_tty() {
  local __var_name="$1"
  local __prompt="$2"
  local __val=""
  if [[ -t 0 ]]; then
    read -r -s -p "$__prompt" __val
    echo ""
  elif [[ -r /dev/tty ]]; then
    read -r -s -p "$__prompt" __val </dev/tty
    echo "" >/dev/tty
  else
    error "Interactive terminal required for secret input."
    exit 1
  fi
  printf -v "$__var_name" '%s' "$__val"
}

prompt_default() {
  local __var_name="$1"
  local __label="$2"
  local __default="$3"
  local __input=""
  read_tty __input "$__label [${__default}]: "
  if [[ -z "$__input" ]]; then
    __input="$__default"
  fi
  printf -v "$__var_name" '%s' "$__input"
}

prompt_yes_no() {
  local __prompt="$1"
  local __default="${2:-y}"
  local __suffix="[Y/n]"
  if [[ "$__default" =~ ^[Nn]$ ]]; then
    __suffix="[y/N]"
  fi
  local __ans=""
  read_tty __ans "$__prompt $__suffix: "
  __ans="${__ans:-$__default}"
  [[ "$__ans" =~ ^[Yy]$ ]]
}

# ─── OS & Architecture Detection ───────────────────────────────────────────────
OS_TYPE="$(uname -s)"
ARCH_TYPE="$(uname -m)"

if [[ "$OS_TYPE" != "Darwin" && "$OS_TYPE" != "Linux" ]]; then
  error "Unsupported OS '$OS_TYPE'. Use install.ps1 on Windows."
  exit 1
fi

echo -e "${BOLD}${CYAN}"
echo "======================================================================"
echo "  IdeaReGen - Ideate, Research, Generate (Installer)"
echo "  Platform: $OS_TYPE ($ARCH_TYPE)"
echo "======================================================================"
echo -e "${RESET}"

# ─── 1. Locate or Clone Repository ─────────────────────────────────────────────
header "1. Locating IdeaReGen Repository"

is_repo_root() {
  local dir="$1"
  [[ -f "$dir/package.json" && -f "$dir/backend/requirements.txt" && -f "$dir/src-tauri/tauri.conf.json" ]]
}

REPO_DIR=""
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd || pwd)"

if is_repo_root "$(pwd)"; then
  REPO_DIR="$(pwd)"
elif is_repo_root "$SCRIPT_DIR"; then
  REPO_DIR="$SCRIPT_DIR"
else
  info "Not currently inside an IdeaReGen repository clone."
  if ! command -v git >/dev/null 2>&1; then
    error "'git' is required to clone IdeaReGen. Please install git and re-run."
    exit 1
  fi
  local_default_dir="$PWD/IdeaReGen"
  prompt_default CLONE_DIR "Enter directory to clone IdeaReGen into" "$local_default_dir"
  CLONE_DIR="${CLONE_DIR/#\~/$HOME}"
  if [[ -d "$CLONE_DIR/.git" ]] && is_repo_root "$CLONE_DIR"; then
    info "Found existing clone at $CLONE_DIR"
    REPO_DIR="$CLONE_DIR"
  else
    info "Cloning $REPO_URL into $CLONE_DIR..."
    git clone "$REPO_URL" "$CLONE_DIR"
    REPO_DIR="$CLONE_DIR"
  fi
fi

cd "$REPO_DIR"
success "Using repository at: $REPO_DIR"

# ─── 2. Prerequisite Verification (Fail-Fast) ──────────────────────────────────
header "2. Checking Prerequisites"

MISSING_CORE=0

# Python >= 3.10
PYTHON_BIN=""
for cand in python3 python; do
  if command -v "$cand" >/dev/null 2>&1; then
    if "$cand" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" 2>/dev/null; then
      PYTHON_BIN="$cand"
      break
    fi
  fi
done

if [[ -z "$PYTHON_BIN" ]]; then
  error "Python 3.10+ is required but was not found."
  if [[ "$OS_TYPE" == "Darwin" ]]; then
    echo "  Install via Homebrew: brew install python@3.12"
  else
    echo "  Install via package manager, e.g.: sudo apt-get install -y python3 python3-venv python3-pip"
  fi
  MISSING_CORE=1
else
  PY_VER="$("$PYTHON_BIN" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}")')"
  if ! "$PYTHON_BIN" -m venv --help >/dev/null 2>&1; then
    error "Python $PY_VER found, but the 'venv' module is missing."
    echo "  On Debian/Ubuntu: sudo apt-get install -y python3-venv"
    MISSING_CORE=1
  elif ! "$PYTHON_BIN" -m pip --version >/dev/null 2>&1 && ! "$PYTHON_BIN" -m ensurepip --version >/dev/null 2>&1; then
    error "Python $PY_VER found, but 'pip' / 'ensurepip' is missing."
    echo "  On Debian/Ubuntu: sudo apt-get install -y python3-pip"
    MISSING_CORE=1
  else
    success "Python $PY_VER ($PYTHON_BIN)"
  fi
fi

# Node.js >= 18 & npm
if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
  error "Node.js 18+ and npm are required."
  echo "  Install from https://nodejs.org/ or via nvm / Homebrew (brew install node)."
  MISSING_CORE=1
else
  NODE_MAJOR="$(node -v | sed -E 's/^v([0-9]+).*/\1/')"
  if [[ "$NODE_MAJOR" -lt 18 ]]; then
    error "Node.js $(node -v) is too old; v18.0.0+ is required."
    MISSING_CORE=1
  else
    success "Node.js $(node -v) & npm $(npm -v)"
  fi
fi

# Rust & Cargo
if ! command -v rustc >/dev/null 2>&1 || ! command -v cargo >/dev/null 2>&1; then
  error "Rust & Cargo are required to compile the Tauri desktop shell."
  echo "  Install via rustup: curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh"
  MISSING_CORE=1
else
  success "Rust $(rustc --version | awk '{print $2}') & Cargo"
fi

# OS-specific Tauri build dependencies
if [[ "$OS_TYPE" == "Darwin" ]]; then
  if ! xcode-select -p >/dev/null 2>&1; then
    error "Xcode Command Line Tools are required on macOS."
    echo "  Run: xcode-select --install"
    MISSING_CORE=1
  else
    success "Xcode Command Line Tools"
  fi
else
  LINUX_DEPS_MISSING=0
  if ! command -v cc >/dev/null 2>&1 && ! command -v gcc >/dev/null 2>&1; then
    warn "C compiler (gcc/cc) not found."
    LINUX_DEPS_MISSING=1
  fi
  if ! command -v pkg-config >/dev/null 2>&1; then
    warn "pkg-config not found."
    LINUX_DEPS_MISSING=1
  else
    if ! pkg-config --exists webkit2gtk-4.1 2>/dev/null && ! pkg-config --exists webkit2gtk-4.0 2>/dev/null; then
      warn "webkit2gtk-4.1 (or 4.0) development libraries not found."
      LINUX_DEPS_MISSING=1
    fi
    for lib in gtk+-3.0 openssl librsvg-2.0; do
      if ! pkg-config --exists "$lib" 2>/dev/null; then
        warn "Missing pkg-config library: $lib"
        LINUX_DEPS_MISSING=1
      fi
    done
  fi
  if ! command -v patchelf >/dev/null 2>&1; then
    warn "patchelf not found (required for Tauri AppImage/bundle packaging)."
    LINUX_DEPS_MISSING=1
  fi

  if [[ "$LINUX_DEPS_MISSING" -eq 1 ]]; then
    error "Required Tauri v2 Linux system dependencies are missing."
    echo "  Install them using your distro package manager:"
    echo "    Ubuntu/Debian: sudo apt-get update && sudo apt-get install -y libwebkit2gtk-4.1-dev build-essential curl wget file libxdo-dev libssl-dev libayatana-appindicator3-dev librsvg2-dev patchelf"
    echo "    Fedora:        sudo dnf install -y webkit2gtk4.1-devel openssl-devel curl wget file libappindicator-gtk3-devel librsvg2-devel patchelf @development-tools"
    echo "    Arch Linux:    sudo pacman -S --needed webkit2gtk-4.1 base-devel curl wget file openssl appmenu-gtk-module libappindicator-gtk3 librsvg patchelf"
    MISSING_CORE=1
  else
    success "Linux Tauri v2 build libraries"
  fi
fi

if [[ "$MISSING_CORE" -ne 0 ]]; then
  error "Prerequisite check failed. Install the missing dependencies above and re-run ./install.sh."
  exit 1
fi

# Optional runtime tools
if command -v pandoc >/dev/null 2>&1; then
  success "Pandoc ($(pandoc --version | head -n 1)) found for .docx export"
else
  warn "Pandoc not found. Word (.docx) export with Pandoc requires Pandoc:"
  if [[ "$OS_TYPE" == "Darwin" ]]; then
    echo -e "  ${DIM}brew install pandoc${RESET}"
  else
    echo -e "  ${DIM}sudo apt-get install -y pandoc   (or equivalent)${RESET}"
  fi
fi

HAS_OLLAMA=0
if command -v ollama >/dev/null 2>&1; then
  HAS_OLLAMA=1
  success "Ollama CLI found ($(ollama --version 2>/dev/null || echo 'installed'))"
else
  warn "Ollama CLI not found (only needed if you choose 'local' offline LLM mode)."
  echo -e "  ${DIM}Install from https://ollama.com${RESET}"
fi

# ─── 3. Interactive .env Configuration Wizard ──────────────────────────────────
header "3. Configuring Environment Variables (.env)"

REPO_ENV_PATH="$REPO_DIR/backend/.env"
if [[ "$OS_TYPE" == "Darwin" ]]; then
  PERSISTENT_DIR="$HOME/Library/Application Support/IdeaReGen"
else
  PERSISTENT_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/idearegen"
fi
PERSISTENT_ENV_PATH="$PERSISTENT_DIR/.env"

mkdir -p "$PERSISTENT_DIR"
chmod 700 "$PERSISTENT_DIR"

CONFIGURE_ENV=1
if [[ -f "$REPO_ENV_PATH" || -f "$PERSISTENT_ENV_PATH" ]]; then
  info "Existing configuration detected:"
  [[ -f "$REPO_ENV_PATH" ]] && echo "  - $REPO_ENV_PATH"
  [[ -f "$PERSISTENT_ENV_PATH" ]] && echo "  - $PERSISTENT_ENV_PATH"
  if ! prompt_yes_no "Do you want to reconfigure and overwrite .env?" "n"; then
    CONFIGURE_ENV=0
    if [[ -f "$REPO_ENV_PATH" && ! -f "$PERSISTENT_ENV_PATH" ]]; then
      cp "$REPO_ENV_PATH" "$PERSISTENT_ENV_PATH"
      chmod 600 "$PERSISTENT_ENV_PATH"
      success "Synced $REPO_ENV_PATH -> $PERSISTENT_ENV_PATH"
    elif [[ -f "$PERSISTENT_ENV_PATH" && ! -f "$REPO_ENV_PATH" ]]; then
      cp "$PERSISTENT_ENV_PATH" "$REPO_ENV_PATH"
      chmod 600 "$REPO_ENV_PATH"
      success "Synced $PERSISTENT_ENV_PATH -> $REPO_ENV_PATH"
    else
      success "Keeping existing .env configuration."
    fi
  fi
fi

# Helper to format a single .env value safely
format_env_line() {
  local key="$1"
  local val="$2"
  # Strip any CR/LF characters
  val="${val//$'\r'/}"
  val="${val//$'\n'/}"
  if [[ -z "$val" ]]; then
    printf '%s=\n' "$key"
  elif [[ "$val" =~ [[:space:]#\"\'\$\\] ]]; then
    local escaped="${val//\\/\\\\}"
    escaped="${escaped//\"/\\\"}"
    printf '%s="%s"\n' "$key" "$escaped"
  else
    printf '%s=%s\n' "$key" "$val"
  fi
}

LLM_BACKEND="local"
OLLAMA_BASE_URL="http://localhost:11434"
OLLAMA_CHAT_MODEL="qwen2.5:3b"
OLLAMA_VISION_MODEL="moondream"
OLLAMA_NUM_CTX="2048"
OLLAMA_NUM_THREAD="4"
OLLAMA_KEEP_ALIVE="60s"
GEMINI_API_KEY=""
GEMINI_CHAT_MODEL="gemini-3.8-flash"
GEMINI_VISION_MODEL="gemini-3.8-flash"
GROQ_API_KEY=""
GROQ_MODEL="openai/gpt-oss-120b"
SEMANTIC_SCHOLAR_API_KEY=""
HF_TOKEN=""
BACKEND_HOST="127.0.0.1"
BACKEND_PORT="8000"

if [[ "$CONFIGURE_ENV" -eq 1 ]]; then
  echo ""
  echo "Choose your primary LLM inference mode:"
  echo "  1) local  - 100% offline & private via Ollama (recommended for privacy)"
  echo "  2) cloud  - Google Gemini / Groq APIs (fastest, requires API key)"
  MODE_CHOICE=""
  while true; do
    read_tty MODE_CHOICE "Select mode [1 or 2, default 1]: "
    MODE_CHOICE="${MODE_CHOICE:-1}"
    case "$MODE_CHOICE" in
      1|local|LOCAL)
        LLM_BACKEND="local"
        break
        ;;
      2|cloud|CLOUD)
        LLM_BACKEND="cloud"
        break
        ;;
      *)
        warn "Please enter 1 (local) or 2 (cloud)."
        ;;
    esac
  done
  success "Selected LLM_BACKEND=$LLM_BACKEND"

  CONFIGURE_CLOUD=0
  if [[ "$LLM_BACKEND" == "local" ]]; then
    echo ""
    info "Configure Local Ollama settings (press Enter for defaults):"
    prompt_default OLLAMA_BASE_URL     "  Ollama Base URL"       "$OLLAMA_BASE_URL"
    prompt_default OLLAMA_CHAT_MODEL   "  Local Chat/Text Model" "$OLLAMA_CHAT_MODEL"
    prompt_default OLLAMA_VISION_MODEL "  Local Vision Model"    "$OLLAMA_VISION_MODEL"
    prompt_default OLLAMA_NUM_CTX      "  Context Window (num_ctx)" "$OLLAMA_NUM_CTX"
    prompt_default OLLAMA_NUM_THREAD   "  CPU Threads (num_thread)" "$OLLAMA_NUM_THREAD"
    prompt_default OLLAMA_KEEP_ALIVE   "  Keep-Alive Window"     "$OLLAMA_KEEP_ALIVE"

    if prompt_yes_no "Also configure optional Cloud API fallback keys (Gemini/Groq)?" "n"; then
      CONFIGURE_CLOUD=1
    fi
  else
    CONFIGURE_CLOUD=1
  fi

  if [[ "$CONFIGURE_CLOUD" -eq 1 ]]; then
    echo ""
    info "Configure Cloud API credentials (input is masked; press Enter to skip optional keys):"
    while true; do
      read_secret_tty GEMINI_API_KEY "  Google Gemini API Key (https://aistudio.google.com/app/apikey): "
      if [[ -n "$GEMINI_API_KEY" ]]; then
        prompt_default GEMINI_CHAT_MODEL   "  Gemini Chat Model"   "$GEMINI_CHAT_MODEL"
        prompt_default GEMINI_VISION_MODEL "  Gemini Vision Model" "$GEMINI_VISION_MODEL"
      fi

      read_secret_tty GROQ_API_KEY "  Groq API Key (optional fallback, https://console.groq.com/keys): "
      if [[ -n "$GROQ_API_KEY" ]]; then
        prompt_default GROQ_MODEL "  Groq Model" "$GROQ_MODEL"
      fi

      if [[ "$LLM_BACKEND" == "cloud" && -z "$GEMINI_API_KEY" && -z "$GROQ_API_KEY" ]]; then
        warn "Cloud mode requires at least a Gemini or Groq API key."
        if ! prompt_yes_no "Re-enter cloud API keys?" "y"; then
          break
        fi
      else
        break
      fi
    done
  fi

  echo ""
  info "Optional research & model-hub tokens (press Enter to skip):"
  read_secret_tty SEMANTIC_SCHOLAR_API_KEY "  Semantic Scholar API Key (optional): "
  read_secret_tty HF_TOKEN                 "  HuggingFace Token (optional): "

  echo ""
  prompt_default BACKEND_PORT "Backend API Port" "$BACKEND_PORT"

  # Backup existing .env files if present
  [[ -f "$REPO_ENV_PATH" ]] && cp "$REPO_ENV_PATH" "${REPO_ENV_PATH}.bak"
  [[ -f "$PERSISTENT_ENV_PATH" ]] && cp "$PERSISTENT_ENV_PATH" "${PERSISTENT_ENV_PATH}.bak"

  # Write safely with restrictive permissions
  TMP_ENV="$(mktemp)"
  chmod 600 "$TMP_ENV"
  {
    echo "# =============================================================================="
    echo "# IdeaReGen - Ideate, Research, Generate - Backend Environment Configuration"
    echo "# Generated by install.sh on $(date -u '+%Y-%m-%dT%H:%M:%SZ')"
    echo "# =============================================================================="
    echo ""
    format_env_line "LLM_BACKEND" "$LLM_BACKEND"
    echo ""
    echo "# Local Model Orchestration (Ollama)"
    format_env_line "OLLAMA_BASE_URL" "$OLLAMA_BASE_URL"
    format_env_line "OLLAMA_CHAT_MODEL" "$OLLAMA_CHAT_MODEL"
    format_env_line "OLLAMA_VISION_MODEL" "$OLLAMA_VISION_MODEL"
    format_env_line "LOCAL_TEXT_MODEL" "$OLLAMA_CHAT_MODEL"
    format_env_line "LOCAL_VISION_MODEL" "$OLLAMA_VISION_MODEL"
    format_env_line "OLLAMA_NUM_CTX" "$OLLAMA_NUM_CTX"
    format_env_line "OLLAMA_NUM_THREAD" "$OLLAMA_NUM_THREAD"
    format_env_line "OLLAMA_KEEP_ALIVE" "$OLLAMA_KEEP_ALIVE"
    echo ""
    echo "# Google Gemini API"
    format_env_line "GEMINI_API_KEY" "$GEMINI_API_KEY"
    format_env_line "GEMINI_CHAT_MODEL" "$GEMINI_CHAT_MODEL"
    format_env_line "GEMINI_VISION_MODEL" "$GEMINI_VISION_MODEL"
    echo ""
    echo "# Groq API"
    format_env_line "GROQ_API_KEY" "$GROQ_API_KEY"
    format_env_line "GROQ_MODEL" "$GROQ_MODEL"
    echo ""
    echo "# Literature & HuggingFace Tokens"
    format_env_line "SEMANTIC_SCHOLAR_API_KEY" "$SEMANTIC_SCHOLAR_API_KEY"
    format_env_line "HF_TOKEN" "$HF_TOKEN"
    format_env_line "HF_HUB_DISABLE_SYMLINKS_WARNING" "1"
    echo ""
    echo "# Server & Application Configuration"
    format_env_line "BACKEND_HOST" "$BACKEND_HOST"
    format_env_line "BACKEND_PORT" "$BACKEND_PORT"
    format_env_line "ENVIRONMENT" "production"
    format_env_line "LOG_LEVEL" "INFO"
  } > "$TMP_ENV"

  cp "$TMP_ENV" "$REPO_ENV_PATH"
  cp "$TMP_ENV" "$PERSISTENT_ENV_PATH"
  rm -f "$TMP_ENV"
  chmod 600 "$REPO_ENV_PATH" "$PERSISTENT_ENV_PATH"

  success "Wrote secure .env (mode 600) to:"
  echo "  - $REPO_ENV_PATH"
  echo "  - $PERSISTENT_ENV_PATH"
fi

# Offer to pull Ollama models if local mode and Ollama is available
if [[ "$LLM_BACKEND" == "local" && "$HAS_OLLAMA" -eq 1 ]]; then
  if prompt_yes_no "Pull configured Ollama models ($OLLAMA_CHAT_MODEL, $OLLAMA_VISION_MODEL) now?" "y"; then
    info "Pulling $OLLAMA_CHAT_MODEL..."
    ollama pull "$OLLAMA_CHAT_MODEL" || warn "Could not pull $OLLAMA_CHAT_MODEL (ensure Ollama daemon is running)."
    info "Pulling $OLLAMA_VISION_MODEL..."
    ollama pull "$OLLAMA_VISION_MODEL" || warn "Could not pull $OLLAMA_VISION_MODEL (ensure Ollama daemon is running)."
  fi
fi

# ─── 4. Python Virtual Environment & Backend Sidecar Build ─────────────────────
header "4. Setting Up Python Environment & Building Backend Sidecar"

VENV_DIR="$REPO_DIR/backend/venv"
if [[ ! -d "$VENV_DIR" ]]; then
  info "Creating Python virtual environment at backend/venv..."
  "$PYTHON_BIN" -m venv "$VENV_DIR"
fi

VENV_PY="$VENV_DIR/bin/python"
info "Installing backend Python dependencies (this may take a few minutes)..."
"$VENV_PY" -m pip install --upgrade pip
"$VENV_PY" -m pip install -r "$REPO_DIR/backend/requirements.txt"
"$VENV_PY" -m pip install pyinstaller

info "Packaging FastAPI backend sidecar with PyInstaller..."
"$VENV_PY" "$REPO_DIR/backend/build_backend.py"

TRIPLE="$(rustc -vV | awk '/^host:/ {print $2}')"
SIDECAR_PATH="$REPO_DIR/src-tauri/binaries/backend-sidecar-$TRIPLE"
if [[ ! -s "$SIDECAR_PATH" ]]; then
  error "Expected backend sidecar binary not found at $SIDECAR_PATH"
  exit 1
fi
chmod +x "$SIDECAR_PATH"
success "Backend sidecar built: $SIDECAR_PATH"

# ─── 5. Frontend & Tauri Desktop Application Build ─────────────────────────────
header "5. Building Frontend & Tauri Desktop Bundle"

info "Installing Node.js dependencies..."
if [[ -f "$REPO_DIR/package-lock.json" ]]; then
  npm ci || npm install
else
  npm install
fi

info "Type-checking and building frontend..."
npm run build

info "Compiling Tauri v2 desktop bundle (this may take several minutes on first build)..."
npm run tauri build
success "Tauri desktop build completed."

# ─── 6. OS Installation & Native OS Shortcuts ───────────────────────────────────
header "6. Installing IdeaReGen & Registering Native Shortcuts"

INSTALLED_LAUNCH_CMD=""
INSTALLED_APP_PATH=""

if [[ "$OS_TYPE" == "Darwin" ]]; then
  MAC_APP_SRC="$REPO_DIR/src-tauri/target/release/bundle/macos/${APP_NAME}.app"
  DMG_MOUNTED=""

  if [[ ! -d "$MAC_APP_SRC" ]]; then
    DMG_FILE="$(find "$REPO_DIR/src-tauri/target/release/bundle/dmg" -maxdepth 1 -name '*.dmg' 2>/dev/null | head -n 1 || true)"
    if [[ -n "$DMG_FILE" ]]; then
      info "Mounting $DMG_FILE..."
      DMG_MOUNTED="$(hdiutil attach -nobrowse -readonly "$DMG_FILE" | awk '/\/Volumes\// {print substr($0, index($0, "/Volumes/"))}' | head -n 1)"
      if [[ -d "$DMG_MOUNTED/${APP_NAME}.app" ]]; then
        MAC_APP_SRC="$DMG_MOUNTED/${APP_NAME}.app"
      fi
    fi
  fi

  if [[ ! -d "$MAC_APP_SRC" ]]; then
    error "Built ${APP_NAME}.app not found under src-tauri/target/release/bundle/"
    [[ -n "$DMG_MOUNTED" ]] && hdiutil detach "$DMG_MOUNTED" >/dev/null 2>&1 || true
    exit 1
  fi

  TARGET_APPS_DIR="$HOME/Applications"
  mkdir -p "$TARGET_APPS_DIR"
  INSTALLED_APP_PATH="$TARGET_APPS_DIR/${APP_NAME}.app"

  rm -rf "$INSTALLED_APP_PATH"
  if command -v ditto >/dev/null 2>&1; then
    ditto "$MAC_APP_SRC" "$INSTALLED_APP_PATH"
  else
    cp -R "$MAC_APP_SRC" "$INSTALLED_APP_PATH"
  fi
  xattr -dr com.apple.quarantine "$INSTALLED_APP_PATH" 2>/dev/null || true

  if [[ -n "$DMG_MOUNTED" ]]; then
    hdiutil detach "$DMG_MOUNTED" >/dev/null 2>&1 || true
  fi

  INSTALLED_LAUNCH_CMD="open \"$INSTALLED_APP_PATH\""
  success "Installed native macOS .app bundle: $INSTALLED_APP_PATH"
else
  DEB_FILE="$(find "$REPO_DIR/src-tauri/target/release/bundle/deb" -maxdepth 1 -name '*.deb' 2>/dev/null | head -n 1 || true)"
  APPIMAGE_FILE="$(find "$REPO_DIR/src-tauri/target/release/bundle/appimage" -maxdepth 1 -name '*.AppImage' 2>/dev/null | head -n 1 || true)"

  EXEC_PATH=""
  if [[ -n "$DEB_FILE" ]] && command -v dpkg >/dev/null 2>&1 && command -v apt-get >/dev/null 2>&1; then
    info "Installing Debian package: $DEB_FILE"
    if sudo dpkg -i "$DEB_FILE" || sudo apt-get install -f -y; then
      EXEC_PATH="$(command -v idearegen || echo '/usr/bin/idearegen')"
      INSTALLED_APP_PATH="$EXEC_PATH"
      success "Installed .deb package ($EXEC_PATH)"
    else
      warn ".deb installation failed; falling back to AppImage install."
    fi
  fi

  if [[ -z "$EXEC_PATH" && -n "$APPIMAGE_FILE" ]]; then
    mkdir -p "$HOME/.local/bin"
    INSTALLED_APP_PATH="$HOME/.local/bin/${APP_NAME}.AppImage"
    cp "$APPIMAGE_FILE" "$INSTALLED_APP_PATH"
    chmod +x "$INSTALLED_APP_PATH"
    EXEC_PATH="$INSTALLED_APP_PATH"
    success "Installed AppImage: $INSTALLED_APP_PATH"
  fi

  if [[ -z "$EXEC_PATH" ]]; then
    BIN_FILE="$REPO_DIR/src-tauri/target/release/idearegen"
    if [[ -x "$BIN_FILE" ]]; then
      mkdir -p "$HOME/.local/bin"
      INSTALLED_APP_PATH="$HOME/.local/bin/idearegen"
      cp "$BIN_FILE" "$INSTALLED_APP_PATH"
      chmod +x "$INSTALLED_APP_PATH"
      EXEC_PATH="$INSTALLED_APP_PATH"
      success "Installed release binary: $INSTALLED_APP_PATH"
    else
      error "No installable Linux bundle (.deb, .AppImage, or binary) found."
      exit 1
    fi
  fi

  # Install icon and native .desktop launcher
  ICON_SRC="$REPO_DIR/src-tauri/icons/128x128.png"
  ICON_DIR="$HOME/.local/share/icons/hicolor/128x128/apps"
  ICON_NAME="idearegen"
  if [[ -f "$ICON_SRC" ]]; then
    mkdir -p "$ICON_DIR"
    cp "$ICON_SRC" "$ICON_DIR/idearegen.png"
  fi

  APPS_DIR="$HOME/.local/share/applications"
  mkdir -p "$APPS_DIR"
  DESKTOP_FILE="$APPS_DIR/idearegen.desktop"
  cat > "$DESKTOP_FILE" <<EOF
[Desktop Entry]
Type=Application
Name=IdeaReGen
GenericName=AI Research Workbench
Comment=Ideate, Research, Generate - Local AI Research Workbench
Exec="$EXEC_PATH"
Icon=$ICON_NAME
Terminal=false
Categories=Education;Science;Office;Development;
StartupNotify=true
EOF
  chmod +x "$DESKTOP_FILE"
  if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPS_DIR" 2>/dev/null || true
  fi
  success "Registered Linux .desktop launcher: $DESKTOP_FILE"

  if [[ -d "$HOME/Desktop" ]]; then
    cp "$DESKTOP_FILE" "$HOME/Desktop/idearegen.desktop"
    chmod +x "$HOME/Desktop/idearegen.desktop"
    success "Created Desktop shortcut: $HOME/Desktop/idearegen.desktop"
  fi

  INSTALLED_LAUNCH_CMD="nohup \"$EXEC_PATH\" >/dev/null 2>&1 &"
fi

# ─── 7. Verification Summary & Launch ──────────────────────────────────────────
header "7. Installation Complete"
echo "  Application:    $INSTALLED_APP_PATH"
echo "  Runtime .env:   $PERSISTENT_ENV_PATH"
echo "  Repo .env:      $REPO_ENV_PATH"
echo "  Data directory: $PERSISTENT_DIR"
echo ""

if prompt_yes_no "Would you like to launch IdeaReGen now?" "y"; then
  info "Launching IdeaReGen..."
  if [[ "$OS_TYPE" == "Darwin" ]]; then
    open "$INSTALLED_APP_PATH"
  else
    eval "$INSTALLED_LAUNCH_CMD"
  fi
  success "IdeaReGen launched!"
else
  echo "You can launch IdeaReGen anytime from your Applications / launcher, or via:"
  echo "  $INSTALLED_LAUNCH_CMD"
fi

