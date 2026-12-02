#!/usr/bin/env bash
set -euo pipefail

# ==============================================================================
# IdeaReGen - Ideate, Research, Generate
# Cross-Platform Installer for macOS & Linux (Bash 3.2+ Compatible)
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

# ─── Bash Version Compatibility Check (supports macOS default Bash 3.2+) ──────
check_bash_compatibility() {
  local major="${1:-${BASH_VERSINFO[0]:-0}}"
  local minor="${2:-${BASH_VERSINFO[1]:-0}}"
  if [[ -z "${BASH_VERSION:-}" ]] && [[ "${1:-}" == "" ]]; then
    error "This installer must be run with Bash 3.2 or newer (not sh/dash)."
    echo "  Run: bash ./install.sh" >&2
    return 1
  fi
  if [[ ! "$major" =~ ^[0-9]+$ || ! "$minor" =~ ^[0-9]+$ ]]; then
    error "Unable to determine Bash version."
    return 1
  fi
  if (( major < 3 || (major == 3 && minor < 2) )); then
    error "Bash ${major}.${minor} is unsupported; Bash 3.2 or newer is required."
    echo "  macOS: brew install bash" >&2
    echo "  Linux: install bash >= 3.2 via your distribution package manager" >&2
    return 1
  fi
  return 0
}

# ─── Cleanup Trap State ────────────────────────────────────────────────────────
DMG_MOUNTED_GLOBAL=""
TMP_ENV_GLOBAL=""
cleanup_on_exit() {
  if [[ -n "${TMP_ENV_GLOBAL:-}" && -f "$TMP_ENV_GLOBAL" ]]; then
    rm -f "$TMP_ENV_GLOBAL" || true
    TMP_ENV_GLOBAL=""
  fi
  if [[ -n "${DMG_MOUNTED_GLOBAL:-}" ]] && command -v hdiutil >/dev/null 2>&1; then
    hdiutil detach "$DMG_MOUNTED_GLOBAL" >/dev/null 2>&1 || true
    DMG_MOUNTED_GLOBAL=""
  fi
}
trap cleanup_on_exit EXIT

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

read_secret_with_existing() {
  local __var_name="$1"
  local __prompt="$2"
  local __existing="$3"
  local __suffix=""
  if [[ -n "$__existing" ]]; then
    __suffix=" [already set - Enter to keep, 'CLEAR' to remove]"
  fi
  local __entered=""
  read_secret_tty __entered "${__prompt}${__suffix}: "
  if [[ -z "$__entered" ]]; then
    printf -v "$__var_name" '%s' "$__existing"
  elif [[ "$__entered" == "CLEAR" ]]; then
    printf -v "$__var_name" '%s' ""
  else
    __entered="${__entered#"${__entered%%[![:space:]]*}"}"
    __entered="${__entered%"${__entered##*[![:space:]]}"}"
    printf -v "$__var_name" '%s' "$__entered"
  fi
}

prompt_default() {
  local __var_name="$1"
  local __label="$2"
  local __default="$3"
  local __input=""
  read_tty __input "$__label [${__default}]: "
  if [[ -z "$__input" ]]; then
    __input="$__default"
  else
    __input="${__input#"${__input%%[![:space:]]*}"}"
    __input="${__input%"${__input##*[![:space:]]}"}"
    [[ -z "$__input" ]] && __input="$__default"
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
  while true; do
    local __ans=""
    read_tty __ans "$__prompt $__suffix: "
    __ans="${__ans:-$__default}"
    case "$__ans" in
      [Yy]|[Yy][Ee][Ss]) return 0 ;;
      [Nn]|[Nn][Oo])     return 1 ;;
      *) warn "Please answer 'y' or 'n'." ;;
    esac
  done
}

is_repo_root() {
  local dir="$1"
  [[ -f "$dir/package.json" && -f "$dir/backend/requirements.txt" && -f "$dir/src-tauri/tauri.conf.json" ]]
}

check_clone_destination() {
  local target="$1"
  if [[ -z "$target" ]]; then
    echo "invalid_empty"
    return 0
  fi
  if [[ -f "$target" ]]; then
    echo "existing_file"
    return 0
  fi
  if [[ -d "$target" ]]; then
    if [[ -d "$target/.git" ]] && is_repo_root "$target"; then
      echo "existing_repo"
      return 0
    fi
    if [[ -n "$(ls -A "$target" 2>/dev/null || true)" ]]; then
      echo "non_empty_other"
      return 0
    fi
    echo "empty_dir"
    return 0
  fi
  echo "not_exists"
}

