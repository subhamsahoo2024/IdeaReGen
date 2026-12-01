<#
.SYNOPSIS
    IdeaReGen - Ideate, Research, Generate (Windows Installer)
.DESCRIPTION
    Checks prerequisites, interactively configures backend/.env and persistent
    %LOCALAPPDATA%\IdeaReGen\.env, builds the PyInstaller backend sidecar and
    Tauri v2 desktop bundle, runs the Windows installer, registers Desktop &
    Start Menu shortcuts, and optionally launches IdeaReGen.
#>

[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"

$RepoUrl = "https://github.com/subhamsahoo2024/IdeaReGen.git"
$AppName = "IdeaReGen"

# ─── Console Helpers ───────────────────────────────────────────────────────────
function Write-Info([string]$Message)    { Write-Host "[INFO] $Message" -ForegroundColor Cyan }
function Write-Ok([string]$Message)      { Write-Host "[OK]   $Message" -ForegroundColor Green }
function Write-WarnMsg([string]$Message) { Write-Host "[WARN] $Message" -ForegroundColor Yellow }
function Write-Err([string]$Message)     { Write-Host "[ERR]  $Message" -ForegroundColor Red }
function Write-Header([string]$Title) {
    Write-Host ""
    Write-Host "==> $Title" -ForegroundColor Cyan
}

function Read-PromptDefault([string]$Prompt, [string]$DefaultValue) {
    $val = Read-Host "$Prompt [$DefaultValue]"
    if ([string]::IsNullOrWhiteSpace($val)) {
        return $DefaultValue
    }
    return $val.Trim()
}

function Read-SecretPrompt([string]$Prompt) {
    $secure = Read-Host $Prompt -AsSecureString
    if ($null -eq $secure -or $secure.Length -eq 0) {
        return ""
    }
    $bstr = [System.IntPtr]::Zero
    try {
        $bstr = [System.Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
        return [System.Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
    }
    finally {
        if ($bstr -ne [System.IntPtr]::Zero) {
            [System.Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
        }
        $secure.Dispose()
    }
}

function Read-YesNo([string]$Prompt, [bool]$DefaultYes = $true) {
    $suffix = if ($DefaultYes) { "[Y/n]" } else { "[y/N]" }
    $ans = Read-Host "$Prompt $suffix"
    if ([string]::IsNullOrWhiteSpace($ans)) {
        return $DefaultYes
    }
    return $ans.Trim() -match "^[Yy]"
}

function Test-RepoRoot([string]$Dir) {
    return (Test-Path (Join-Path $Dir "package.json")) -and
           (Test-Path (Join-Path $Dir "backend\requirements.txt")) -and
           (Test-Path (Join-Path $Dir "src-tauri\tauri.conf.json"))
}

function Format-EnvLine([string]$Key, [string]$Value) {
    $clean = ""
    if ($null -ne $Value) {
        $clean = $Value -replace "[\r\n]", ""
    }
    if ([string]::IsNullOrEmpty($clean)) {
        return "$Key="
    }
    if ($clean -match '[\s#"\''\$\\]') {
        $escaped = $clean.Replace("\", "\\").Replace('"', '\"')
        return "$Key=`"$escaped`""
    }
    return "$Key=$clean"
}

function Set-PrivateFileAcl([string]$FilePath) {
    try {
        $identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
        & icacls $FilePath /inheritance:r /grant:r "${identity}:(F)" | Out-Null
    }
    catch {
        Write-WarnMsg "Could not tighten ACL on ${FilePath}: $($_.Exception.Message)"
    }
}

function Write-Utf8NoBom([string]$Path, [string[]]$Lines) {
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllLines($Path, $Lines, $utf8NoBom)
}

Write-Host "======================================================================" -ForegroundColor Cyan
Write-Host "  IdeaReGen - Ideate, Research, Generate (Windows Installer)" -ForegroundColor Cyan
Write-Host "======================================================================" -ForegroundColor Cyan

# ─── 1. Locate or Clone Repository ─────────────────────────────────────────────
Write-Header "1. Locating IdeaReGen Repository"

$RepoDir = $null
$CurrentDir = (Get-Location).Path
if (Test-RepoRoot $CurrentDir) {
    $RepoDir = $CurrentDir
}
elseif ($PSScriptRoot -and (Test-RepoRoot $PSScriptRoot)) {
    $RepoDir = $PSScriptRoot
}
else {
    Write-Info "Not currently inside an IdeaReGen repository clone."
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
        Write-Err "'git' is required to clone IdeaReGen. Install Git for Windows: winget install Git.Git"
        exit 1
    }
    $DefaultCloneDir = Join-Path $CurrentDir "IdeaReGen"
    $CloneDir = Read-PromptDefault "Enter directory to clone IdeaReGen into" $DefaultCloneDir
    if ((Test-Path (Join-Path $CloneDir ".git")) -and (Test-RepoRoot $CloneDir)) {
        Write-Info "Found existing clone at $CloneDir"
        $RepoDir = $CloneDir
    }
    else {
        Write-Info "Cloning $RepoUrl into $CloneDir..."
        & git clone $RepoUrl $CloneDir
        if ($LASTEXITCODE -ne 0) {
            Write-Err "git clone failed."
            exit 1
        }
        $RepoDir = $CloneDir
    }
}

Set-Location $RepoDir
Write-Ok "Using repository at: $RepoDir"

# ─── 2. Prerequisite Verification (Fail-Fast) ──────────────────────────────────
Write-Header "2. Checking Prerequisites"

$MissingCore = $false

# Python >= 3.10
$PythonExe = $null
$PythonPrefixArgs = @()
foreach ($cand in @(@("python"), @("py", "-3"))) {
    $cmd = Get-Command $cand[0] -ErrorAction SilentlyContinue
    if ($null -ne $cmd) {
        $baseArgs = if ($cand.Count -gt 1) { $cand[1..($cand.Count - 1)] } else { @() }
        try {
            $verCheck = & $cand[0] @baseArgs -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}'); raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" 2>$null
            if ($LASTEXITCODE -eq 0) {
                $PythonExe = $cand[0]
                $PythonPrefixArgs = $baseArgs
                $PythonVersion = ($verCheck | Select-Object -First 1).Trim()
                break
            }
        }
        catch {
            # continue checking
        }
    }
}

if (-not $PythonExe) {
    Write-Err "Python 3.10+ is required but was not found."
    Write-Host "  Install via winget: winget install Python.Python.3.12"
    $MissingCore = $true
}
else {
    & $PythonExe @PythonPrefixArgs -m venv --help *> $null
    if ($LASTEXITCODE -ne 0) {
        Write-Err "Python $PythonVersion found, but the 'venv' module is unavailable."
        $MissingCore = $true
    }
    else {
        Write-Ok "Python $PythonVersion ($PythonExe)"
    }
}

# Node.js >= 18 & npm
$NodeCmd = Get-Command node -ErrorAction SilentlyContinue
$NpmCmd = Get-Command npm -ErrorAction SilentlyContinue
if (-not $NodeCmd -or -not $NpmCmd) {
    Write-Err "Node.js 18+ and npm are required."
    Write-Host "  Install via winget: winget install OpenJS.NodeJS.LTS"
    $MissingCore = $true
}
else {
    $NodeVerRaw = (& node -v).Trim()
    $NodeMajor = [int]($NodeVerRaw -replace '^v(\d+)\..*$', '$1')
    if ($NodeMajor -lt 18) {
        Write-Err "Node.js $NodeVerRaw is too old; v18.0.0+ is required."
        $MissingCore = $true
    }
    else {
        $NpmVerRaw = (& npm -v).Trim()
        Write-Ok "Node.js $NodeVerRaw & npm $NpmVerRaw"
    }
}

# Rust & Cargo
if (-not (Get-Command rustc -ErrorAction SilentlyContinue) -or -not (Get-Command cargo -ErrorAction SilentlyContinue)) {
    Write-Err "Rust & Cargo are required to compile the Tauri desktop shell."
    Write-Host "  Install via winget: winget install Rustlang.Rustup  (or https://rustup.rs/)"
    $MissingCore = $true
}
else {
    $RustVer = ((& rustc --version) -split '\s+')[1]
    Write-Ok "Rust $RustVer & Cargo"
}

# Visual Studio C++ Build Tools
$HasMsvc = $false
if (Get-Command cl.exe -ErrorAction SilentlyContinue) {
    $HasMsvc = $true
}
else {
    $VsWhere = Join-Path ${env:ProgramFiles(x86)} "Microsoft Visual Studio\Installer\vswhere.exe"
    if (Test-Path $VsWhere) {
        $vsPath = & $VsWhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath 2>$null
        if (-not [string]::IsNullOrWhiteSpace($vsPath)) {
            $HasMsvc = $true
        }
    }
}
if (-not $HasMsvc) {
    Write-Err "Microsoft Visual Studio C++ Build Tools (MSVC) are required for Tauri."
    Write-Host "  Install via winget: winget install Microsoft.VisualStudio.2022.BuildTools --override `"--quiet --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended`""
    $MissingCore = $true
}
else {
    Write-Ok "Visual Studio C++ Build Tools"
}

# WebView2 Runtime
$WebView2Found = $false
foreach ($regPath in @(
    "HKLM:\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}",
    "HKLM:\SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}",
    "HKCU:\Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
)) {
    if (Test-Path $regPath) {
        $WebView2Found = $true
        break
    }
}
if (-not $WebView2Found) {
    Write-Err "Microsoft Edge WebView2 Runtime is required for Tauri."
    Write-Host "  Install via winget: winget install Microsoft.EdgeWebView2Runtime"
    $MissingCore = $true
}
else {
    Write-Ok "Microsoft Edge WebView2 Runtime"
}

if ($MissingCore) {
    Write-Err "Prerequisite check failed. Install the missing dependencies above and re-run .\install.ps1."
    exit 1
}

# Optional runtime tools
if (Get-Command pandoc -ErrorAction SilentlyContinue) {
    Write-Ok "Pandoc found for .docx export"
}
else {
    Write-WarnMsg "Pandoc not found. Word (.docx) export with Pandoc requires Pandoc: winget install JohnMacFarlane.Pandoc"
}

$HasOllama = $false
if (Get-Command ollama -ErrorAction SilentlyContinue) {
    $HasOllama = $true
    Write-Ok "Ollama CLI found"
}
else {
    Write-WarnMsg "Ollama CLI not found (only needed if you choose 'local' offline LLM mode: https://ollama.com)."
}

# ─── 3. Interactive .env Configuration Wizard ──────────────────────────────────
Write-Header "3. Configuring Environment Variables (.env)"

$RepoEnvPath = Join-Path $RepoDir "backend\.env"
$PersistentDir = Join-Path $env:LOCALAPPDATA "IdeaReGen"
$PersistentEnvPath = Join-Path $PersistentDir ".env"

if (-not (Test-Path $PersistentDir)) {
    New-Item -ItemType Directory -Path $PersistentDir -Force | Out-Null
}

$ConfigureEnv = $true
if ((Test-Path $RepoEnvPath) -or (Test-Path $PersistentEnvPath)) {
    Write-Info "Existing configuration detected:"
    if (Test-Path $RepoEnvPath)       { Write-Host "  - $RepoEnvPath" }
    if (Test-Path $PersistentEnvPath) { Write-Host "  - $PersistentEnvPath" }
    if (-not (Read-YesNo "Do you want to reconfigure and overwrite .env?" $false)) {
        $ConfigureEnv = $false
        if ((Test-Path $RepoEnvPath) -and (-not (Test-Path $PersistentEnvPath))) {
            Copy-Item $RepoEnvPath $PersistentEnvPath -Force
            Set-PrivateFileAcl $PersistentEnvPath
            Write-Ok "Synced $RepoEnvPath -> $PersistentEnvPath"
        }
        elseif ((Test-Path $PersistentEnvPath) -and (-not (Test-Path $RepoEnvPath))) {
            Copy-Item $PersistentEnvPath $RepoEnvPath -Force
            Set-PrivateFileAcl $RepoEnvPath
            Write-Ok "Synced $PersistentEnvPath -> $RepoEnvPath"
        }
        else {
            Write-Ok "Keeping existing .env configuration."
        }
    }
}

$LlmBackend = "local"
$OllamaBaseUrl = "http://localhost:11434"
$OllamaChatModel = "qwen2.5:3b"
$OllamaVisionModel = "moondream"
$OllamaNumCtx = "2048"
$OllamaNumThread = "4"
$OllamaKeepAlive = "60s"
$GeminiApiKey = ""
$GeminiChatModel = "gemini-3.8-flash"
$GeminiVisionModel = "gemini-3.8-flash"
$GroqApiKey = ""
$GroqModel = "openai/gpt-oss-120b"
$SemanticScholarApiKey = ""
$HfToken = ""
$BackendHost = "127.0.0.1"
$BackendPort = "8000"

if ($ConfigureEnv) {
    Write-Host ""
    Write-Host "Choose your primary LLM inference mode:"
    Write-Host "  1) local  - 100% offline & private via Ollama (recommended for privacy)"
    Write-Host "  2) cloud  - Google Gemini / Groq APIs (fastest, requires API key)"
    while ($true) {
        $modeChoice = Read-Host "Select mode [1 or 2, default 1]"
        if ([string]::IsNullOrWhiteSpace($modeChoice) -or $modeChoice -match "^(1|local)$") {
            $LlmBackend = "local"
            break
        }
        elseif ($modeChoice -match "^(2|cloud)$") {
            $LlmBackend = "cloud"
            break
        }
        Write-WarnMsg "Please enter 1 (local) or 2 (cloud)."
    }
    Write-Ok "Selected LLM_BACKEND=$LlmBackend"

    $ConfigureCloud = $false
    if ($LlmBackend -eq "local") {
        Write-Host ""
        Write-Info "Configure Local Ollama settings (press Enter for defaults):"
        $OllamaBaseUrl     = Read-PromptDefault "  Ollama Base URL"            $OllamaBaseUrl
        $OllamaChatModel   = Read-PromptDefault "  Local Chat/Text Model"      $OllamaChatModel
        $OllamaVisionModel = Read-PromptDefault "  Local Vision Model"         $OllamaVisionModel
        $OllamaNumCtx      = Read-PromptDefault "  Context Window (num_ctx)"   $OllamaNumCtx
        $OllamaNumThread   = Read-PromptDefault "  CPU Threads (num_thread)"   $OllamaNumThread
        $OllamaKeepAlive   = Read-PromptDefault "  Keep-Alive Window"          $OllamaKeepAlive

        if (Read-YesNo "Also configure optional Cloud API fallback keys (Gemini/Groq)?" $false) {
            $ConfigureCloud = $true
        }
    }
    else {
        $ConfigureCloud = $true
    }

    if ($ConfigureCloud) {
        Write-Host ""
        Write-Info "Configure Cloud API credentials (input is masked; press Enter to skip optional keys):"
        while ($true) {
            $GeminiApiKey = Read-SecretPrompt "  Google Gemini API Key (https://aistudio.google.com/app/apikey)"
            if (-not [string]::IsNullOrWhiteSpace($GeminiApiKey)) {
                $GeminiChatModel   = Read-PromptDefault "  Gemini Chat Model"   $GeminiChatModel
                $GeminiVisionModel = Read-PromptDefault "  Gemini Vision Model" $GeminiVisionModel
            }

            $GroqApiKey = Read-SecretPrompt "  Groq API Key (optional fallback, https://console.groq.com/keys)"
            if (-not [string]::IsNullOrWhiteSpace($GroqApiKey)) {
                $GroqModel = Read-PromptDefault "  Groq Model" $GroqModel
            }

            if ($LlmBackend -eq "cloud" -and [string]::IsNullOrWhiteSpace($GeminiApiKey) -and [string]::IsNullOrWhiteSpace($GroqApiKey)) {
                Write-WarnMsg "Cloud mode requires at least a Gemini or Groq API key."
                if (-not (Read-YesNo "Re-enter cloud API keys?" $true)) {
                    break
                }
            }
            else {
                break
            }
        }
    }

    Write-Host ""
    Write-Info "Optional research & model-hub tokens (press Enter to skip):"
    $SemanticScholarApiKey = Read-SecretPrompt "  Semantic Scholar API Key (optional)"
    $HfToken               = Read-SecretPrompt "  HuggingFace Token (optional)"

    Write-Host ""
    $BackendPort = Read-PromptDefault "Backend API Port" $BackendPort

    if (Test-Path $RepoEnvPath)       { Copy-Item $RepoEnvPath "${RepoEnvPath}.bak" -Force }
    if (Test-Path $PersistentEnvPath) { Copy-Item $PersistentEnvPath "${PersistentEnvPath}.bak" -Force }

    $timestamp = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
    $envLines = @(
        "# ==============================================================================",
        "# IdeaReGen - Ideate, Research, Generate - Backend Environment Configuration",
        "# Generated by install.ps1 on $timestamp",
        "# ==============================================================================",
        "",
        (Format-EnvLine "LLM_BACKEND" $LlmBackend),
        "",
        "# Local Model Orchestration (Ollama)",
        (Format-EnvLine "OLLAMA_BASE_URL" $OllamaBaseUrl),
        (Format-EnvLine "OLLAMA_CHAT_MODEL" $OllamaChatModel),
        (Format-EnvLine "OLLAMA_VISION_MODEL" $OllamaVisionModel),
        (Format-EnvLine "LOCAL_TEXT_MODEL" $OllamaChatModel),
        (Format-EnvLine "LOCAL_VISION_MODEL" $OllamaVisionModel),
        (Format-EnvLine "OLLAMA_NUM_CTX" $OllamaNumCtx),
        (Format-EnvLine "OLLAMA_NUM_THREAD" $OllamaNumThread),
        (Format-EnvLine "OLLAMA_KEEP_ALIVE" $OllamaKeepAlive),
        "",
        "# Google Gemini API",
        (Format-EnvLine "GEMINI_API_KEY" $GeminiApiKey),
        (Format-EnvLine "GEMINI_CHAT_MODEL" $GeminiChatModel),
        (Format-EnvLine "GEMINI_VISION_MODEL" $GeminiVisionModel),
        "",
        "# Groq API",
        (Format-EnvLine "GROQ_API_KEY" $GroqApiKey),
        (Format-EnvLine "GROQ_MODEL" $GroqModel),
        "",
        "# Literature & HuggingFace Tokens",
        (Format-EnvLine "SEMANTIC_SCHOLAR_API_KEY" $SemanticScholarApiKey),
        (Format-EnvLine "HF_TOKEN" $HfToken),
        (Format-EnvLine "HF_HUB_DISABLE_SYMLINKS_WARNING" "1"),
        "",
        "# Server & Application Configuration",
        (Format-EnvLine "BACKEND_HOST" $BackendHost),
        (Format-EnvLine "BACKEND_PORT" $BackendPort),
        (Format-EnvLine "ENVIRONMENT" "production"),
        (Format-EnvLine "LOG_LEVEL" "INFO")
    )

    Write-Utf8NoBom $RepoEnvPath $envLines
    Write-Utf8NoBom $PersistentEnvPath $envLines
    Set-PrivateFileAcl $RepoEnvPath
    Set-PrivateFileAcl $PersistentEnvPath

    Write-Ok "Wrote secure .env (current-user ACL) to:"
    Write-Host "  - $RepoEnvPath"
    Write-Host "  - $PersistentEnvPath"
}

if ($LlmBackend -eq "local" -and $HasOllama) {
    if (Read-YesNo "Pull configured Ollama models ($OllamaChatModel, $OllamaVisionModel) now?" $true) {
        Write-Info "Pulling $OllamaChatModel..."
        & ollama pull $OllamaChatModel
        if ($LASTEXITCODE -ne 0) { Write-WarnMsg "Could not pull $OllamaChatModel (ensure Ollama is running)." }
        Write-Info "Pulling $OllamaVisionModel..."
        & ollama pull $OllamaVisionModel
        if ($LASTEXITCODE -ne 0) { Write-WarnMsg "Could not pull $OllamaVisionModel (ensure Ollama is running)." }
    }
}

# ─── 4. Python Virtual Environment & Backend Sidecar Build ─────────────────────
Write-Header "4. Setting Up Python Environment & Building Backend Sidecar"

$VenvDir = Join-Path $RepoDir "backend\venv"
$VenvPy = Join-Path $VenvDir "Scripts\python.exe"
if (-not (Test-Path $VenvPy)) {
    Write-Info "Creating Python virtual environment at backend\venv..."
    & $PythonExe @PythonPrefixArgs -m venv $VenvDir
    if ($LASTEXITCODE -ne 0) {
        Write-Err "Failed to create Python virtual environment."
        exit 1
    }
}

Write-Info "Installing backend Python dependencies (this may take a few minutes)..."
& $VenvPy -m pip install --upgrade pip
& $VenvPy -m pip install -r (Join-Path $RepoDir "backend\requirements.txt")
& $VenvPy -m pip install pyinstaller
if ($LASTEXITCODE -ne 0) {
    Write-Err "Failed to install Python dependencies."
    exit 1
}

Write-Info "Packaging FastAPI backend sidecar with PyInstaller..."
& $VenvPy (Join-Path $RepoDir "backend\build_backend.py")
if ($LASTEXITCODE -ne 0) {
    Write-Err "Backend sidecar build failed."
    exit 1
}

$Triple = ((& rustc -vV) | Where-Object { $_ -like "host:*" }) -replace '^host:\s*', ''
$SidecarPath = Join-Path $RepoDir "src-tauri\binaries\backend-sidecar-$($Triple.Trim()).exe"
if (-not (Test-Path $SidecarPath) -or ((Get-Item $SidecarPath).Length -le 1024)) {
    Write-Err "Expected backend sidecar binary not found at $SidecarPath"
    exit 1
}
Write-Ok "Backend sidecar built: $SidecarPath"

# ─── 5. Frontend & Tauri Desktop Application Build ─────────────────────────────
Write-Header "5. Building Frontend & Tauri Desktop Bundle"

Write-Info "Installing Node.js dependencies..."
if (Test-Path (Join-Path $RepoDir "package-lock.json")) {
    & npm ci
    if ($LASTEXITCODE -ne 0) { & npm install }
}
else {
    & npm install
}
if ($LASTEXITCODE -ne 0) {
    Write-Err "npm dependency installation failed."
    exit 1
}

Write-Info "Type-checking and building frontend..."
& npm run build
if ($LASTEXITCODE -ne 0) {
    Write-Err "Frontend build failed."
    exit 1
}

Write-Info "Compiling Tauri v2 desktop bundle (this may take several minutes on first build)..."
& npm run tauri build
if ($LASTEXITCODE -ne 0) {
    Write-Err "Tauri desktop build failed."
    exit 1
}
Write-Ok "Tauri desktop build completed."

# ─── 6. Windows Installer Execution & Native OS Shortcuts ──────────────────────
Write-Header "6. Installing IdeaReGen & Registering Native Shortcuts"

$NsisInstaller = Get-ChildItem -Path (Join-Path $RepoDir "src-tauri\target\release\bundle\nsis") -Filter "*.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
$MsiInstaller  = Get-ChildItem -Path (Join-Path $RepoDir "src-tauri\target\release\bundle\msi") -Filter "*.msi" -ErrorAction SilentlyContinue | Select-Object -First 1

if ($NsisInstaller) {
    Write-Info "Launching NSIS installer: $($NsisInstaller.FullName)"
    Start-Process -FilePath $NsisInstaller.FullName -Wait
}
elseif ($MsiInstaller) {
    Write-Info "Launching MSI installer: $($MsiInstaller.FullName)"
    Start-Process -FilePath "msiexec.exe" -ArgumentList "/i `"$($MsiInstaller.FullName)`"" -Wait
}
else {
    Write-WarnMsg "No .exe or .msi installer found under src-tauri\target\release\bundle\."
}

# Locate installed IdeaReGen.exe
$ExeCandidates = @(
    (Join-Path $env:LOCALAPPDATA "$AppName\IdeaReGen.exe"),
    (Join-Path $env:LOCALAPPDATA "Programs\IdeaReGen\IdeaReGen.exe"),
    (Join-Path $env:ProgramFiles "$AppName\IdeaReGen.exe"),
    (Join-Path ${env:ProgramFiles(x86)} "$AppName\IdeaReGen.exe"),
    (Join-Path $RepoDir "src-tauri\target\release\IdeaReGen.exe"),
    (Join-Path $RepoDir "src-tauri\target\release\idearegen.exe")
)

$InstalledExe = $null
foreach ($cand in $ExeCandidates) {
    if ($cand -and (Test-Path $cand)) {
        $InstalledExe = $cand
        break
    }
}

$DesktopShortcutPath = Join-Path ([Environment]::GetFolderPath("Desktop")) "$AppName.lnk"
$StartMenuShortcutPath = Join-Path ([Environment]::GetFolderPath("Programs")) "$AppName.lnk"
$IconPath = Join-Path $RepoDir "src-tauri\icons\icon.ico"

if ($InstalledExe) {
    $WshShell = New-Object -ComObject WScript.Shell
    foreach ($shortcutPath in @($DesktopShortcutPath, $StartMenuShortcutPath)) {
        $shortcutDir = Split-Path $shortcutPath -Parent
        if (-not (Test-Path $shortcutDir)) {
            New-Item -ItemType Directory -Path $shortcutDir -Force | Out-Null
        }
        $shortcut = $WshShell.CreateShortcut($shortcutPath)
        $shortcut.TargetPath = $InstalledExe
        $shortcut.WorkingDirectory = Split-Path $InstalledExe -Parent
        $shortcut.Description = "IdeaReGen - Ideate, Research, Generate"
        if (Test-Path $IconPath) {
            $shortcut.IconLocation = "$IconPath,0"
        }
        else {
            $shortcut.IconLocation = "$InstalledExe,0"
        }
        $shortcut.Save()
    }
    Write-Ok "Registered Desktop shortcut:    $DesktopShortcutPath"
    Write-Ok "Registered Start Menu shortcut: $StartMenuShortcutPath"
}
else {
    Write-WarnMsg "Could not locate installed IdeaReGen.exe to create shortcuts."
}

# ─── 7. Verification Summary & Launch ──────────────────────────────────────────
Write-Header "7. Installation Complete"
if ($InstalledExe) {
    Write-Host "  Application:    $InstalledExe"
}
Write-Host "  Runtime .env:   $PersistentEnvPath"
Write-Host "  Repo .env:      $RepoEnvPath"
Write-Host "  Data directory: $PersistentDir"
Write-Host ""

if ($InstalledExe -and (Read-YesNo "Would you like to launch IdeaReGen now?" $true)) {
    Write-Info "Launching IdeaReGen..."
    Start-Process -FilePath $InstalledExe
    Write-Ok "IdeaReGen launched!"
}
elseif ($InstalledExe) {
    Write-Host "You can launch IdeaReGen anytime from your Desktop / Start Menu shortcut, or via:"
    Write-Host "  & `"$InstalledExe`""
}