# ─── Validation Helpers ────────────────────────────────────────────────────────
is_valid_port() {
  local val="$1"
  [[ "$val" =~ ^[0-9]+$ ]] || return 1
  local num=$((10#$val))
  (( num >= 1 && num <= 65535 ))
}

is_valid_pos_int() {
  local val="$1"
  [[ "$val" =~ ^[0-9]+$ ]] || return 1
  local num=$((10#$val))
  (( num >= 1 ))
}

is_valid_http_url() {
  local val="$1"
  [[ -n "$val" ]] || return 1
  [[ ! "$val" =~ [[:space:]] ]] || return 1
  [[ "$val" =~ ^https?://[A-Za-z0-9.\-:]+(/.*)?$ ]]
}

is_valid_model_name() {
  local val="$1"
  [[ -n "$val" ]] || return 1
  [[ ! "$val" =~ [[:space:]] ]] || return 1
  [[ "$val" != your_* ]] || return 1
  return 0
}

is_valid_keep_alive() {
  local val="$1"
  [[ "$val" =~ ^(-1|0|[0-9]+[smhd]?)$ ]]
}

# Basic local format checks only (matches backend/app/agents/model_provider.py).
# Does NOT make network requests or guarantee remote API authentication.
is_valid_gemini_key_format() {
  local val="$1"
  [[ -n "$val" ]] || return 1
  [[ ! "$val" =~ [[:space:]] ]] || return 1
  [[ "$val" != your_* ]] || return 1
  (( ${#val} > 10 ))
}

is_valid_groq_key_format() {
  local val="$1"
  [[ -n "$val" ]] || return 1
  [[ ! "$val" =~ [[:space:]] ]] || return 1
  [[ "$val" != your_* ]] || return 1
  [[ "$val" == gsk_* ]] || return 1
  (( ${#val} > 10 ))
}

prompt_validated() {
  local __var_name="$1"
  local __label="$2"
  local __default="$3"
  local __validator="$4"
  local __errmsg="$5"
  local __val=""
  while true; do
    prompt_default __val "$__label" "$__default"
    if "$__validator" "$__val"; then
      printf -v "$__var_name" '%s' "$__val"
      return 0
    fi
    warn "$__errmsg"
  done
}

# ─── .env Parsing, Formatting, Backup & Validation (Bash 3.2 Compatible) ───────
to_lower_ascii() {
  printf '%s' "$1" | tr '[:upper:]' '[:lower:]'
}

format_env_line() {
  local key="$1"
  local val="$2"
  val="${val//$'\r'/}"
  val="${val//$'\n'/}"
  if [[ -z "$val" ]]; then
    printf '%s=\n' "$key"
    return 0
  fi
  if [[ "$val" =~ \$\{[A-Za-z0-9_]+\} ]]; then
    warn "Value for '$key' contains \${...} syntax, which python-dotenv may interpolate."
  fi
  if [[ "$val" =~ ^[[:space:]] || "$val" =~ [[:space:]]$ || "$val" =~ [[:space:]\#\"\'\$\\=] ]]; then
    local escaped="${val//\\/\\\\}"
    escaped="${escaped//\"/\\\"}"
    printf '%s="%s"\n' "$key" "$escaped"
  else
    printf '%s=%s\n' "$key" "$val"
  fi
}

PARSED_ENV_KEYS=()
PARSED_ENV_VALS=()

set_parsed_env() {
  local target_key="$1"
  local target_val="$2"
  local i=0
  local count=${#PARSED_ENV_KEYS[@]}
  while (( i < count )); do
    if [[ "${PARSED_ENV_KEYS[$i]}" == "$target_key" ]]; then
      PARSED_ENV_VALS[$i]="$target_val"
      return 0
    fi
    (( i += 1 ))
  done
  PARSED_ENV_KEYS+=("$target_key")
  PARSED_ENV_VALS+=("$target_val")
}

get_parsed_env() {
  local target_key="$1"
  local i=0
  local count=${#PARSED_ENV_KEYS[@]}
  while (( i < count )); do
    if [[ "${PARSED_ENV_KEYS[$i]}" == "$target_key" ]]; then
      printf '%s' "${PARSED_ENV_VALS[$i]}"
      return 0
    fi
    (( i += 1 ))
  done
  return 1
}

parse_env_file() {
  local file_path="$1"
  PARSED_ENV_KEYS=()
  PARSED_ENV_VALS=()
  [[ -f "$file_path" ]] || return 0

  while IFS= read -r raw_line || [[ -n "$raw_line" ]]; do
    raw_line="${raw_line%$'\r'}"
    local line="${raw_line#"${raw_line%%[![:space:]]*}"}"
    [[ -z "$line" || "$line" == \#* ]] && continue
    if [[ "$line" == export\ * ]]; then
      line="${line#export }"
      line="${line#"${line%%[![:space:]]*}"}"
    fi
    [[ "$line" == *=* ]] || continue
    local key="${line%%=*}"
    key="${key%"${key##*[![:space:]]}"}"
    [[ "$key" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || continue

    local raw_val="${line#*=}"
    local trimmed="${raw_val#"${raw_val%%[![:space:]]*}"}"
    trimmed="${trimmed%"${trimmed##*[![:space:]]}"}"
    local parsed="$trimmed"

    if [[ ${#trimmed} -ge 2 && "$trimmed" == \"*\" ]]; then
      local inner="${trimmed:1:${#trimmed}-2}"
      local out=""
      local i=0
      local len=${#inner}
      local esc=0
      while (( i < len )); do
        local ch="${inner:i:1}"
        if (( esc )); then
          case "$ch" in
            n) out+=$'\n' ;;
            r) out+=$'\r' ;;
            t) out+=$'\t' ;;
            *) out+="$ch" ;;
          esac
          esc=0
        elif [[ "$ch" == '\' ]]; then
          esc=1
        else
          out+="$ch"
        fi
        (( i += 1 ))
      done
      (( esc )) && out+='\'
      parsed="$out"
    elif [[ ${#trimmed} -ge 2 && "$trimmed" == \'*\' ]]; then
      parsed="${trimmed:1:${#trimmed}-2}"
    else
      if [[ "$trimmed" =~ ^(.*[^[:space:]])[[:space:]]+#.*$ ]]; then
        parsed="${BASH_REMATCH[1]}"
        parsed="${parsed%"${parsed##*[![:space:]]}"}"
      fi
    fi
    set_parsed_env "$key" "$parsed"
  done < "$file_path"
}

apply_parsed_env_vars() {
  local v=""
  if v="$(get_parsed_env "LLM_BACKEND" 2>/dev/null)" && [[ -n "$v" ]]; then
    LLM_BACKEND="$(to_lower_ascii "$v")"
  fi
  if v="$(get_parsed_env "OLLAMA_BASE_URL" 2>/dev/null)" && [[ -n "$v" ]]; then
    OLLAMA_BASE_URL="${v%/}"
  fi
  if v="$(get_parsed_env "LOCAL_TEXT_MODEL" 2>/dev/null)" && [[ -n "$v" ]]; then
    OLLAMA_CHAT_MODEL="$v"
  elif v="$(get_parsed_env "OLLAMA_CHAT_MODEL" 2>/dev/null)" && [[ -n "$v" ]]; then
    OLLAMA_CHAT_MODEL="$v"
  fi
  if v="$(get_parsed_env "LOCAL_VISION_MODEL" 2>/dev/null)" && [[ -n "$v" ]]; then
    OLLAMA_VISION_MODEL="$v"
  elif v="$(get_parsed_env "OLLAMA_VISION_MODEL" 2>/dev/null)" && [[ -n "$v" ]]; then
    OLLAMA_VISION_MODEL="$v"
  fi
  if v="$(get_parsed_env "OLLAMA_NUM_CTX" 2>/dev/null)" && [[ -n "$v" ]]; then OLLAMA_NUM_CTX="$v"; fi
  if v="$(get_parsed_env "OLLAMA_NUM_THREAD" 2>/dev/null)" && [[ -n "$v" ]]; then OLLAMA_NUM_THREAD="$v"; fi
  if v="$(get_parsed_env "OLLAMA_KEEP_ALIVE" 2>/dev/null)" && [[ -n "$v" ]]; then OLLAMA_KEEP_ALIVE="$v"; fi
  if v="$(get_parsed_env "GEMINI_API_KEY" 2>/dev/null)" && [[ -n "$v" ]]; then GEMINI_API_KEY="$v"; fi
  if v="$(get_parsed_env "GEMINI_CHAT_MODEL" 2>/dev/null)" && [[ -n "$v" ]]; then GEMINI_CHAT_MODEL="$v"; fi
  if v="$(get_parsed_env "GEMINI_VISION_MODEL" 2>/dev/null)" && [[ -n "$v" ]]; then GEMINI_VISION_MODEL="$v"; fi
  if v="$(get_parsed_env "GROQ_API_KEY" 2>/dev/null)" && [[ -n "$v" ]]; then GROQ_API_KEY="$v"; fi
  if v="$(get_parsed_env "GROQ_MODEL" 2>/dev/null)" && [[ -n "$v" ]]; then GROQ_MODEL="$v"; fi
  if v="$(get_parsed_env "SEMANTIC_SCHOLAR_API_KEY" 2>/dev/null)" && [[ -n "$v" ]]; then SEMANTIC_SCHOLAR_API_KEY="$v"; fi
  if v="$(get_parsed_env "HF_TOKEN" 2>/dev/null)" && [[ -n "$v" ]]; then HF_TOKEN="$v"; fi
  if v="$(get_parsed_env "BACKEND_HOST" 2>/dev/null)" && [[ -n "$v" ]]; then BACKEND_HOST="$v"; fi
  if v="$(get_parsed_env "BACKEND_PORT" 2>/dev/null)" && [[ -n "$v" ]]; then BACKEND_PORT="$v"; fi
  return 0
}

set_secure_env_perms() {
  local target_file="$1"
  if ! chmod 600 "$target_file"; then
    error "Failed to set restrictive permissions (600) on '$target_file'."
    return 1
  fi
  return 0
}

backup_env_file() {
  local src="$1"
  [[ -f "$src" ]] || return 0
  local bak="${src}.bak"
  if ! cp "$src" "$bak"; then
    error "Failed to create backup file '$bak'."
    return 1
  fi
  set_secure_env_perms "$bak" || return 1
  return 0
}

validate_env_config() {
  if [[ "$LLM_BACKEND" != "local" && "$LLM_BACKEND" != "cloud" ]]; then
    error "Invalid LLM_BACKEND '$LLM_BACKEND'. Must be 'local' or 'cloud'."
    return 1
  fi
  if ! is_valid_port "$BACKEND_PORT"; then
    error "Invalid BACKEND_PORT '$BACKEND_PORT'. Must be an integer between 1 and 65535."
    return 1
  fi
  if [[ "$LLM_BACKEND" == "local" ]]; then
    is_valid_http_url "$OLLAMA_BASE_URL" || { error "Invalid OLLAMA_BASE_URL '$OLLAMA_BASE_URL'."; return 1; }
    is_valid_model_name "$OLLAMA_CHAT_MODEL" || { error "Invalid OLLAMA_CHAT_MODEL."; return 1; }
    is_valid_model_name "$OLLAMA_VISION_MODEL" || { error "Invalid OLLAMA_VISION_MODEL."; return 1; }
    is_valid_pos_int "$OLLAMA_NUM_CTX" || { error "Invalid OLLAMA_NUM_CTX '$OLLAMA_NUM_CTX'."; return 1; }
    is_valid_pos_int "$OLLAMA_NUM_THREAD" || { error "Invalid OLLAMA_NUM_THREAD '$OLLAMA_NUM_THREAD'."; return 1; }
    is_valid_keep_alive "$OLLAMA_KEEP_ALIVE" || { error "Invalid OLLAMA_KEEP_ALIVE '$OLLAMA_KEEP_ALIVE'."; return 1; }
  else
    local has_g=0 has_q=0
    is_valid_gemini_key_format "$GEMINI_API_KEY" && has_g=1
    is_valid_groq_key_format "$GROQ_API_KEY" && has_q=1
    if (( has_g == 0 && has_q == 0 )); then
      error "Cloud mode requires at least one Gemini or Groq API key matching basic format rules."
      return 1
    fi
    if (( has_g == 1 )); then
      is_valid_model_name "$GEMINI_CHAT_MODEL" || { error "Invalid GEMINI_CHAT_MODEL."; return 1; }
      is_valid_model_name "$GEMINI_VISION_MODEL" || { error "Invalid GEMINI_VISION_MODEL."; return 1; }
    fi
    if (( has_q == 1 )); then
      is_valid_model_name "$GROQ_MODEL" || { error "Invalid GROQ_MODEL."; return 1; }
    fi
  fi
  return 0
}

is_venv_healthy() {
  local venv_dir="$1"
  local venv_py="$venv_dir/bin/python"
  [[ -f "$venv_dir/pyvenv.cfg" && -x "$venv_py" ]] || return 1
  "$venv_py" -c "import sys, encodings, ssl; raise SystemExit(0 if sys.version_info >= (3, 10) else 2)" >/dev/null 2>&1 || return 1
  "$venv_py" -m pip --version >/dev/null 2>&1 || return 1
}

read_tauri_conf_summary() {
  local python_bin="$1"
  local conf_path="$2"
  "$python_bin" - "$conf_path" <<'PYEOF'
import json, sys
with open(sys.argv[1], "r", encoding="utf-8") as f:
    conf = json.load(f)
bundle = conf.get("bundle") or {}
ext = bundle.get("externalBin") or []
print(conf.get("productName") or "IdeaReGen")
print(conf.get("version") or "0.1.0")
print("1" if bundle.get("active", True) else "0")
print("1" if "binaries/backend-sidecar" in ext else "0")
PYEOF
}

verify_macos_app_sidecar() {
  local app_dir="$1"
  local triple="${2:-}"
  local cand=""
  for cand in \
    "$app_dir/Contents/MacOS/backend-sidecar" \
    "$app_dir/Contents/Resources/binaries/backend-sidecar" \
    "$app_dir/Contents/Resources/backend-sidecar"; do
    if [[ -f "$cand" && -x "$cand" ]]; then
      local sz
      sz="$(wc -c < "$cand")"
      if (( sz > 1024 )); then
        printf '%s' "$cand"
        return 0
      fi
    fi
  done
  if [[ -n "$triple" ]]; then
    for cand in \
      "$app_dir/Contents/MacOS/backend-sidecar-$triple" \
      "$app_dir/Contents/Resources/binaries/backend-sidecar-$triple"; do
      if [[ -f "$cand" && -x "$cand" ]]; then
        local sz
        sz="$(wc -c < "$cand")"
        if (( sz > 1024 )); then
          printf '%s' "$cand"
          return 0
        fi
      fi
    done
  fi
  return 1
}

verify_linux_dir_sidecar() {
  local bin_dir="$1"
  local triple="${2:-}"
  local cand=""
  for cand in \
    "$bin_dir/backend-sidecar" \
    "$bin_dir/binaries/backend-sidecar"; do
    if [[ -f "$cand" && -x "$cand" ]]; then
      local sz
      sz="$(wc -c < "$cand")"
      if (( sz > 1024 )); then
        printf '%s' "$cand"
        return 0
      fi
    fi
  done
  if [[ -n "$triple" && -f "$bin_dir/backend-sidecar-$triple" && -x "$bin_dir/backend-sidecar-$triple" ]]; then
    local sz
    sz="$(wc -c < "$bin_dir/backend-sidecar-$triple")"
    if (( sz > 1024 )); then
      printf '%s' "$bin_dir/backend-sidecar-$triple"
      return 0
    fi
  fi
  return 1
}

escape_desktop_exec() {
  local p="$1"
  p="${p//\\/\\\\}"
  p="${p//\"/\\\"}"
  p="${p//\$/\\\$}"
  p="${p//\`/\\\`}"
  p="${p//%/%%}"
  printf '"%s"' "$p"
}

# ─── Main Installation Flow ────────────────────────────────────────────────────
main() {
  check_bash_compatibility || exit 1

  local OS_TYPE ARCH_TYPE
  OS_TYPE="$(uname -s)"
  ARCH_TYPE="$(uname -m)"

  if [[ "$OS_TYPE" != "Darwin" && "$OS_TYPE" != "Linux" ]]; then
    error "Unsupported OS '$OS_TYPE'. Use install.ps1 on Windows."
    exit 1
  fi

  echo -e "${BOLD}${CYAN}"
  echo "======================================================================"
  echo "  IdeaReGen - Ideate, Research, Generate (Installer)"
  echo "  Platform: $OS_TYPE ($ARCH_TYPE) | Bash $BASH_VERSION"
  echo "======================================================================"
  echo -e "${RESET}"

  # ─── 1. Prerequisite Verification (Fail-Fast before cloning) ─────────────────
  header "1. Checking Prerequisites"

  local DETECTED_REPO_DIR=""
  local SCRIPT_DIR=""
  if [[ -n "${BASH_SOURCE[0]:-}" ]]; then
    SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd || pwd)"
  else
    SCRIPT_DIR="$(pwd)"
  fi

  if is_repo_root "$(pwd)"; then
    DETECTED_REPO_DIR="$(pwd)"
  elif is_repo_root "$SCRIPT_DIR"; then
    DETECTED_REPO_DIR="$SCRIPT_DIR"
  fi

  local MISSING_CORE=0

  # Git (required if cloning from outside repository, e.g. curl ... | bash)
  if [[ -z "$DETECTED_REPO_DIR" ]]; then
    if ! command -v git >/dev/null 2>&1; then
      error "'git' is required to clone IdeaReGen."
      if [[ "$OS_TYPE" == "Darwin" ]]; then
        echo "  Install via Xcode CLT / Homebrew: xcode-select --install (or brew install git)"
      else
        echo "  Install via package manager, e.g.: sudo apt-get install -y git"
      fi
      MISSING_CORE=1
    else
      success "Git ($(git --version))"
    fi
  fi

  # Python >= 3.10
  local PYTHON_BIN=""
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
    local PY_VER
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
    local NODE_VER NODE_MAJOR NPM_VER
    NODE_VER="$(node -v)"
    NODE_MAJOR="$(echo "$NODE_VER" | sed -E 's/^v([0-9]+).*/\1/')"
    if [[ ! "$NODE_MAJOR" =~ ^[0-9]+$ ]] || (( NODE_MAJOR < 18 )); then
      error "Node.js $NODE_VER is too old; v18.0.0+ is required."
      MISSING_CORE=1
    else
      NPM_VER="$(npm -v)"
      success "Node.js $NODE_VER & npm $NPM_VER"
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

  # OS-specific Tauri v2 build dependencies
  if [[ "$OS_TYPE" == "Darwin" ]]; then
    if ! xcode-select -p >/dev/null 2>&1; then
      error "Xcode Command Line Tools are required on macOS."
      echo "  Run: xcode-select --install"
      MISSING_CORE=1
    else
      success "Xcode Command Line Tools"
    fi
  else
    local LINUX_DEPS_MISSING=0
    if ! command -v cc >/dev/null 2>&1 && ! command -v gcc >/dev/null 2>&1; then
      warn "C compiler (gcc/cc) not found."
      LINUX_DEPS_MISSING=1
    fi
    if ! command -v pkg-config >/dev/null 2>&1; then
      warn "pkg-config not found."
      LINUX_DEPS_MISSING=1
    else
      # Tauri v2 strictly requires WebKitGTK 4.1 (4.0 is Tauri v1 only)
      for lib in webkit2gtk-4.1 javascriptcoregtk-4.1 libsoup-3.0 gtk+-3.0 openssl librsvg-2.0; do
        if ! pkg-config --exists "$lib" 2>/dev/null; then
          warn "Missing pkg-config development library: $lib"
          LINUX_DEPS_MISSING=1
        fi
      done
    fi
    for tool in curl wget file patchelf; do
      if ! command -v "$tool" >/dev/null 2>&1; then
        warn "Required Linux packaging/build utility '$tool' not found."
        LINUX_DEPS_MISSING=1
      fi
    done

    if [[ "$LINUX_DEPS_MISSING" -eq 1 ]]; then
      error "Required Tauri v2 Linux system dependencies are missing."
      echo "  Install them for your Linux distribution:"
      echo "    Ubuntu/Debian: sudo apt-get update && sudo apt-get install -y libwebkit2gtk-4.1-dev build-essential curl wget file libxdo-dev libssl-dev libayatana-appindicator3-dev librsvg2-dev patchelf xdg-utils"
      echo "    Fedora/RHEL:   sudo dnf install -y webkit2gtk4.1-devel openssl-devel curl wget file libappindicator-gtk3-devel librsvg2-devel patchelf xdg-utils @development-tools"
      echo "    openSUSE:      sudo zypper install -y webkit2gtk3-soup2-devel libopenssl-devel curl wget file librsvg-devel patchelf xdg-utils -t pattern devel_basis"
      echo "    Arch Linux:    sudo pacman -S --needed webkit2gtk-4.1 base-devel curl wget file openssl appmenu-gtk-module libappindicator-gtk3 librsvg patchelf xdg-utils"
      MISSING_CORE=1
    else
      success "Linux Tauri v2 build libraries (webkit2gtk-4.1, gtk+-3.0, openssl, librsvg, patchelf)"
    fi

    if ! command -v xdg-open >/dev/null 2>&1; then
      warn "'xdg-open' not found (recommended for tauri-plugin-opener external link support; install xdg-utils)."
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

  local HAS_OLLAMA=0
  if command -v ollama >/dev/null 2>&1; then
    HAS_OLLAMA=1
    success "Ollama CLI found ($(ollama --version 2>/dev/null || echo 'installed'))"
  else
    warn "Ollama CLI not found (only needed if you choose 'local' offline LLM mode)."
    echo -e "  ${DIM}Install from https://ollama.com${RESET}"
  fi

  # ─── 2. Locate or Clone Repository ───────────────────────────────────────────
  header "2. Locating IdeaReGen Repository"

  local REPO_DIR="$DETECTED_REPO_DIR"
  if [[ -z "$REPO_DIR" ]]; then
    info "Not currently inside an IdeaReGen repository clone."
    local local_default_dir="$PWD/IdeaReGen"
    local CLONE_DIR=""
    while true; do
      prompt_default CLONE_DIR "Enter directory to clone IdeaReGen into" "$local_default_dir"
      CLONE_DIR="${CLONE_DIR/#\~/$HOME}"
      local dest_state
      dest_state="$(check_clone_destination "$CLONE_DIR")"
      case "$dest_state" in
        existing_repo)
          info "Found existing IdeaReGen clone at $CLONE_DIR"
          REPO_DIR="$CLONE_DIR"
          break
          ;;
        existing_file)
          warn "Destination '$CLONE_DIR' is an existing file, not a directory. Choose a different path."
          ;;
        non_empty_other)
          warn "Directory '$CLONE_DIR' already exists and is not empty (and is not an IdeaReGen repository). Choose an empty or new directory."
          ;;
        invalid_empty)
          warn "Clone destination cannot be empty."
          ;;
        empty_dir|not_exists)
          info "Cloning $REPO_URL into $CLONE_DIR..."
          git clone "$REPO_URL" "$CLONE_DIR"
          if ! is_repo_root "$CLONE_DIR"; then
            error "Cloned repository at '$CLONE_DIR' is missing expected IdeaReGen files."
            exit 1
          fi
          REPO_DIR="$CLONE_DIR"
          break
          ;;
      esac
    done
  fi

  cd "$REPO_DIR"
  success "Using repository at: $REPO_DIR"

  # Read Tauri configuration directly from src-tauri/tauri.conf.json
  local TAURI_PRODUCT_NAME="IdeaReGen"
  local TAURI_VERSION="0.1.0"
  local TAURI_BUNDLE_ACTIVE="1"
  local REQUIRES_SIDECAR="1"
  local tauri_summary_lines=()
  local conf_line=""
  while IFS= read -r conf_line; do
    tauri_summary_lines+=("$conf_line")
  done < <(read_tauri_conf_summary "$PYTHON_BIN" "$REPO_DIR/src-tauri/tauri.conf.json")
  if (( ${#tauri_summary_lines[@]} >= 4 )); then
    TAURI_PRODUCT_NAME="${tauri_summary_lines[0]}"
    TAURI_VERSION="${tauri_summary_lines[1]}"
    TAURI_BUNDLE_ACTIVE="${tauri_summary_lines[2]}"
    REQUIRES_SIDECAR="${tauri_summary_lines[3]}"
  fi
  if [[ "$TAURI_BUNDLE_ACTIVE" != "1" ]]; then
    error "Tauri bundling is disabled (bundle.active = false) in src-tauri/tauri.conf.json."
    exit 1
  fi
  APP_NAME="$TAURI_PRODUCT_NAME"

  # ─── 3. Interactive .env Configuration Wizard ────────────────────────────────
  header "3. Configuring Environment Variables (.env)"

  local REPO_ENV_PATH="$REPO_DIR/backend/.env"
  # Matches backend/app/core/config.py _resolve_persistent_root()
  local PERSISTENT_DIR
  if [[ "$OS_TYPE" == "Darwin" ]]; then
    PERSISTENT_DIR="$HOME/Library/Application Support/IdeaReGen"
  else
    PERSISTENT_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/idearegen"
  fi
  local PERSISTENT_ENV_PATH="$PERSISTENT_DIR/.env"

  mkdir -p "$PERSISTENT_DIR"
  if ! chmod 700 "$PERSISTENT_DIR"; then
    error "Failed to set directory permissions (700) on '$PERSISTENT_DIR'."
    exit 1
  fi

  # Defaults matching backend/app/core/config.py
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

  if [[ -f "$PERSISTENT_ENV_PATH" ]]; then
    parse_env_file "$PERSISTENT_ENV_PATH"
    apply_parsed_env_vars
  elif [[ -f "$REPO_ENV_PATH" ]]; then
    parse_env_file "$REPO_ENV_PATH"
    apply_parsed_env_vars
  fi

  local CONFIGURE_ENV=1
  if [[ -f "$REPO_ENV_PATH" || -f "$PERSISTENT_ENV_PATH" ]]; then
    info "Existing configuration detected:"
    [[ -f "$REPO_ENV_PATH" ]] && echo "  - $REPO_ENV_PATH"
    [[ -f "$PERSISTENT_ENV_PATH" ]] && echo "  - $PERSISTENT_ENV_PATH"
    if ! prompt_yes_no "Do you want to reconfigure and overwrite .env?" "n"; then
      CONFIGURE_ENV=0
      if [[ -f "$REPO_ENV_PATH" && ! -f "$PERSISTENT_ENV_PATH" ]]; then
        cp "$REPO_ENV_PATH" "$PERSISTENT_ENV_PATH"
        set_secure_env_perms "$REPO_ENV_PATH" || exit 1
        set_secure_env_perms "$PERSISTENT_ENV_PATH" || exit 1
        success "Synced $REPO_ENV_PATH -> $PERSISTENT_ENV_PATH"
      elif [[ -f "$PERSISTENT_ENV_PATH" && ! -f "$REPO_ENV_PATH" ]]; then
        cp "$PERSISTENT_ENV_PATH" "$REPO_ENV_PATH"
        set_secure_env_perms "$REPO_ENV_PATH" || exit 1
        set_secure_env_perms "$PERSISTENT_ENV_PATH" || exit 1
        success "Synced $PERSISTENT_ENV_PATH -> $REPO_ENV_PATH"
      elif ! cmp -s "$REPO_ENV_PATH" "$PERSISTENT_ENV_PATH"; then
        warn "Existing .env files differ between repo and persistent app directory."
        echo "  1) Keep both files untouched (use persistent .env for runtime)"
        echo "  2) Sync persistent .env -> backend/.env (creates secured backup)"
        echo "  3) Sync backend/.env -> persistent .env (creates secured backup)"
        echo "  4) Reconfigure .env interactively now"
        while true; do
          local sync_choice=""
          read_tty sync_choice "Select option [1-4, default 1]: "
          sync_choice="${sync_choice:-1}"
          case "$sync_choice" in
            1)
              set_secure_env_perms "$REPO_ENV_PATH" || exit 1
              set_secure_env_perms "$PERSISTENT_ENV_PATH" || exit 1
              success "Kept both existing .env files untouched."
              break
              ;;
            2)
              backup_env_file "$REPO_ENV_PATH" || exit 1
              cp "$PERSISTENT_ENV_PATH" "$REPO_ENV_PATH"
              set_secure_env_perms "$REPO_ENV_PATH" || exit 1
              set_secure_env_perms "$PERSISTENT_ENV_PATH" || exit 1
              success "Synced persistent .env -> backend/.env (secured backup: ${REPO_ENV_PATH}.bak)"
              break
              ;;
            3)
              backup_env_file "$PERSISTENT_ENV_PATH" || exit 1
              cp "$REPO_ENV_PATH" "$PERSISTENT_ENV_PATH"
              set_secure_env_perms "$REPO_ENV_PATH" || exit 1
              set_secure_env_perms "$PERSISTENT_ENV_PATH" || exit 1
              parse_env_file "$PERSISTENT_ENV_PATH"
              apply_parsed_env_vars
              success "Synced backend/.env -> persistent .env (secured backup: ${PERSISTENT_ENV_PATH}.bak)"
              break
              ;;
            4)
              CONFIGURE_ENV=1
              break
              ;;
            *)
              warn "Please choose 1, 2, 3, or 4."
              ;;
          esac
        done
      else
        set_secure_env_perms "$REPO_ENV_PATH" || exit 1
        set_secure_env_perms "$PERSISTENT_ENV_PATH" || exit 1
        success "Keeping existing .env configuration (LLM_BACKEND=$LLM_BACKEND)."
      fi

      # Validate effective persistent .env configuration even when preserved
      if [[ "$CONFIGURE_ENV" -eq 0 ]]; then
        parse_env_file "$PERSISTENT_ENV_PATH"
        apply_parsed_env_vars
        if validate_env_config; then
          success "Validated preserved .env configuration ($PERSISTENT_ENV_PATH)"
        else
          warn "Preserved configuration at '$PERSISTENT_ENV_PATH' failed validation."
          if prompt_yes_no "Reconfigure .env interactively now?" "y"; then
            CONFIGURE_ENV=1
          else
            error "Cannot proceed with invalid .env configuration at '$PERSISTENT_ENV_PATH'."
            exit 1
          fi
        fi
      fi
    fi
  fi

  if [[ "$CONFIGURE_ENV" -eq 1 ]]; then
    echo ""
    echo "Choose your primary LLM inference mode:"
    echo "  1) local  - 100% offline & private via Ollama (recommended for privacy)"
    echo "  2) cloud  - Google Gemini / Groq APIs (fastest, requires API key)"
    local default_mode_num="1"
    [[ "$LLM_BACKEND" == "cloud" ]] && default_mode_num="2"
    local MODE_CHOICE=""
    while true; do
      read_tty MODE_CHOICE "Select mode [1 or 2, default $default_mode_num]: "
      MODE_CHOICE="${MODE_CHOICE:-$default_mode_num}"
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

    local CONFIGURE_CLOUD=0
    if [[ "$LLM_BACKEND" == "local" ]]; then
      echo ""
      info "Configure Local Ollama settings (press Enter for defaults):"
      prompt_validated OLLAMA_BASE_URL     "  Ollama Base URL"                  "$OLLAMA_BASE_URL"     is_valid_http_url   "Please enter a valid http:// or https:// URL without spaces."
      OLLAMA_BASE_URL="${OLLAMA_BASE_URL%/}"
      prompt_validated OLLAMA_CHAT_MODEL   "  Local Chat/Text Model"            "$OLLAMA_CHAT_MODEL"   is_valid_model_name "Model name cannot be empty, contain spaces, or start with 'your_'."
      prompt_validated OLLAMA_VISION_MODEL "  Local Vision Model"               "$OLLAMA_VISION_MODEL" is_valid_model_name "Vision model name cannot be empty, contain spaces, or start with 'your_'."
      prompt_validated OLLAMA_NUM_CTX      "  Context Window (num_ctx)"         "$OLLAMA_NUM_CTX"      is_valid_pos_int    "Context window must be a positive integer."
      prompt_validated OLLAMA_NUM_THREAD   "  CPU Threads (num_thread)"         "$OLLAMA_NUM_THREAD"   is_valid_pos_int    "CPU threads must be a positive integer."
      prompt_validated OLLAMA_KEEP_ALIVE   "  Keep-Alive Window (e.g. 60s, 5m)" "$OLLAMA_KEEP_ALIVE"   is_valid_keep_alive "Enter a valid keep-alive duration (e.g. 60s, 5m, 1h, 0, or -1)."

      if prompt_yes_no "Also configure optional Cloud API fallback keys (Gemini/Groq)?" "n"; then
        CONFIGURE_CLOUD=1
      fi
    else
      CONFIGURE_CLOUD=1
    fi

    if [[ "$CONFIGURE_CLOUD" -eq 1 ]]; then
      echo ""
      info "Configure Cloud API credentials (input is masked; checks basic local key format only, not live API auth):"
      while true; do
        while true; do
          read_secret_with_existing GEMINI_API_KEY "  Google Gemini API Key (https://aistudio.google.com/app/apikey)" "$GEMINI_API_KEY"
          if [[ -z "$GEMINI_API_KEY" ]]; then
            break
          fi
          if ! is_valid_gemini_key_format "$GEMINI_API_KEY"; then
            warn "Gemini API key failed basic format check (must be >10 characters, no spaces, and not a placeholder)."
            GEMINI_API_KEY=""
            continue
          fi
          prompt_validated GEMINI_CHAT_MODEL   "  Gemini Chat Model"   "$GEMINI_CHAT_MODEL"   is_valid_model_name "Gemini chat model cannot be empty, contain spaces, or start with 'your_'."
          prompt_validated GEMINI_VISION_MODEL "  Gemini Vision Model" "$GEMINI_VISION_MODEL" is_valid_model_name "Gemini vision model cannot be empty, contain spaces, or start with 'your_'."
          break
        done

        while true; do
          read_secret_with_existing GROQ_API_KEY "  Groq API Key (optional fallback, https://console.groq.com/keys)" "$GROQ_API_KEY"
          if [[ -z "$GROQ_API_KEY" ]]; then
            break
          fi
          if ! is_valid_groq_key_format "$GROQ_API_KEY"; then
            warn "Groq API key failed basic format check (must start with 'gsk_', >10 chars, and contain no spaces)."
            GROQ_API_KEY=""
            continue
          fi
          prompt_validated GROQ_MODEL "  Groq Model" "$GROQ_MODEL" is_valid_model_name "Groq model cannot be empty, contain spaces, or start with 'your_'."
          break
        done

        local has_gemini=0 has_groq=0
        is_valid_gemini_key_format "$GEMINI_API_KEY" && has_gemini=1
        is_valid_groq_key_format "$GROQ_API_KEY" && has_groq=1
        if [[ "$LLM_BACKEND" == "cloud" && "$has_gemini" -eq 0 && "$has_groq" -eq 0 ]]; then
          warn "Cloud mode requires at least one Gemini or Groq API key matching basic format checks."
          if prompt_yes_no "Switch primary mode to 'local' (Ollama) instead?" "n"; then
            LLM_BACKEND="local"
            info "Switched LLM_BACKEND to 'local'. Configuring Ollama settings:"
            prompt_validated OLLAMA_BASE_URL     "  Ollama Base URL"                  "$OLLAMA_BASE_URL"     is_valid_http_url   "Please enter a valid http:// or https:// URL without spaces."
            OLLAMA_BASE_URL="${OLLAMA_BASE_URL%/}"
            prompt_validated OLLAMA_CHAT_MODEL   "  Local Chat/Text Model"            "$OLLAMA_CHAT_MODEL"   is_valid_model_name "Model name cannot be empty, contain spaces, or start with 'your_'."
            prompt_validated OLLAMA_VISION_MODEL "  Local Vision Model"               "$OLLAMA_VISION_MODEL" is_valid_model_name "Vision model name cannot be empty, contain spaces, or start with 'your_'."
            prompt_validated OLLAMA_NUM_CTX      "  Context Window (num_ctx)"         "$OLLAMA_NUM_CTX"      is_valid_pos_int    "Context window must be a positive integer."
            prompt_validated OLLAMA_NUM_THREAD   "  CPU Threads (num_thread)"         "$OLLAMA_NUM_THREAD"   is_valid_pos_int    "CPU threads must be a positive integer."
            prompt_validated OLLAMA_KEEP_ALIVE   "  Keep-Alive Window (e.g. 60s, 5m)" "$OLLAMA_KEEP_ALIVE"   is_valid_keep_alive "Enter a valid keep-alive duration (e.g. 60s, 5m, 1h, 0, or -1)."
            break
          fi
          continue
        fi
        break
      done
    fi

    echo ""
    info "Optional research & model-hub tokens (press Enter to skip/keep):"
    read_secret_with_existing SEMANTIC_SCHOLAR_API_KEY "  Semantic Scholar API Key (optional)" "$SEMANTIC_SCHOLAR_API_KEY"
    read_secret_with_existing HF_TOKEN                 "  HuggingFace Token (optional)"          "$HF_TOKEN"

    echo ""
    prompt_validated BACKEND_PORT "Backend API Port (1-65535)" "$BACKEND_PORT" is_valid_port "Backend port must be an integer between 1 and 65535."

    validate_env_config || exit 1

    # Create secured backups before overwriting
    backup_env_file "$REPO_ENV_PATH" || exit 1
    backup_env_file "$PERSISTENT_ENV_PATH" || exit 1

    # Write safely (UTF-8 without BOM) with restrictive permissions
    local TMP_ENV
    TMP_ENV="$(mktemp)"
    TMP_ENV_GLOBAL="$TMP_ENV"
    set_secure_env_perms "$TMP_ENV" || exit 1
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
    TMP_ENV_GLOBAL=""
    set_secure_env_perms "$REPO_ENV_PATH" || exit 1
    set_secure_env_perms "$PERSISTENT_ENV_PATH" || exit 1

    success "Wrote secure .env (UTF-8 no BOM, mode 600) to:"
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

  # ─── 4. Python Virtual Environment & Backend Sidecar Build ───────────────────
  header "4. Setting Up Python Environment & Building Backend Sidecar"

  local VENV_DIR="$REPO_DIR/backend/venv"
  local VENV_PY="$VENV_DIR/bin/python"
  if [[ -d "$VENV_DIR" ]]; then
    if ! is_venv_healthy "$VENV_DIR"; then
      warn "Existing virtual environment at '$VENV_DIR' is incomplete, corrupted, or uses Python < 3.10. Recreating..."
      rm -rf "$VENV_DIR"
    else
      success "Verified existing Python 3.10+ virtual environment at backend/venv"
    fi
  fi

  if [[ ! -x "$VENV_PY" ]]; then
    info "Creating Python virtual environment at backend/venv..."
    "$PYTHON_BIN" -m venv "$VENV_DIR"
    if ! is_venv_healthy "$VENV_DIR"; then
      error "Created virtual environment at '$VENV_DIR' failed Python 3.10+ / pip health verification."
      exit 1
    fi
  fi

  info "Installing backend Python dependencies (this may take a few minutes)..."
  "$VENV_PY" -m pip install --upgrade pip
  "$VENV_PY" -m pip install -r "$REPO_DIR/backend/requirements.txt"
  "$VENV_PY" -m pip install pyinstaller
  "$VENV_PY" -c "import PyInstaller, fastapi, uvicorn"

  local TRIPLE
  TRIPLE="$(rustc -vV | awk '/^host:/ {print $2}')"
  if [[ -z "$TRIPLE" ]]; then
    error "Could not parse Rust host target triple from 'rustc -vV'."
    exit 1
  fi

  local SIDECAR_DIR="$REPO_DIR/src-tauri/binaries"
  mkdir -p "$SIDECAR_DIR"
  local SIDECAR_PATH="$SIDECAR_DIR/backend-sidecar-$TRIPLE"
  rm -f "$SIDECAR_PATH"

  info "Packaging FastAPI backend sidecar with PyInstaller ($TRIPLE)..."
  "$VENV_PY" "$REPO_DIR/backend/build_backend.py"

  if [[ ! -f "$SIDECAR_PATH" ]]; then
    error "Expected backend sidecar binary not found at $SIDECAR_PATH"
    exit 1
  fi
  local SIDECAR_SIZE
  SIDECAR_SIZE="$(wc -c < "$SIDECAR_PATH")"
  if (( SIDECAR_SIZE <= 1024 )); then
    error "Backend sidecar binary at '$SIDECAR_PATH' is unexpectedly small (${SIDECAR_SIZE} bytes)."
    exit 1
  fi
  chmod +x "$SIDECAR_PATH"
  success "Backend sidecar built: $SIDECAR_PATH"

  # ─── 5. Frontend & Tauri Desktop Application Build ───────────────────────────
  header "5. Building Frontend & Tauri Desktop Bundle"

  info "Installing Node.js dependencies..."
  if [[ -f "$REPO_DIR/package-lock.json" ]]; then
    if ! npm ci; then
      error "npm ci failed. Resolve package-lock.json synchronization issues or corrupted node_modules before retrying."
      exit 1
    fi
  else
    npm install
  fi

  info "Type-checking and building frontend..."
  npm run build
  if [[ ! -f "$REPO_DIR/dist/index.html" ]]; then
    error "Frontend build completed but 'dist/index.html' was not generated."
    exit 1
  fi

  # Clean stale bundle installer outputs before building so only current artifacts are eligible
  local BUNDLE_ROOT="$REPO_DIR/src-tauri/target/release/bundle"
  local subdir=""
  for subdir in deb rpm appimage macos dmg; do
    rm -rf "${BUNDLE_ROOT:?}/$subdir"
  done
  rm -f "$REPO_DIR/src-tauri/target/release/idearegen" "$REPO_DIR/src-tauri/target/release/IdeaReGen"

  info "Compiling Tauri v2 desktop bundle (this may take several minutes on first build)..."
  npm run tauri build
  success "Tauri desktop build completed."

  # ─── 6. OS Installation & Native OS Shortcuts ─────────────────────────────────
  header "6. Installing IdeaReGen & Registering Native Shortcuts"

  local INSTALLED_APP_PATH=""
  local EXEC_PATH=""

  if [[ "$OS_TYPE" == "Darwin" ]]; then
    local MAC_APP_SRC="$BUNDLE_ROOT/macos/${APP_NAME}.app"
    local DMG_MOUNTED=""

    if [[ ! -d "$MAC_APP_SRC" ]]; then
      local DMG_FILE=""
      DMG_FILE="$(find "$BUNDLE_ROOT/dmg" -maxdepth 1 -name '*.dmg' 2>/dev/null | head -n 1 || true)"
      if [[ -n "$DMG_FILE" ]]; then
        info "Mounting $DMG_FILE..."
        local ATTACH_OUT=""
        if ! ATTACH_OUT="$(hdiutil attach -nobrowse -readonly "$DMG_FILE")"; then
          error "Failed to mount DMG: $DMG_FILE"
          exit 1
        fi
        DMG_MOUNTED="$(printf '%s\n' "$ATTACH_OUT" | awk -F'\t' '/\/Volumes\// {print $NF; exit}')"
        DMG_MOUNTED_GLOBAL="$DMG_MOUNTED"
        if [[ -n "$DMG_MOUNTED" && -d "$DMG_MOUNTED/${APP_NAME}.app" ]]; then
          MAC_APP_SRC="$DMG_MOUNTED/${APP_NAME}.app"
        fi
      fi
    fi

    if [[ ! -d "$MAC_APP_SRC" ]]; then
      error "Built ${APP_NAME}.app not found under $BUNDLE_ROOT/"
      exit 1
    fi

    local TARGET_APPS_DIR="$HOME/Applications"
    mkdir -p "$TARGET_APPS_DIR"
    INSTALLED_APP_PATH="$TARGET_APPS_DIR/${APP_NAME}.app"
    local STAGING_APP="${INSTALLED_APP_PATH}.new"
    local BACKUP_APP="${INSTALLED_APP_PATH}.bak"

    rm -rf "$STAGING_APP" "$BACKUP_APP"
    if command -v ditto >/dev/null 2>&1; then
      ditto "$MAC_APP_SRC" "$STAGING_APP"
    else
      cp -R "$MAC_APP_SRC" "$STAGING_APP"
    fi

    if [[ -n "$DMG_MOUNTED" ]]; then
      hdiutil detach "$DMG_MOUNTED" >/dev/null 2>&1 || true
      DMG_MOUNTED_GLOBAL=""
    fi

    # Verify staged .app executable and required sidecar before replacing existing installation
    local CF_EXEC=""
    if [[ -f "$STAGING_APP/Contents/Info.plist" ]] && command -v /usr/libexec/PlistBuddy >/dev/null 2>&1; then
      CF_EXEC="$(/usr/libexec/PlistBuddy -c "Print :CFBundleExecutable" "$STAGING_APP/Contents/Info.plist" 2>/dev/null || true)"
    fi
    local STAGED_BIN=""
    if [[ -n "$CF_EXEC" && -x "$STAGING_APP/Contents/MacOS/$CF_EXEC" ]]; then
      STAGED_BIN="$STAGING_APP/Contents/MacOS/$CF_EXEC"
    elif [[ -x "$STAGING_APP/Contents/MacOS/${APP_NAME}" ]]; then
      STAGED_BIN="$STAGING_APP/Contents/MacOS/${APP_NAME}"
    elif [[ -x "$STAGING_APP/Contents/MacOS/idearegen" ]]; then
      STAGED_BIN="$STAGING_APP/Contents/MacOS/idearegen"
    fi

    if [[ -z "$STAGED_BIN" || ! -x "$STAGED_BIN" ]]; then
      rm -rf "$STAGING_APP"
      error "Staged macOS .app bundle is missing a valid executable inside Contents/MacOS/."
      exit 1
    fi

    if [[ "$REQUIRES_SIDECAR" == "1" ]]; then
      local STAGED_SIDECAR=""
      if ! STAGED_SIDECAR="$(verify_macos_app_sidecar "$STAGING_APP" "$TRIPLE")"; then
        rm -rf "$STAGING_APP"
        error "tauri.conf.json requires externalBin 'binaries/backend-sidecar', but no valid sidecar executable was found inside ${APP_NAME}.app (checked Contents/MacOS/ and Contents/Resources/)."
        exit 1
      fi
      success "Verified bundled macOS sidecar: $STAGED_SIDECAR"
    fi

    # Atomic swap preserving previous app until new one is confirmed
    if [[ -d "$INSTALLED_APP_PATH" ]]; then
      mv "$INSTALLED_APP_PATH" "$BACKUP_APP"
    fi
    if ! mv "$STAGING_APP" "$INSTALLED_APP_PATH"; then
      if [[ -d "$BACKUP_APP" ]]; then
        mv "$BACKUP_APP" "$INSTALLED_APP_PATH" || true
      fi
      error "Failed to move staged ${APP_NAME}.app into $TARGET_APPS_DIR"
      exit 1
    fi
    rm -rf "$BACKUP_APP"

    if xattr -p com.apple.quarantine "$INSTALLED_APP_PATH" >/dev/null 2>&1; then
      info "Clearing com.apple.quarantine attribute from locally compiled ${APP_NAME}.app..."
      xattr -dr com.apple.quarantine "$INSTALLED_APP_PATH" || warn "Could not clear quarantine attribute on $INSTALLED_APP_PATH"
    fi

    success "Installed native macOS .app bundle: $INSTALLED_APP_PATH"
  else
    local DEB_FILE="" RPM_FILE="" APPIMAGE_FILE="" BIN_FILE=""
    DEB_FILE="$(find "$BUNDLE_ROOT/deb" -maxdepth 1 -name '*.deb' -size +1024c 2>/dev/null | head -n 1 || true)"
    RPM_FILE="$(find "$BUNDLE_ROOT/rpm" -maxdepth 1 -name '*.rpm' -size +1024c 2>/dev/null | head -n 1 || true)"
    APPIMAGE_FILE="$(find "$BUNDLE_ROOT/appimage" -maxdepth 1 -name '*.AppImage' -size +1024c 2>/dev/null | head -n 1 || true)"

    local PACKAGE_INSTALLED=0

    # 1. Debian/Ubuntu (.deb)
    if [[ -n "$DEB_FILE" ]] && command -v dpkg >/dev/null 2>&1 && command -v apt-get >/dev/null 2>&1; then
      info "Installing Debian package: $DEB_FILE"
      if sudo dpkg -i "$DEB_FILE"; then
        PACKAGE_INSTALLED=1
      else
        info "Resolving Debian package dependencies via apt-get..."
        if sudo apt-get install -f -y && sudo dpkg -i "$DEB_FILE"; then
          PACKAGE_INSTALLED=1
        else
          warn ".deb installation failed; checking rootless fallback (.AppImage / binary)."
        fi
      fi
      if [[ "$PACKAGE_INSTALLED" -eq 1 ]]; then
        EXEC_PATH="$(command -v idearegen || command -v IdeaReGen || echo '/usr/bin/idearegen')"
        if [[ ! -x "$EXEC_PATH" ]]; then
          warn "Debian package reported success, but executable was not found at '$EXEC_PATH'."
          PACKAGE_INSTALLED=0
          EXEC_PATH=""
        else
          if [[ "$REQUIRES_SIDECAR" == "1" ]]; then
            local PKG_SIDECAR=""
            if ! PKG_SIDECAR="$(verify_linux_dir_sidecar "$(dirname "$EXEC_PATH")" "$TRIPLE")"; then
              error "tauri.conf.json requires externalBin 'binaries/backend-sidecar', but no valid sidecar executable was found next to '$EXEC_PATH'."
              exit 1
            fi
            success "Verified packaged sidecar: $PKG_SIDECAR"
          fi
          INSTALLED_APP_PATH="$EXEC_PATH"
          success "Installed .deb package ($EXEC_PATH)"
        fi
      fi
    fi

    # 2. Fedora/RHEL/openSUSE (.rpm)
    if [[ -z "$EXEC_PATH" && -n "$RPM_FILE" ]]; then
      if command -v dnf >/dev/null 2>&1; then
        info "Installing RPM package via dnf: $RPM_FILE"
        if sudo dnf install -y "$RPM_FILE"; then
          PACKAGE_INSTALLED=1
        else
          warn "dnf RPM installation failed; checking rootless fallback."
        fi
      elif command -v zypper >/dev/null 2>&1; then
        info "Installing RPM package via zypper: $RPM_FILE"
        if sudo zypper --non-interactive install --allow-unsigned-rpm "$RPM_FILE"; then
          PACKAGE_INSTALLED=1
        else
          warn "zypper RPM installation failed; checking rootless fallback."
        fi
      elif command -v rpm >/dev/null 2>&1; then
        info "Installing RPM package via rpm: $RPM_FILE"
        if sudo rpm -Uvh --replacepkgs "$RPM_FILE"; then
          PACKAGE_INSTALLED=1
        else
          warn "rpm installation failed; checking rootless fallback."
        fi
      fi
      if [[ "$PACKAGE_INSTALLED" -eq 1 ]]; then
        EXEC_PATH="$(command -v idearegen || command -v IdeaReGen || echo '/usr/bin/idearegen')"
        if [[ ! -x "$EXEC_PATH" ]]; then
          warn "RPM package reported success, but executable was not found at '$EXEC_PATH'."
          PACKAGE_INSTALLED=0
          EXEC_PATH=""
        else
          if [[ "$REQUIRES_SIDECAR" == "1" ]]; then
            local RPM_SIDECAR=""
            if ! RPM_SIDECAR="$(verify_linux_dir_sidecar "$(dirname "$EXEC_PATH")" "$TRIPLE")"; then
              error "tauri.conf.json requires externalBin 'binaries/backend-sidecar', but no valid sidecar executable was found next to '$EXEC_PATH'."
              exit 1
            fi
            success "Verified packaged sidecar: $RPM_SIDECAR"
          fi
          INSTALLED_APP_PATH="$EXEC_PATH"
          success "Installed .rpm package ($EXEC_PATH)"
        fi
      fi
    fi

    # 3. Rootless AppImage fallback (contains bundled sidecar)
    if [[ -z "$EXEC_PATH" && -n "$APPIMAGE_FILE" ]]; then
      mkdir -p "$HOME/.local/bin"
      INSTALLED_APP_PATH="$HOME/.local/bin/${APP_NAME}.AppImage"
      cp "$APPIMAGE_FILE" "$INSTALLED_APP_PATH"
      chmod +x "$INSTALLED_APP_PATH"
      if [[ ! -x "$INSTALLED_APP_PATH" ]]; then
        error "Installed AppImage at '$INSTALLED_APP_PATH' is not executable."
        exit 1
      fi
      EXEC_PATH="$INSTALLED_APP_PATH"
      success "Installed rootless AppImage: $INSTALLED_APP_PATH"
    fi

    # 4. Rootless standalone release binary fallback
    if [[ -z "$EXEC_PATH" ]]; then
      for cand_bin in "$REPO_DIR/src-tauri/target/release/idearegen" "$REPO_DIR/src-tauri/target/release/IdeaReGen"; do
        if [[ -x "$cand_bin" ]]; then
          BIN_FILE="$cand_bin"
          break
        fi
      done
      if [[ -n "$BIN_FILE" ]]; then
        mkdir -p "$HOME/.local/bin"
        INSTALLED_APP_PATH="$HOME/.local/bin/idearegen"
        cp "$BIN_FILE" "$INSTALLED_APP_PATH"
        chmod +x "$INSTALLED_APP_PATH"
        EXEC_PATH="$INSTALLED_APP_PATH"

        if [[ "$REQUIRES_SIDECAR" == "1" ]]; then
          local RELEASE_DIR
          RELEASE_DIR="$(dirname "$BIN_FILE")"
          local SRC_SIDECAR=""
          if SRC_SIDECAR="$(verify_linux_dir_sidecar "$RELEASE_DIR" "$TRIPLE")"; then
            cp "$SRC_SIDECAR" "$HOME/.local/bin/backend-sidecar"
            chmod +x "$HOME/.local/bin/backend-sidecar"
          elif [[ -f "$SIDECAR_PATH" && -x "$SIDECAR_PATH" ]]; then
            cp "$SIDECAR_PATH" "$HOME/.local/bin/backend-sidecar"
            chmod +x "$HOME/.local/bin/backend-sidecar"
          else
            error "tauri.conf.json requires externalBin 'binaries/backend-sidecar', but no valid sidecar binary was found in '$RELEASE_DIR' or at '$SIDECAR_PATH'."
            exit 1
          fi
          local INSTALLED_LOCAL_SIDECAR=""
          if ! INSTALLED_LOCAL_SIDECAR="$(verify_linux_dir_sidecar "$HOME/.local/bin" "$TRIPLE")"; then
            error "Failed to install valid backend-sidecar into '$HOME/.local/bin'."
            exit 1
          fi
          success "Installed standalone sidecar: $INSTALLED_LOCAL_SIDECAR"
        fi
        success "Installed rootless release binary: $INSTALLED_APP_PATH"
      else
        error "No freshly generated Linux bundle (.deb, .rpm, .AppImage, or release binary) found under $REPO_DIR/src-tauri/target/release/."
        exit 1
      fi
    fi

    if [[ ! -x "$EXEC_PATH" ]]; then
      error "Verified executable not found or not executable: $EXEC_PATH"
      exit 1
    fi

    # Register icons & .desktop launcher (avoid overwriting system .desktop created by .deb/.rpm)
    local SYSTEM_DESKTOP=""
    for sys_cand in \
      /usr/share/applications/idearegen.desktop \
      /usr/share/applications/IdeaReGen.desktop \
      /usr/local/share/applications/idearegen.desktop \
      /usr/local/share/applications/IdeaReGen.desktop; do
      if [[ -f "$sys_cand" ]]; then
        SYSTEM_DESKTOP="$sys_cand"
        break
      fi
    done

    local APPS_DIR="$HOME/.local/share/applications"
    local DESKTOP_FILE="$APPS_DIR/idearegen.desktop"

    if [[ "$PACKAGE_INSTALLED" -eq 1 && -n "$SYSTEM_DESKTOP" ]]; then
      success "Using package-provided desktop launcher: $SYSTEM_DESKTOP"
      if [[ -d "$HOME/Desktop" ]]; then
        cp "$SYSTEM_DESKTOP" "$HOME/Desktop/idearegen.desktop"
        chmod +x "$HOME/Desktop/idearegen.desktop"
        success "Created Desktop shortcut: $HOME/Desktop/idearegen.desktop"
      fi
    else
      local ICON_NAME="idearegen"
      for sz in 128x128 32x32; do
        local ICON_SRC="$REPO_DIR/src-tauri/icons/${sz}.png"
        if [[ -f "$ICON_SRC" ]]; then
          local ICON_DIR="$HOME/.local/share/icons/hicolor/${sz}/apps"
          mkdir -p "$ICON_DIR"
          cp "$ICON_SRC" "$ICON_DIR/idearegen.png"
        fi
      done
      if command -v gtk-update-icon-cache >/dev/null 2>&1 && [[ -d "$HOME/.local/share/icons/hicolor" ]]; then
        gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true
      fi

      mkdir -p "$APPS_DIR"
      local ESCAPED_EXEC
      ESCAPED_EXEC="$(escape_desktop_exec "$EXEC_PATH")"
      cat > "$DESKTOP_FILE" <<EOF
[Desktop Entry]
Type=Application
Name=IdeaReGen
GenericName=AI Research Workbench
Comment=Ideate, Research, Generate - Local AI Research Workbench
Exec=$ESCAPED_EXEC
Icon=$ICON_NAME
Terminal=false
Categories=Education;Science;Office;Development;
StartupNotify=true
EOF
      chmod 644 "$DESKTOP_FILE"
      if command -v update-desktop-database >/dev/null 2>&1; then
        update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
      fi
      success "Registered Linux .desktop launcher: $DESKTOP_FILE"

      if [[ -d "$HOME/Desktop" ]]; then
        cp "$DESKTOP_FILE" "$HOME/Desktop/idearegen.desktop"
        chmod +x "$HOME/Desktop/idearegen.desktop"
        success "Created Desktop shortcut: $HOME/Desktop/idearegen.desktop"
      fi
    fi
  fi

  # ─── 7. Verification Summary & Launch ────────────────────────────────────────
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
      nohup "$EXEC_PATH" >/dev/null 2>&1 </dev/null &
    fi
    success "IdeaReGen launched!"
  else
    echo "You can launch IdeaReGen anytime from your Applications / launcher, or via:"
    if [[ "$OS_TYPE" == "Darwin" ]]; then
      echo "  open \"$INSTALLED_APP_PATH\""
    else
      echo "  \"$EXEC_PATH\""
    fi
  fi
}

if [[ "${IDEAREGEN_INSTALLER_LIB_ONLY:-0}" != "1" ]]; then
  main "$@"
fi
