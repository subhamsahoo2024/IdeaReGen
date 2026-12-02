<#
.SYNOPSIS
    IdeaReGen - Ideate, Research, Generate (Windows Installer)
.DESCRIPTION
    Checks prerequisites, interactively configures backend/.env and persistent
    %LOCALAPPDATA%\IdeaReGen\.env, builds the PyInstaller backend sidecar and
    Tauri v2 desktop bundle, runs the Windows installer, registers Desktop &
    Start Menu shortcuts, and optionally launches IdeaReGen.
#>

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

function Invoke-QuietCapture {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [string[]]$Arguments = @()
    )
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $lines = & $FilePath @Arguments 2>&1
        $code = $LASTEXITCODE
        return [pscustomobject]@{
            ExitCode = $code
            Output   = ($lines | ForEach-Object { $_.ToString() }) -join "`n"
        }
    }
    finally {
        $ErrorActionPreference = $prevEap
    }
}

function Invoke-SilentExitCode {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [string[]]$Arguments = @()
    )
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & $FilePath @Arguments *> $null
        return $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $prevEap
    }
}

function Invoke-Checked {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [string[]]$Arguments = @(),
        [string]$FailureMessage = ""
    )
    & $FilePath @Arguments
    $code = $LASTEXITCODE
    if ($code -ne 0) {
        if ([string]::IsNullOrWhiteSpace($FailureMessage)) {
            $FailureMessage = "Command '$FilePath' exited with code $code."
        }
        else {
            $FailureMessage = "$FailureMessage (exit code $code)"
        }
        throw $FailureMessage
    }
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

function Read-SecretWithExisting([string]$Prompt, [string]$ExistingValue) {
    $hasExisting = -not [string]::IsNullOrWhiteSpace($ExistingValue)
    $suffix = if ($hasExisting) { " [already set - Enter to keep, 'CLEAR' to remove]" } else { "" }
    $entered = Read-SecretPrompt "${Prompt}${suffix}"
    if ([string]::IsNullOrEmpty($entered)) {
        return $ExistingValue
    }
    if ($entered.Trim() -ceq "CLEAR") {
        return ""
    }
    return $entered.Trim()
}

function Read-YesNo([string]$Prompt, [bool]$DefaultYes = $true) {
    $suffix = if ($DefaultYes) { "[Y/n]" } else { "[y/N]" }
    while ($true) {
        $ans = Read-Host "$Prompt $suffix"
        if ([string]::IsNullOrWhiteSpace($ans)) {
            return $DefaultYes
        }
        $trimmed = $ans.Trim()
        if ($trimmed -match "^[Yy](es)?$") { return $true }
        if ($trimmed -match "^[Nn](o)?$")  { return $false }
        Write-WarnMsg "Please answer 'y' or 'n'."
    }
}

function Test-RepoRoot([string]$Dir) {
    return (Test-Path (Join-Path $Dir "package.json")) -and
           (Test-Path (Join-Path $Dir "backend\requirements.txt")) -and
           (Test-Path (Join-Path $Dir "src-tauri\tauri.conf.json"))
}

# ─── Validation Helpers ────────────────────────────────────────────────────────
function Test-ValidPort([string]$Value) {
    if ($Value -notmatch '^\d+$') { return $false }
    $portNum = 0
    if (-not [int]::TryParse($Value, [ref]$portNum)) { return $false }
    return ($portNum -ge 1 -and $portNum -le 65535)
}

function Test-ValidPositiveInt([string]$Value) {
    if ($Value -notmatch '^\d+$') { return $false }
    $num = 0
    if (-not [int]::TryParse($Value, [ref]$num)) { return $false }
    return ($num -ge 1)
}

function Test-ValidHttpUrl([string]$Value) {
    if ([string]::IsNullOrWhiteSpace($Value)) { return $false }
    $trimmed = $Value.Trim()
    if ($trimmed -match '\s') { return $false }
    $uri = $null
    if (-not [System.Uri]::TryCreate($trimmed, [System.UriKind]::Absolute, [ref]$uri)) {
        return $false
    }
    return ($uri.Scheme -in @("http", "https")) -and (-not [string]::IsNullOrWhiteSpace($uri.Host))
}

function Test-ValidModelName([string]$Value) {
    if ([string]::IsNullOrWhiteSpace($Value)) { return $false }
    $trimmed = $Value.Trim()
    if ($trimmed -match '\s') { return $false }
    if ($trimmed.StartsWith("your_")) { return $false }
    return $true
}

function Test-ValidKeepAlive([string]$Value) {
    if ([string]::IsNullOrWhiteSpace($Value)) { return $false }
    return $Value.Trim() -match '^(-1|0|\d+[smhd]?)$'
}

function Test-ValidGeminiKey([string]$Key) {
    if ([string]::IsNullOrWhiteSpace($Key)) { return $false }
    $k = $Key.Trim()
    if ($k -match '\s') { return $false }
    if ($k.StartsWith("your_")) { return $false }
    return $k.Length -gt 10
}

function Test-ValidGroqKey([string]$Key) {
    if ([string]::IsNullOrWhiteSpace($Key)) { return $false }
    $k = $Key.Trim()
    if ($k -match '\s') { return $false }
    if ($k.StartsWith("your_")) { return $false }
    return $k.StartsWith("gsk_") -and $k.Length -gt 10
}

function Read-ValidatedInput {
    param(
        [string]$Prompt,
        [string]$DefaultValue,
        [scriptblock]$Validator,
        [string]$ErrorMessage
    )
    while ($true) {
        $val = Read-PromptDefault $Prompt $DefaultValue
        if (& $Validator $val) {
            return $val.Trim()
        }
        Write-WarnMsg $ErrorMessage
    }
}

# ─── .env Parsing, Formatting, Writing & Security ──────────────────────────────
function Format-EnvLine([string]$Key, [string]$Value) {
    $clean = ""
    if ($null -ne $Value) {
        $clean = $Value -replace "[\r\n]", ""
    }
    if ([string]::IsNullOrEmpty($clean)) {
        return "$Key="
    }
    if ($clean -match '\$\{[A-Za-z0-9_]+\}') {
        Write-WarnMsg "Value for '$Key' contains `${...}` syntax, which python-dotenv may interpolate."
    }
    if ($clean -match '^\s|\s$|[\s#"\''\$\\=]') {
        $escaped = $clean.Replace("\", "\\").Replace('"', '\"')
        return "$Key=`"$escaped`""
    }
    return "$Key=$clean"
}

function Parse-EnvFile([string]$FilePath) {
    $map = @{}
    if (-not (Test-Path $FilePath)) {
        return $map
    }
    foreach ($rawLine in [System.IO.File]::ReadAllLines($FilePath, [System.Text.Encoding]::UTF8)) {
        $line = $rawLine.Trim()
        if ([string]::IsNullOrWhiteSpace($line) -or $line.StartsWith("#")) {
            continue
        }
        if ($line.StartsWith("export ")) {
            $line = $line.Substring(7).TrimStart()
        }
        $eqIdx = $line.IndexOf("=")
        if ($eqIdx -le 0) {
            continue
        }
        $key = $line.Substring(0, $eqIdx).Trim()
        if ($key -notmatch '^[A-Za-z_][A-Za-z0-9_]*$') {
            continue
        }
        $rawVal = $line.Substring($eqIdx + 1)
        $trimmedVal = $rawVal.Trim()
        $parsedVal = $trimmedVal

        if ($trimmedVal.Length -ge 2 -and $trimmedVal.StartsWith('"') -and $trimmedVal.EndsWith('"')) {
            $inner = $trimmedVal.Substring(1, $trimmedVal.Length - 2)
            $sb = New-Object System.Text.StringBuilder
            $escaped = $false
            for ($i = 0; $i -lt $inner.Length; $i++) {
                $ch = $inner[$i]
                if ($escaped) {
                    switch ($ch) {
                        'n'  { [void]$sb.Append("`n") }
                        'r'  { [void]$sb.Append("`r") }
                        't'  { [void]$sb.Append("`t") }
                        default { [void]$sb.Append($ch) }
                    }
                    $escaped = $false
                }
                elseif ($ch -eq '\') {
                    $escaped = $true
                }
                else {
                    [void]$sb.Append($ch)
                }
            }
            if ($escaped) { [void]$sb.Append('\') }
            $parsedVal = $sb.ToString()
        }
        elseif ($trimmedVal.Length -ge 2 -and $trimmedVal.StartsWith("'") -and $trimmedVal.EndsWith("'")) {
            $parsedVal = $trimmedVal.Substring(1, $trimmedVal.Length - 2)
        }
        else {
            # Unquoted: strip inline # comment preceded by whitespace
            $commentIdx = -1
            for ($i = 1; $i -lt $trimmedVal.Length; $i++) {
                if ($trimmedVal[$i] -eq '#' -and [char]::IsWhiteSpace($trimmedVal[$i - 1])) {
                    $commentIdx = $i
                    break
                }
            }
            if ($commentIdx -ge 0) {
                $parsedVal = $trimmedVal.Substring(0, $commentIdx).TrimEnd()
            }
            else {
                $parsedVal = $trimmedVal
            }
        }
        $map[$key] = $parsedVal
    }
    return $map
}

function Test-FilesIdentical([string]$PathA, [string]$PathB) {
    if (-not (Test-Path $PathA) -or -not (Test-Path $PathB)) {
        return $false
    }
    $bytesA = [System.IO.File]::ReadAllBytes($PathA)
    $bytesB = [System.IO.File]::ReadAllBytes($PathB)
    if ($bytesA.Length -ne $bytesB.Length) {
        return $false
    }
    for ($i = 0; $i -lt $bytesA.Length; $i++) {
        if ($bytesA[$i] -ne $bytesB[$i]) {
            return $false
        }
    }
    return $true
}

function Set-PrivateFileAcl([string]$FilePath) {
    $identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
    $res = Invoke-QuietCapture -FilePath "icacls" -Arguments @($FilePath, "/inheritance:r", "/grant:r", "${identity}:(F)")
    if ($res.ExitCode -ne 0) {
        throw "Failed to restrict ACL permissions on '$FilePath' via icacls (exit code $($res.ExitCode)): $($res.Output)"
    }
}

function Backup-EnvFile([string]$SourcePath) {
    if (-not (Test-Path $SourcePath)) {
        return $null
    }
    $backupPath = "${SourcePath}.bak"
    Copy-Item $SourcePath $backupPath -Force
    Set-PrivateFileAcl $backupPath
    return $backupPath
}

function Write-Utf8NoBom([string]$Path, [string[]]$Lines) {
    $parent = Split-Path $Path -Parent
    if ($parent -and -not (Test-Path $parent)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllLines($Path, $Lines, $utf8NoBom)
}

function Assert-ValidEnvConfig {
    param(
        [string]$LlmBackend,
        [string]$OllamaBaseUrl,
        [string]$OllamaChatModel,
        [string]$OllamaVisionModel,
        [string]$OllamaNumCtx,
        [string]$OllamaNumThread,
        [string]$OllamaKeepAlive,
        [string]$GeminiApiKey,
        [string]$GeminiChatModel,
        [string]$GeminiVisionModel,
        [string]$GroqApiKey,
        [string]$GroqModel,
        [string]$BackendPort
    )
    if ($LlmBackend -notin @("local", "cloud")) {
        throw "Invalid LLM_BACKEND '$LlmBackend'. Must be 'local' or 'cloud'."
    }
    if (-not (Test-ValidPort $BackendPort)) {
        throw "Invalid BACKEND_PORT '$BackendPort'. Must be an integer between 1 and 65535."
    }
    if ($LlmBackend -eq "local") {
        if (-not (Test-ValidHttpUrl $OllamaBaseUrl)) { throw "Invalid OLLAMA_BASE_URL '$OllamaBaseUrl'." }
        if (-not (Test-ValidModelName $OllamaChatModel)) { throw "Invalid OLLAMA_CHAT_MODEL." }
        if (-not (Test-ValidModelName $OllamaVisionModel)) { throw "Invalid OLLAMA_VISION_MODEL." }
        if (-not (Test-ValidPositiveInt $OllamaNumCtx)) { throw "Invalid OLLAMA_NUM_CTX '$OllamaNumCtx'." }
        if (-not (Test-ValidPositiveInt $OllamaNumThread)) { throw "Invalid OLLAMA_NUM_THREAD '$OllamaNumThread'." }
        if (-not (Test-ValidKeepAlive $OllamaKeepAlive)) { throw "Invalid OLLAMA_KEEP_ALIVE '$OllamaKeepAlive'." }
    }
    else {
        $hasValidGemini = Test-ValidGeminiKey $GeminiApiKey
        $hasValidGroq   = Test-ValidGroqKey $GroqApiKey
        if (-not $hasValidGemini -and -not $hasValidGroq) {
            throw "Cloud mode requires at least one valid Gemini or Groq API key."
        }
        if ($hasValidGemini) {
            if (-not (Test-ValidModelName $GeminiChatModel)) { throw "Invalid GEMINI_CHAT_MODEL." }
            if (-not (Test-ValidModelName $GeminiVisionModel)) { throw "Invalid GEMINI_VISION_MODEL." }
        }
        if ($hasValidGroq -and -not (Test-ValidModelName $GroqModel)) {
            throw "Invalid GROQ_MODEL."
        }
    }
}

# ─── Toolchain & Platform Helpers ──────────────────────────────────────────────
function Test-MsvcClBinary([string]$ClPath) {
    if ([string]::IsNullOrWhiteSpace($ClPath) -or -not (Test-Path $ClPath -PathType Leaf)) {
        return $false
    }
    $res = Invoke-QuietCapture -FilePath $ClPath -Arguments @()
    if ($res.ExitCode -ne 0) {
        return $false
    }
    return ($res.Output -match 'Microsoft\s+\(R\)\s+C/C\+\+\s+Optimizing\s+Compiler') -and
           ($res.Output -match '\bfor\s+(x64|AMD64)\b')
}

function Test-MsvcLinkBinary([string]$LinkPath) {
    if ([string]::IsNullOrWhiteSpace($LinkPath) -or -not (Test-Path $LinkPath -PathType Leaf)) {
        return $false
    }
    # MSVC link.exe prints its banner and exits 0 or 1100 (usage); GNU/unrelated link tools exit 1 without Microsoft banner
    $res = Invoke-QuietCapture -FilePath $LinkPath -Arguments @()
    if ($res.ExitCode -notin @(0, 1100)) {
        return $false
    }
    return ($res.Output -match 'Microsoft\s+\(R\)\s+Incremental\s+Linker')
}

function Test-WindowsSdkX64Available {
    # Check LIB environment if already inside a VS Developer shell
    if (-not [string]::IsNullOrWhiteSpace($env:LIB)) {
        foreach ($dir in ($env:LIB -split ';')) {
            if (-not [string]::IsNullOrWhiteSpace($dir) -and (Test-Path (Join-Path $dir.Trim() "kernel32.lib"))) {
                return $true
            }
        }
    }
    # Otherwise inspect Windows 10/11 SDK registry roots for x64 kernel32.lib
    foreach ($sdkKey in @(
        "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows Kits\Installed Roots",
        "HKLM:\SOFTWARE\Microsoft\Windows Kits\Installed Roots"
    )) {
        if (Test-Path $sdkKey) {
            $kitsRoot = (Get-ItemProperty -Path $sdkKey -Name "KitsRoot10" -ErrorAction SilentlyContinue).KitsRoot10
            if (-not [string]::IsNullOrWhiteSpace($kitsRoot)) {
                $libRoot = Join-Path $kitsRoot "Lib"
                if (Test-Path $libRoot) {
                    $k32 = Get-ChildItem -Path $libRoot -Filter "kernel32.lib" -Recurse -ErrorAction SilentlyContinue |
                           Where-Object { $_.FullName -match '\\um\\x64\\kernel32\.lib$' } |
                           Select-Object -First 1
                    if ($k32) {
                        return $true
                    }
                }
            }
        }
    }
    return $false
}

function Initialize-MsvcEnvironment {
    # 1. Check if genuine MSVC x64 cl.exe + Microsoft Incremental Linker + Windows x64 SDK are already usable on PATH
    $clCmd = Get-Command cl.exe -ErrorAction SilentlyContinue
    $linkCmd = Get-Command link.exe -ErrorAction SilentlyContinue
    if ($clCmd -and $linkCmd) {
        $sameMsvcDir = (Split-Path $clCmd.Source -Parent) -ieq (Split-Path $linkCmd.Source -Parent)
        if ($sameMsvcDir -and (Test-MsvcClBinary $clCmd.Source) -and (Test-MsvcLinkBinary $linkCmd.Source) -and (Test-WindowsSdkX64Available)) {
            return $true
        }
    }

    $vsWhere = Join-Path ${env:ProgramFiles(x86)} "Microsoft Visual Studio\Installer\vswhere.exe"
    if (-not (Test-Path $vsWhere)) {
        return $false
    }

    $vsRes = Invoke-QuietCapture -FilePath $vsWhere -Arguments @(
        "-latest", "-products", "*",
        "-requires", "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
        "-property", "installationPath"
    )
    $vsPath = ($vsRes.Output -split "[\r\n]+" | Where-Object { -not [string]::IsNullOrWhiteSpace($_) } | Select-Object -First 1)
    if ($vsRes.ExitCode -ne 0 -or [string]::IsNullOrWhiteSpace($vsPath)) {
        return $false
    }
    $vsPath = $vsPath.Trim()

    # Verify x64 cl.exe and link.exe exist inside VC\Tools\MSVC
    $msvcRoot = Join-Path $vsPath "VC\Tools\MSVC"
    if (-not (Test-Path $msvcRoot)) {
        return $false
    }
    $clCandidate = Get-ChildItem -Path $msvcRoot -Filter "cl.exe" -Recurse -ErrorAction SilentlyContinue |
                   Where-Object { $_.FullName -match '\\bin\\Host(x64|x86)\\x64\\cl\.exe$' } |
                   Sort-Object FullName -Descending | Select-Object -First 1
    if (-not $clCandidate) {
        return $false
    }
    $linkCandidate = Join-Path (Split-Path $clCandidate.FullName -Parent) "link.exe"
    if (-not (Test-Path $linkCandidate)) {
        return $false
    }

    if (-not (Test-WindowsSdkX64Available)) {
        Write-WarnMsg "Visual Studio C++ tools found at '$vsPath', but Windows 10/11 x64 SDK (kernel32.lib) was not detected."
        return $false
    }

    # Load vcvars64 into current PowerShell process so MSVC cl.exe and link.exe take precedence on PATH
    $vcvars = Join-Path $vsPath "VC\Auxiliary\Build\vcvars64.bat"
    if (-not (Test-Path $vcvars)) {
        $vcvars = Join-Path $vsPath "Common7\Tools\VsDevCmd.bat"
    }
    if (-not (Test-Path $vcvars)) {
        return $false
    }

    Write-Info "Importing Visual Studio C++ x64 environment from $vcvars..."
    $vcvarsArgs = if ($vcvars -like "*VsDevCmd.bat") { "`"$vcvars`" -arch=amd64 -host_arch=amd64 >nul 2>&1 && set" } else { "`"$vcvars`" >nul 2>&1 && set" }
    $envDump = & cmd.exe /c $vcvarsArgs
    if ($LASTEXITCODE -ne 0) {
        return $false
    }
    foreach ($entry in $envDump) {
        $eq = $entry.IndexOf("=")
        if ($eq -gt 0) {
            $name = $entry.Substring(0, $eq)
            $val  = $entry.Substring($eq + 1)
            [System.Environment]::SetEnvironmentVariable($name, $val, "Process")
        }
    }

    $clAfter = Get-Command cl.exe -ErrorAction SilentlyContinue
    $linkAfter = Get-Command link.exe -ErrorAction SilentlyContinue
    if (-not $clAfter -or -not $linkAfter) {
        return $false
    }
    return (Test-MsvcClBinary $clAfter.Source) -and (Test-MsvcLinkBinary $linkAfter.Source) -and (Test-WindowsSdkX64Available)
}

function Test-WebView2Installed {
    foreach ($regPath in @(
        "HKLM:\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}",
        "HKLM:\SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}",
        "HKCU:\Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    )) {
        if (Test-Path $regPath) {
            $pv = (Get-ItemProperty -Path $regPath -Name "pv" -ErrorAction SilentlyContinue).pv
            if (-not [string]::IsNullOrWhiteSpace($pv) -and $pv.Trim() -ne "0.0.0.0") {
                return $pv.Trim()
            }
        }
    }
    return $null
}

function Test-VenvHealthy([string]$VenvDir) {
    $cfgPath = Join-Path $VenvDir "pyvenv.cfg"
    $venvPy  = Join-Path $VenvDir "Scripts\python.exe"
    if (-not (Test-Path $cfgPath) -or -not (Test-Path $venvPy)) {
        return $false
    }
    # Require Python >= 3.10 inside the virtual environment as well as stdlib & pip
    if ((Invoke-SilentExitCode -FilePath $venvPy -Arguments @("-c", "import sys, encodings, ssl; raise SystemExit(0 if sys.version_info >= (3, 10) else 2)")) -ne 0) {
        return $false
    }
    return ((Invoke-SilentExitCode -FilePath $venvPy -Arguments @("-m", "pip", "--version")) -eq 0)
}

function Get-TauriBundleConfig([string]$RepoDir) {
    $confPath = Join-Path $RepoDir "src-tauri\tauri.conf.json"
    if (-not (Test-Path $confPath)) {
        throw "Tauri configuration file not found at '$confPath'."
    }
    $conf = Get-Content -Path $confPath -Raw -Encoding UTF8 | ConvertFrom-Json
    $externalBin = @()
    if ($conf.bundle -and $conf.bundle.externalBin) {
        $externalBin = @($conf.bundle.externalBin | ForEach-Object { $_.ToString() })
    }
    $webviewMode = "downloadBootstrapper"
    if ($conf.bundle -and $conf.bundle.windows -and $conf.bundle.windows.webviewInstallMode) {
        $modeObj = $conf.bundle.windows.webviewInstallMode
        if ($modeObj -is [string]) {
            $webviewMode = $modeObj
        }
        elseif ($modeObj.type) {
            $webviewMode = $modeObj.type.ToString()
        }
    }
    return [pscustomobject]@{
        ProductName        = [string]$conf.productName
        Version            = [string]$conf.version
        BundleActive       = [bool]($conf.bundle -and $conf.bundle.active)
        ExternalBin        = $externalBin
        RequiresSidecar    = ($externalBin -contains "binaries/backend-sidecar")
        WebViewInstallMode = $webviewMode
    }
}

function Test-FreshArtifact {
    param(
        [string]$Path,
        [datetime]$MinTimestamp,
        [int]$MinBytes = 1024
    )
    if ([string]::IsNullOrWhiteSpace($Path) -or -not (Test-Path $Path -PathType Leaf)) {
        return $false
    }
    $item = Get-Item $Path
    return ($item.Length -gt $MinBytes) -and ($item.LastWriteTime -ge $MinTimestamp)
}

function Find-FreshTauriInstallers {
    param(
        [string]$RepoDir,
        [string]$ProductName,
        [string]$Version,
        [datetime]$BuildStartTime
    )
    $nsisDir = Join-Path $RepoDir "src-tauri\target\release\bundle\nsis"
    $msiDir  = Join-Path $RepoDir "src-tauri\target\release\bundle\msi"

    $nsis = Get-ChildItem -Path $nsisDir -Filter "*.exe" -ErrorAction SilentlyContinue |
            Where-Object {
                $_.LastWriteTime -ge $BuildStartTime -and
                $_.Length -gt 1024 -and
                ($_.Name -like "${ProductName}_${Version}_*" -or $_.Name -like "${ProductName}*")
            } |
            Sort-Object LastWriteTime -Descending |
            Select-Object -First 1

    $msi = Get-ChildItem -Path $msiDir -Filter "*.msi" -ErrorAction SilentlyContinue |
           Where-Object {
               $_.LastWriteTime -ge $BuildStartTime -and
               $_.Length -gt 1024 -and
               ($_.Name -like "${ProductName}_${Version}_*" -or $_.Name -like "${ProductName}*")
           } |
           Sort-Object LastWriteTime -Descending |
           Select-Object -First 1

    return [pscustomobject]@{
        Nsis = $nsis
        Msi  = $msi
    }
}

function Resolve-InstallerExitCode {
    param(
        [int]$ExitCode,
        [ValidateSet("MSI", "NSIS")][string]$InstallerType
    )
    if ($ExitCode -eq 0) {
        return "Success"
    }
    if ($ExitCode -eq 3010) {
        return "SuccessRebootRequired"
    }
    if ($InstallerType -eq "MSI" -and $ExitCode -eq 1641) {
        return "SuccessRebootInitiated"
    }
    throw "Windows $InstallerType installer failed or was cancelled (exit code $ExitCode)."
}

function Find-InstalledSidecar {
    param(
        [string]$InstalledDir,
        [string]$Triple = ""
    )
    $names = @("backend-sidecar.exe")
    if (-not [string]::IsNullOrWhiteSpace($Triple)) {
        $names += "backend-sidecar-$Triple.exe"
    }
    else {
        $names += @("backend-sidecar-x86_64-pc-windows-msvc.exe", "backend-sidecar-aarch64-pc-windows-msvc.exe")
    }
    $dirs = @(
        $InstalledDir,
        (Join-Path $InstalledDir "binaries"),
        (Join-Path $InstalledDir "resources"),
        (Join-Path $InstalledDir "resources\binaries")
    )
    foreach ($dir in $dirs) {
        foreach ($name in $names) {
            $cand = Join-Path $dir $name
            if ((Test-Path $cand -PathType Leaf) -and ((Get-Item $cand).Length -gt 1024)) {
                return $cand
            }
        }
    }
    return $null
}

function Test-CloneDestination([string]$TargetDir) {
    if ([string]::IsNullOrWhiteSpace($TargetDir)) {
        return "InvalidEmpty"
    }
    if (Test-Path $TargetDir -PathType Leaf) {
        return "ExistingFile"
    }
    if (Test-Path $TargetDir -PathType Container) {
        if ((Test-Path (Join-Path $TargetDir ".git")) -and (Test-RepoRoot $TargetDir)) {
            return "ExistingIdeaReGenRepo"
        }
        $existingItems = Get-ChildItem -Path $TargetDir -Force -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($existingItems) {
            return "NonEmptyOtherDirectory"
        }
        return "EmptyDirectory"
    }
    return "DoesNotExist"
}

function Find-InstalledWindowsExecutable {
    param(
        [string]$AppName = "IdeaReGen"
    )
    # 1. Inspect Windows Uninstall registry entries first for exact install path
    $uninstallRoots = @(
        "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*",
        "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*",
        "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*"
    )
    foreach ($root in $uninstallRoots) {
        $items = Get-ItemProperty -Path $root -ErrorAction SilentlyContinue |
                 Where-Object { $_.DisplayName -and $_.DisplayName -like "*$AppName*" }
        foreach ($item in $items) {
            $dirsToCheck = @()
            if ($item.InstallLocation) {
                $dirsToCheck += $item.InstallLocation.Trim('"')
            }
            if ($item.DisplayIcon) {
                $iconExe = ($item.DisplayIcon -split ",")[0].Trim('"')
                if ((Test-Path $iconExe) -and ($iconExe -like "*.exe")) {
                    return $iconExe
                }
                if ($iconExe) {
                    $dirsToCheck += Split-Path $iconExe -Parent
                }
            }
            if ($item.UninstallString) {
                $uninstPath = ($item.UninstallString -split '"')[1]
                if (-not $uninstPath) {
                    $uninstPath = ($item.UninstallString -split '\s+')[0]
                }
                if ($uninstPath) {
                    $dirsToCheck += Split-Path $uninstPath -Parent
                }
            }
            foreach ($dir in $dirsToCheck) {
                if (-not [string]::IsNullOrWhiteSpace($dir)) {
                    foreach ($exeName in @("$AppName.exe", "$($AppName.ToLower()).exe")) {
                        $cand = Join-Path $dir $exeName
                        if (Test-Path $cand) {
                            return $cand
                        }
                    }
                }
            }
        }
    }

    # 2. Fallback to standard Windows per-user and per-machine install directories (never repo target/release)
    $standardCandidates = @(
        (Join-Path $env:LOCALAPPDATA "$AppName\IdeaReGen.exe"),
        (Join-Path $env:LOCALAPPDATA "Programs\$AppName\IdeaReGen.exe"),
        (Join-Path $env:LOCALAPPDATA "$AppName\idearegen.exe"),
        (Join-Path $env:ProgramFiles "$AppName\IdeaReGen.exe"),
        (Join-Path ${env:ProgramFiles(x86)} "$AppName\IdeaReGen.exe")
    )
    foreach ($cand in $standardCandidates) {
        if ($cand -and (Test-Path $cand)) {
            return $cand
        }
    }
    return $null
}

# ─── Main Installation Flow ────────────────────────────────────────────────────
function Invoke-IdeaReGenInstall {
    Write-Host "======================================================================" -ForegroundColor Cyan
    Write-Host "  IdeaReGen - Ideate, Research, Generate (Windows Installer)" -ForegroundColor Cyan
    Write-Host "======================================================================" -ForegroundColor Cyan

    # ─── 1. Prerequisite Verification (Fail-Fast before cloning) ───────────────
    Write-Header "1. Checking Prerequisites"

    $CurrentDir = (Get-Location).Path
    $DetectedRepoDir = $null
    if (Test-RepoRoot $CurrentDir) {
        $DetectedRepoDir = $CurrentDir
    }
    elseif ($PSScriptRoot -and (Test-RepoRoot $PSScriptRoot)) {
        $DetectedRepoDir = $PSScriptRoot
    }

    $MissingCore = $false

    # Git (required if cloning from outside repository, e.g. iwr ... | iex)
    if (-not $DetectedRepoDir) {
        if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
            Write-Err "'git' is required to clone IdeaReGen."
            Write-Host "  Install via winget: winget install Git.Git"
            $MissingCore = $true
        }
        else {
            $gitVer = (Invoke-QuietCapture -FilePath "git" -Arguments @("--version")).Output.Trim()
            Write-Ok "Git ($gitVer)"
        }
    }

    # Python >= 3.10
    $PythonExe = $null
    $PythonPrefixArgs = @()
    $PythonVersion = ""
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
        if ((Invoke-SilentExitCode -FilePath $PythonExe -Arguments ($PythonPrefixArgs + @("-m", "venv", "--help"))) -ne 0) {
            Write-Err "Python $PythonVersion found, but the 'venv' module is unavailable."
            $MissingCore = $true
        }
        else {
            if ((Invoke-SilentExitCode -FilePath $PythonExe -Arguments ($PythonPrefixArgs + @("-m", "pip", "--version"))) -ne 0) {
                if ((Invoke-SilentExitCode -FilePath $PythonExe -Arguments ($PythonPrefixArgs + @("-m", "ensurepip", "--version"))) -ne 0) {
                    Write-Err "Python $PythonVersion found, but 'pip' / 'ensurepip' is unavailable."
                    $MissingCore = $true
                }
                else {
                    Write-Ok "Python $PythonVersion ($PythonExe)"
                }
            }
            else {
                Write-Ok "Python $PythonVersion ($PythonExe)"
            }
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
        if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($NodeVerRaw)) {
            Write-Err "Failed to query Node.js version."
            $MissingCore = $true
        }
        else {
            $NodeMajor = [int]($NodeVerRaw -replace '^v(\d+)\..*$', '$1')
            if ($NodeMajor -lt 18) {
                Write-Err "Node.js $NodeVerRaw is too old; v18.0.0+ is required."
                $MissingCore = $true
            }
            else {
                $NpmVerRaw = (& npm -v).Trim()
                if ($LASTEXITCODE -ne 0) {
                    Write-Err "Failed to query npm version."
                    $MissingCore = $true
                }
                else {
                    Write-Ok "Node.js $NodeVerRaw & npm $NpmVerRaw"
                }
            }
        }
    }

    # Rust & Cargo
    if (-not (Get-Command rustc -ErrorAction SilentlyContinue) -or -not (Get-Command cargo -ErrorAction SilentlyContinue)) {
        Write-Err "Rust & Cargo are required to compile the Tauri desktop shell."
        Write-Host "  Install via winget: winget install Rustlang.Rustup  (or https://rustup.rs/)"
        $MissingCore = $true
    }
    else {
        $rustcOut = (& rustc --version)
        if ($LASTEXITCODE -ne 0) {
            Write-Err "rustc failed to execute."
            $MissingCore = $true
        }
        else {
            $null = & cargo --version
            if ($LASTEXITCODE -ne 0) {
                Write-Err "cargo failed to execute."
                $MissingCore = $true
            }
            else {
                $RustVer = ($rustcOut -split '\s+')[1]
                Write-Ok "Rust $RustVer & Cargo"
            }
        }
    }

    # Visual Studio C++ Build Tools (actual compiler + Windows SDK verification)
    if (-not (Initialize-MsvcEnvironment)) {
        Write-Err "Usable Visual Studio C++ Build Tools (cl.exe, link.exe, and Windows SDK) are required for Tauri."
        Write-Host "  Install via winget: winget install Microsoft.VisualStudio.2022.BuildTools --override `"--quiet --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended`""
        $MissingCore = $true
    }
    else {
        Write-Ok "Visual Studio C++ Build Tools (MSVC compiler verified)"
    }

    if ($MissingCore) {
        throw "Prerequisite check failed. Install the missing dependencies above and re-run install.ps1."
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

    # ─── 2. Locate or Clone Repository ─────────────────────────────────────────
    Write-Header "2. Locating IdeaReGen Repository"

    $RepoDir = $DetectedRepoDir
    if (-not $RepoDir) {
        Write-Info "Not currently inside an IdeaReGen repository clone."
        $DefaultCloneDir = Join-Path $CurrentDir "IdeaReGen"
        while ($true) {
            $CloneDir = Read-PromptDefault "Enter directory to clone IdeaReGen into" $DefaultCloneDir
            $destState = Test-CloneDestination $CloneDir
            if ($destState -eq "ExistingIdeaReGenRepo") {
                Write-Info "Found existing IdeaReGen clone at $CloneDir"
                $RepoDir = $CloneDir
                break
            }
            elseif ($destState -eq "ExistingFile") {
                Write-WarnMsg "Destination '$CloneDir' is an existing file, not a directory. Choose a different path."
                continue
            }
            elseif ($destState -eq "NonEmptyOtherDirectory") {
                Write-WarnMsg "Directory '$CloneDir' already exists and is not empty (and is not an IdeaReGen repository). Choose an empty or new directory."
                continue
            }
            elseif ($destState -eq "InvalidEmpty") {
                Write-WarnMsg "Clone destination cannot be empty."
                continue
            }
            else {
                Write-Info "Cloning $RepoUrl into $CloneDir..."
                Invoke-Checked -FilePath "git" -Arguments @("clone", $RepoUrl, $CloneDir) -FailureMessage "git clone failed"
                if (-not (Test-RepoRoot $CloneDir)) {
                    throw "Cloned repository at '$CloneDir' is missing expected IdeaReGen files."
                }
                $RepoDir = $CloneDir
                break
            }
        }
    }

    Set-Location $RepoDir
    Write-Ok "Using repository at: $RepoDir"

    $TauriConfig = Get-TauriBundleConfig -RepoDir $RepoDir
    $AppName = if (-not [string]::IsNullOrWhiteSpace($TauriConfig.ProductName)) { $TauriConfig.ProductName } else { "IdeaReGen" }
    if (-not $TauriConfig.BundleActive) {
        throw "Tauri bundling is disabled (bundle.active = false) in src-tauri\tauri.conf.json."
    }

    # WebView2 Runtime check aligned with src-tauri/tauri.conf.json bundle.windows.webviewInstallMode
    $WebView2Ver = Test-WebView2Installed
    if ($WebView2Ver) {
        Write-Ok "Microsoft Edge WebView2 Runtime ($WebView2Ver)"
    }
    elseif ($TauriConfig.WebViewInstallMode -eq "skip") {
        throw "WebView2 Runtime is not installed and tauri.conf.json sets webviewInstallMode='skip'. Install via: winget install Microsoft.EdgeWebView2Runtime"
    }
    else {
        Write-WarnMsg "WebView2 Runtime not detected yet. Tauri config mode '$($TauriConfig.WebViewInstallMode)' will bootstrap it during setup, or install manually: winget install Microsoft.EdgeWebView2Runtime"
    }

    # ─── 3. Interactive .env Configuration Wizard ──────────────────────────────
    Write-Header "3. Configuring Environment Variables (.env)"

    $RepoEnvPath = Join-Path $RepoDir "backend\.env"
    # Matches backend/app/core/config.py _resolve_persistent_root()
    $LocalAppDataRoot = if ([string]::IsNullOrWhiteSpace($env:LOCALAPPDATA)) {
        Join-Path $HOME "AppData\Local"
    }
    else {
        $env:LOCALAPPDATA
    }
    $PersistentDir = Join-Path $LocalAppDataRoot "IdeaReGen"
    $PersistentEnvPath = Join-Path $PersistentDir ".env"

    if (-not (Test-Path $PersistentDir)) {
        New-Item -ItemType Directory -Path $PersistentDir -Force | Out-Null
    }

    # Defaults matching backend/app/core/config.py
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

    $RepoEnvExists = Test-Path $RepoEnvPath
    $PersistentEnvExists = Test-Path $PersistentEnvPath
    $LoadedEnvMap = @{}
    if ($PersistentEnvExists) {
        $LoadedEnvMap = Parse-EnvFile $PersistentEnvPath
    }
    elseif ($RepoEnvExists) {
        $LoadedEnvMap = Parse-EnvFile $RepoEnvPath
    }

    if ($LoadedEnvMap.Count -gt 0) {
        if ($LoadedEnvMap["LLM_BACKEND"])              { $LlmBackend = $LoadedEnvMap["LLM_BACKEND"].Trim().ToLower() }
        if ($LoadedEnvMap["OLLAMA_BASE_URL"])          { $OllamaBaseUrl = $LoadedEnvMap["OLLAMA_BASE_URL"].Trim().TrimEnd("/") }
        if ($LoadedEnvMap["LOCAL_TEXT_MODEL"])         { $OllamaChatModel = $LoadedEnvMap["LOCAL_TEXT_MODEL"].Trim() }
        elseif ($LoadedEnvMap["OLLAMA_CHAT_MODEL"])    { $OllamaChatModel = $LoadedEnvMap["OLLAMA_CHAT_MODEL"].Trim() }
        if ($LoadedEnvMap["LOCAL_VISION_MODEL"])       { $OllamaVisionModel = $LoadedEnvMap["LOCAL_VISION_MODEL"].Trim() }
        elseif ($LoadedEnvMap["OLLAMA_VISION_MODEL"])  { $OllamaVisionModel = $LoadedEnvMap["OLLAMA_VISION_MODEL"].Trim() }
        if ($LoadedEnvMap["OLLAMA_NUM_CTX"])           { $OllamaNumCtx = $LoadedEnvMap["OLLAMA_NUM_CTX"].Trim() }
        if ($LoadedEnvMap["OLLAMA_NUM_THREAD"])        { $OllamaNumThread = $LoadedEnvMap["OLLAMA_NUM_THREAD"].Trim() }
        if ($LoadedEnvMap["OLLAMA_KEEP_ALIVE"])        { $OllamaKeepAlive = $LoadedEnvMap["OLLAMA_KEEP_ALIVE"].Trim() }
        if ($LoadedEnvMap["GEMINI_API_KEY"])           { $GeminiApiKey = $LoadedEnvMap["GEMINI_API_KEY"].Trim() }
        if ($LoadedEnvMap["GEMINI_CHAT_MODEL"])        { $GeminiChatModel = $LoadedEnvMap["GEMINI_CHAT_MODEL"].Trim() }
        if ($LoadedEnvMap["GEMINI_VISION_MODEL"])      { $GeminiVisionModel = $LoadedEnvMap["GEMINI_VISION_MODEL"].Trim() }
        if ($LoadedEnvMap["GROQ_API_KEY"])             { $GroqApiKey = $LoadedEnvMap["GROQ_API_KEY"].Trim() }
        if ($LoadedEnvMap["GROQ_MODEL"])               { $GroqModel = $LoadedEnvMap["GROQ_MODEL"].Trim() }
        if ($LoadedEnvMap["SEMANTIC_SCHOLAR_API_KEY"]) { $SemanticScholarApiKey = $LoadedEnvMap["SEMANTIC_SCHOLAR_API_KEY"].Trim() }
        if ($LoadedEnvMap["HF_TOKEN"])                 { $HfToken = $LoadedEnvMap["HF_TOKEN"].Trim() }
        if ($LoadedEnvMap["BACKEND_HOST"])             { $BackendHost = $LoadedEnvMap["BACKEND_HOST"].Trim() }
        if ($LoadedEnvMap["BACKEND_PORT"])             { $BackendPort = $LoadedEnvMap["BACKEND_PORT"].Trim() }
    }

    $ConfigureEnv = $true
    if ($RepoEnvExists -or $PersistentEnvExists) {
        Write-Info "Existing configuration detected:"
        if ($RepoEnvExists)       { Write-Host "  - $RepoEnvPath" }
        if ($PersistentEnvExists) { Write-Host "  - $PersistentEnvPath" }

        if (-not (Read-YesNo "Do you want to reconfigure and overwrite .env?" $false)) {
            $ConfigureEnv = $false
            if ($RepoEnvExists -and (-not $PersistentEnvExists)) {
                Copy-Item $RepoEnvPath $PersistentEnvPath -Force
                Set-PrivateFileAcl $RepoEnvPath
                Set-PrivateFileAcl $PersistentEnvPath
                Write-Ok "Synced $RepoEnvPath -> $PersistentEnvPath"
            }
            elseif ($PersistentEnvExists -and (-not $RepoEnvExists)) {
                Copy-Item $PersistentEnvPath $RepoEnvPath -Force
                Set-PrivateFileAcl $PersistentEnvPath
                Set-PrivateFileAcl $RepoEnvPath
                Write-Ok "Synced $PersistentEnvPath -> $RepoEnvPath"
            }
            elseif (-not (Test-FilesIdentical $RepoEnvPath $PersistentEnvPath)) {
                Write-WarnMsg "Existing .env files differ between repo and persistent app directory."
                Write-Host "  1) Keep both files untouched (use persistent .env for runtime)"
                Write-Host "  2) Sync persistent .env -> backend\.env (backs up backend\.env)"
                Write-Host "  3) Sync backend\.env -> persistent .env (backs up persistent .env)"
                Write-Host "  4) Reconfigure .env interactively now"
                while ($true) {
                    $syncChoice = Read-Host "Select option [1-4, default 1]"
                    if ([string]::IsNullOrWhiteSpace($syncChoice) -or $syncChoice.Trim() -eq "1") {
                        Set-PrivateFileAcl $RepoEnvPath
                        Set-PrivateFileAcl $PersistentEnvPath
                        Write-Ok "Kept both existing .env files untouched."
                        break
                    }
                    elseif ($syncChoice.Trim() -eq "2") {
                        $bakPath = Backup-EnvFile $RepoEnvPath
                        Copy-Item $PersistentEnvPath $RepoEnvPath -Force
                        Set-PrivateFileAcl $RepoEnvPath
                        Set-PrivateFileAcl $PersistentEnvPath
                        Write-Ok "Synced persistent .env -> backend\.env (secured backup: $bakPath)"
                        break
                    }
                    elseif ($syncChoice.Trim() -eq "3") {
                        $bakPath = Backup-EnvFile $PersistentEnvPath
                        Copy-Item $RepoEnvPath $PersistentEnvPath -Force
                        Set-PrivateFileAcl $RepoEnvPath
                        Set-PrivateFileAcl $PersistentEnvPath
                        $LoadedEnvMap = Parse-EnvFile $PersistentEnvPath
                        if ($LoadedEnvMap["LLM_BACKEND"])              { $LlmBackend = $LoadedEnvMap["LLM_BACKEND"].Trim().ToLower() }
                        if ($LoadedEnvMap["OLLAMA_BASE_URL"])          { $OllamaBaseUrl = $LoadedEnvMap["OLLAMA_BASE_URL"].Trim().TrimEnd("/") }
                        if ($LoadedEnvMap["LOCAL_TEXT_MODEL"])         { $OllamaChatModel = $LoadedEnvMap["LOCAL_TEXT_MODEL"].Trim() }
                        elseif ($LoadedEnvMap["OLLAMA_CHAT_MODEL"])    { $OllamaChatModel = $LoadedEnvMap["OLLAMA_CHAT_MODEL"].Trim() }
                        if ($LoadedEnvMap["LOCAL_VISION_MODEL"])       { $OllamaVisionModel = $LoadedEnvMap["LOCAL_VISION_MODEL"].Trim() }
                        elseif ($LoadedEnvMap["OLLAMA_VISION_MODEL"])  { $OllamaVisionModel = $LoadedEnvMap["OLLAMA_VISION_MODEL"].Trim() }
                        if ($LoadedEnvMap["OLLAMA_NUM_CTX"])           { $OllamaNumCtx = $LoadedEnvMap["OLLAMA_NUM_CTX"].Trim() }
                        if ($LoadedEnvMap["OLLAMA_NUM_THREAD"])        { $OllamaNumThread = $LoadedEnvMap["OLLAMA_NUM_THREAD"].Trim() }
                        if ($LoadedEnvMap["OLLAMA_KEEP_ALIVE"])        { $OllamaKeepAlive = $LoadedEnvMap["OLLAMA_KEEP_ALIVE"].Trim() }
                        if ($LoadedEnvMap["GEMINI_API_KEY"])           { $GeminiApiKey = $LoadedEnvMap["GEMINI_API_KEY"].Trim() }
                        if ($LoadedEnvMap["GEMINI_CHAT_MODEL"])        { $GeminiChatModel = $LoadedEnvMap["GEMINI_CHAT_MODEL"].Trim() }
                        if ($LoadedEnvMap["GEMINI_VISION_MODEL"])      { $GeminiVisionModel = $LoadedEnvMap["GEMINI_VISION_MODEL"].Trim() }
                        if ($LoadedEnvMap["GROQ_API_KEY"])             { $GroqApiKey = $LoadedEnvMap["GROQ_API_KEY"].Trim() }
                        if ($LoadedEnvMap["GROQ_MODEL"])               { $GroqModel = $LoadedEnvMap["GROQ_MODEL"].Trim() }
                        if ($LoadedEnvMap["SEMANTIC_SCHOLAR_API_KEY"]) { $SemanticScholarApiKey = $LoadedEnvMap["SEMANTIC_SCHOLAR_API_KEY"].Trim() }
                        if ($LoadedEnvMap["HF_TOKEN"])                 { $HfToken = $LoadedEnvMap["HF_TOKEN"].Trim() }
                        if ($LoadedEnvMap["BACKEND_HOST"])             { $BackendHost = $LoadedEnvMap["BACKEND_HOST"].Trim() }
                        if ($LoadedEnvMap["BACKEND_PORT"])             { $BackendPort = $LoadedEnvMap["BACKEND_PORT"].Trim() }
                        Write-Ok "Synced backend\.env -> persistent .env (secured backup: $bakPath)"
                        break
                    }
                    elseif ($syncChoice.Trim() -eq "4") {
                        $ConfigureEnv = $true
                        break
                    }
                    Write-WarnMsg "Please choose 1, 2, 3, or 4."
                }
            }
            else {
                Set-PrivateFileAcl $RepoEnvPath
                Set-PrivateFileAcl $PersistentEnvPath
                Write-Ok "Keeping existing .env configuration (LLM_BACKEND=$LlmBackend)."
            }

            # Validate the effective preserved persistent .env configuration
            if (-not $ConfigureEnv) {
                try {
                    Assert-ValidEnvConfig `
                        -LlmBackend $LlmBackend -OllamaBaseUrl $OllamaBaseUrl `
                        -OllamaChatModel $OllamaChatModel -OllamaVisionModel $OllamaVisionModel `
                        -OllamaNumCtx $OllamaNumCtx -OllamaNumThread $OllamaNumThread -OllamaKeepAlive $OllamaKeepAlive `
                        -GeminiApiKey $GeminiApiKey -GeminiChatModel $GeminiChatModel -GeminiVisionModel $GeminiVisionModel `
                        -GroqApiKey $GroqApiKey -GroqModel $GroqModel -BackendPort $BackendPort
                    Write-Ok "Validated preserved .env configuration ($PersistentEnvPath)"
                }
                catch {
                    Write-WarnMsg "Preserved configuration at '$PersistentEnvPath' failed validation: $($_.Exception.Message)"
                    if (Read-YesNo "Reconfigure .env interactively now?" $true) {
                        $ConfigureEnv = $true
                    }
                    else {
                        throw "Cannot proceed with invalid .env configuration at '$PersistentEnvPath'."
                    }
                }
            }
        }
    }

    if ($ConfigureEnv) {
        Write-Host ""
        Write-Host "Choose your primary LLM inference mode:"
        Write-Host "  1) local  - 100% offline & private via Ollama (recommended for privacy)"
        Write-Host "  2) cloud  - Google Gemini / Groq APIs (fastest, requires API key)"
        $defaultModeNum = if ($LlmBackend -eq "cloud") { "2" } else { "1" }
        while ($true) {
            $modeChoice = Read-Host "Select mode [1 or 2, default $defaultModeNum]"
            if ([string]::IsNullOrWhiteSpace($modeChoice)) {
                $modeChoice = $defaultModeNum
            }
            $modeNorm = $modeChoice.Trim().ToLower()
            if ($modeNorm -in @("1", "local")) {
                $LlmBackend = "local"
                break
            }
            elseif ($modeNorm -in @("2", "cloud")) {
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
            $OllamaBaseUrl = (Read-ValidatedInput -Prompt "  Ollama Base URL" -DefaultValue $OllamaBaseUrl `
                -Validator ${function:Test-ValidHttpUrl} `
                -ErrorMessage "Please enter a valid http:// or https:// URL without spaces.").TrimEnd("/")
            $OllamaChatModel = Read-ValidatedInput -Prompt "  Local Chat/Text Model" -DefaultValue $OllamaChatModel `
                -Validator ${function:Test-ValidModelName} `
                -ErrorMessage "Model name cannot be empty, contain spaces, or start with 'your_'."
            $OllamaVisionModel = Read-ValidatedInput -Prompt "  Local Vision Model" -DefaultValue $OllamaVisionModel `
                -Validator ${function:Test-ValidModelName} `
                -ErrorMessage "Vision model name cannot be empty, contain spaces, or start with 'your_'."
            $OllamaNumCtx = Read-ValidatedInput -Prompt "  Context Window (num_ctx)" -DefaultValue $OllamaNumCtx `
                -Validator ${function:Test-ValidPositiveInt} `
                -ErrorMessage "Context window must be a positive integer."
            $OllamaNumThread = Read-ValidatedInput -Prompt "  CPU Threads (num_thread)" -DefaultValue $OllamaNumThread `
                -Validator ${function:Test-ValidPositiveInt} `
                -ErrorMessage "CPU threads must be a positive integer."
            $OllamaKeepAlive = Read-ValidatedInput -Prompt "  Keep-Alive Window (e.g. 60s, 5m, 0, -1)" -DefaultValue $OllamaKeepAlive `
                -Validator ${function:Test-ValidKeepAlive} `
                -ErrorMessage "Enter a valid keep-alive duration (e.g. 60s, 5m, 1h, 0, or -1)."

            if (Read-YesNo "Also configure optional Cloud API fallback keys (Gemini/Groq)?" $false) {
                $ConfigureCloud = $true
            }
        }
        else {
            $ConfigureCloud = $true
        }

        if ($ConfigureCloud) {
            Write-Host ""
            Write-Info "Configure Cloud API credentials (input is masked):"
            while ($true) {
                while ($true) {
                    $GeminiApiKey = Read-SecretWithExisting "  Google Gemini API Key (https://aistudio.google.com/app/apikey)" $GeminiApiKey
                    if ([string]::IsNullOrWhiteSpace($GeminiApiKey)) {
                        break
                    }
                    if (-not (Test-ValidGeminiKey $GeminiApiKey)) {
                        Write-WarnMsg "Gemini API key looks invalid (must be >10 characters, no spaces, and not a placeholder)."
                        $GeminiApiKey = ""
                        continue
                    }
                    $GeminiChatModel = Read-ValidatedInput -Prompt "  Gemini Chat Model" -DefaultValue $GeminiChatModel `
                        -Validator ${function:Test-ValidModelName} `
                        -ErrorMessage "Gemini chat model cannot be empty, contain spaces, or start with 'your_'."
                    $GeminiVisionModel = Read-ValidatedInput -Prompt "  Gemini Vision Model" -DefaultValue $GeminiVisionModel `
                        -Validator ${function:Test-ValidModelName} `
                        -ErrorMessage "Gemini vision model cannot be empty, contain spaces, or start with 'your_'."
                    break
                }

                while ($true) {
                    $GroqApiKey = Read-SecretWithExisting "  Groq API Key (optional fallback, https://console.groq.com/keys)" $GroqApiKey
                    if ([string]::IsNullOrWhiteSpace($GroqApiKey)) {
                        break
                    }
                    if (-not (Test-ValidGroqKey $GroqApiKey)) {
                        Write-WarnMsg "Groq API key looks invalid (must start with 'gsk_', >10 chars, and contain no spaces)."
                        $GroqApiKey = ""
                        continue
                    }
                    $GroqModel = Read-ValidatedInput -Prompt "  Groq Model" -DefaultValue $GroqModel `
                        -Validator ${function:Test-ValidModelName} `
                        -ErrorMessage "Groq model cannot be empty, contain spaces, or start with 'your_'."
                    break
                }

                $hasGemini = Test-ValidGeminiKey $GeminiApiKey
                $hasGroq   = Test-ValidGroqKey $GroqApiKey
                if ($LlmBackend -eq "cloud" -and (-not $hasGemini) -and (-not $hasGroq)) {
                    Write-WarnMsg "Cloud mode requires at least one valid Gemini or Groq API key."
                    if (Read-YesNo "Switch primary mode to 'local' (Ollama) instead?" $false) {
                        $LlmBackend = "local"
                        Write-Info "Switched LLM_BACKEND to 'local'. Configuring Ollama settings:"
                        $OllamaBaseUrl = (Read-ValidatedInput -Prompt "  Ollama Base URL" -DefaultValue $OllamaBaseUrl `
                            -Validator ${function:Test-ValidHttpUrl} `
                            -ErrorMessage "Please enter a valid http:// or https:// URL without spaces.").TrimEnd("/")
                        $OllamaChatModel = Read-ValidatedInput -Prompt "  Local Chat/Text Model" -DefaultValue $OllamaChatModel `
                            -Validator ${function:Test-ValidModelName} `
                            -ErrorMessage "Model name cannot be empty, contain spaces, or start with 'your_'."
                        $OllamaVisionModel = Read-ValidatedInput -Prompt "  Local Vision Model" -DefaultValue $OllamaVisionModel `
                            -Validator ${function:Test-ValidModelName} `
                            -ErrorMessage "Vision model name cannot be empty, contain spaces, or start with 'your_'."
                        $OllamaNumCtx = Read-ValidatedInput -Prompt "  Context Window (num_ctx)" -DefaultValue $OllamaNumCtx `
                            -Validator ${function:Test-ValidPositiveInt} `
                            -ErrorMessage "Context window must be a positive integer."
                        $OllamaNumThread = Read-ValidatedInput -Prompt "  CPU Threads (num_thread)" -DefaultValue $OllamaNumThread `
                            -Validator ${function:Test-ValidPositiveInt} `
                            -ErrorMessage "CPU threads must be a positive integer."
                        $OllamaKeepAlive = Read-ValidatedInput -Prompt "  Keep-Alive Window (e.g. 60s, 5m, 0, -1)" -DefaultValue $OllamaKeepAlive `
                            -Validator ${function:Test-ValidKeepAlive} `
                            -ErrorMessage "Enter a valid keep-alive duration (e.g. 60s, 5m, 1h, 0, or -1)."
                        break
                    }
                    continue
                }
                break
            }
        }

        Write-Host ""
        Write-Info "Optional research & model-hub tokens (press Enter to skip/keep):"
        $SemanticScholarApiKey = Read-SecretWithExisting "  Semantic Scholar API Key (optional)" $SemanticScholarApiKey
        $HfToken               = Read-SecretWithExisting "  HuggingFace Token (optional)" $HfToken

        Write-Host ""
        $BackendPort = Read-ValidatedInput -Prompt "Backend API Port (1-65535)" -DefaultValue $BackendPort `
            -Validator ${function:Test-ValidPort} `
            -ErrorMessage "Backend port must be an integer between 1 and 65535."

        # Final pre-write validation
        Assert-ValidEnvConfig `
            -LlmBackend $LlmBackend -OllamaBaseUrl $OllamaBaseUrl `
            -OllamaChatModel $OllamaChatModel -OllamaVisionModel $OllamaVisionModel `
            -OllamaNumCtx $OllamaNumCtx -OllamaNumThread $OllamaNumThread -OllamaKeepAlive $OllamaKeepAlive `
            -GeminiApiKey $GeminiApiKey -GeminiChatModel $GeminiChatModel -GeminiVisionModel $GeminiVisionModel `
            -GroqApiKey $GroqApiKey -GroqModel $GroqModel -BackendPort $BackendPort

        $null = Backup-EnvFile $RepoEnvPath
        $null = Backup-EnvFile $PersistentEnvPath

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

        Write-Ok "Wrote secure .env (UTF-8 no BOM, current-user ACL) to:"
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

    # ─── 4. Python Virtual Environment & Backend Sidecar Build ─────────────────
    Write-Header "4. Setting Up Python Environment & Building Backend Sidecar"

    $VenvDir = Join-Path $RepoDir "backend\venv"
    $VenvPy = Join-Path $VenvDir "Scripts\python.exe"
    if (Test-Path $VenvDir) {
        if (-not (Test-VenvHealthy $VenvDir)) {
            Write-WarnMsg "Existing virtual environment at '$VenvDir' is incomplete, corrupted, or uses Python < 3.10. Recreating..."
            Remove-Item -Path $VenvDir -Recurse -Force
        }
        else {
            Write-Ok "Verified existing Python 3.10+ virtual environment at backend\venv"
        }
    }

    if (-not (Test-Path $VenvPy)) {
        Write-Info "Creating Python virtual environment at backend\venv..."
        $venvArgs = @() + $PythonPrefixArgs + @("-m", "venv", $VenvDir)
        Invoke-Checked -FilePath $PythonExe -Arguments $venvArgs -FailureMessage "Failed to create Python virtual environment"
        if (-not (Test-VenvHealthy $VenvDir)) {
            Write-Err "Created virtual environment at '$VenvDir' failed health verification."
            exit 1
        }
    }

    Write-Info "Installing backend Python dependencies (this may take a few minutes)..."
    Invoke-Checked -FilePath $VenvPy -Arguments @("-m", "pip", "install", "--upgrade", "pip") -FailureMessage "Failed to upgrade pip"
    Invoke-Checked -FilePath $VenvPy -Arguments @("-m", "pip", "install", "-r", (Join-Path $RepoDir "backend\requirements.txt")) -FailureMessage "Failed to install backend/requirements.txt"
    Invoke-Checked -FilePath $VenvPy -Arguments @("-m", "pip", "install", "pyinstaller") -FailureMessage "Failed to install pyinstaller"
    Invoke-Checked -FilePath $VenvPy -Arguments @("-c", "import PyInstaller, fastapi, uvicorn") -FailureMessage "Backend Python environment verification failed"

    # Determine Rust host triple and prepare sidecar directory matching src-tauri/tauri.conf.json (binaries/backend-sidecar)
    $rustcVv = & rustc -vV
    if ($LASTEXITCODE -ne 0) {
        Write-Err "Failed to query Rust host triple via 'rustc -vV'."
        exit 1
    }
    $TripleLine = $rustcVv | Where-Object { $_ -like "host:*" } | Select-Object -First 1
    $Triple = ($TripleLine -replace '^host:\s*', '').Trim()
    if ([string]::IsNullOrWhiteSpace($Triple)) {
        Write-Err "Could not parse Rust host target triple from 'rustc -vV'."
        exit 1
    }

    $SidecarDir = Join-Path $RepoDir "src-tauri\binaries"
    if (-not (Test-Path $SidecarDir)) {
        New-Item -ItemType Directory -Path $SidecarDir -Force | Out-Null
    }

    $SidecarPath = Join-Path $SidecarDir "backend-sidecar-$Triple.exe"
    if (Test-Path $SidecarPath) {
        Remove-Item -Path $SidecarPath -Force
    }
    $sidecarBuildStart = (Get-Date).AddSeconds(-1)

    Write-Info "Packaging FastAPI backend sidecar with PyInstaller ($Triple)..."
    Invoke-Checked -FilePath $VenvPy -Arguments @((Join-Path $RepoDir "backend\build_backend.py")) -FailureMessage "Backend sidecar build failed"

    if (-not (Test-FreshArtifact -Path $SidecarPath -MinTimestamp $sidecarBuildStart -MinBytes 1024)) {
        Write-Err "Expected freshly compiled backend sidecar binary not found or invalid at '$SidecarPath'."
        exit 1
    }
    Write-Ok "Backend sidecar built: $SidecarPath"

    # ─── 5. Frontend & Tauri Desktop Application Build ─────────────────────────
    Write-Header "5. Building Frontend & Tauri Desktop Bundle"

    Write-Info "Installing Node.js dependencies..."
    if (Test-Path (Join-Path $RepoDir "package-lock.json")) {
        Invoke-Checked -FilePath "npm" -Arguments @("ci") -FailureMessage "npm ci failed. Resolve package-lock.json synchronization issues or corrupted node_modules before retrying"
    }
    else {
        Invoke-Checked -FilePath "npm" -Arguments @("install") -FailureMessage "npm install failed"
    }

    Write-Info "Type-checking and building frontend..."
    Invoke-Checked -FilePath "npm" -Arguments @("run", "build") -FailureMessage "Frontend build failed"
    if (-not (Test-Path (Join-Path $RepoDir "dist\index.html"))) {
        Write-Err "Frontend build completed but 'dist\index.html' was not generated."
        exit 1
    }

    $tauriBuildStart = (Get-Date).AddSeconds(-1)
    Write-Info "Compiling Tauri v2 desktop bundle (this may take several minutes on first build)..."
    Invoke-Checked -FilePath "npm" -Arguments @("run", "tauri", "build") -FailureMessage "Tauri desktop build failed"

    $freshInstallers = Find-FreshTauriInstallers -RepoDir $RepoDir -ProductName $AppName -Version $TauriConfig.Version -BuildStartTime $tauriBuildStart
    $NsisInstaller = $freshInstallers.Nsis
    $MsiInstaller  = $freshInstallers.Msi
    if (-not $NsisInstaller -and -not $MsiInstaller) {
        Write-Err "Tauri build succeeded, but no freshly generated '${AppName}_$($TauriConfig.Version)' .exe (NSIS) or .msi installer artifact was found under src-tauri\target\release\bundle\."
        exit 1
    }
    Write-Ok "Tauri desktop build completed."

    # ─── 6. Windows Installer Execution & Native OS Shortcuts ──────────────────
    Write-Header "6. Installing IdeaReGen & Registering Native Shortcuts"

    $installerOutcome = "Success"
    if ($NsisInstaller) {
        Write-Info "Launching NSIS installer: $($NsisInstaller.FullName)"
        $instProc = Start-Process -FilePath $NsisInstaller.FullName -Wait -PassThru
        $installerOutcome = Resolve-InstallerExitCode -ExitCode $instProc.ExitCode -InstallerType "NSIS"
    }
    elseif ($MsiInstaller) {
        Write-Info "Launching MSI installer: $($MsiInstaller.FullName)"
        $instProc = Start-Process -FilePath "msiexec.exe" -ArgumentList "/i `"$($MsiInstaller.FullName)`"" -Wait -PassThru
        $installerOutcome = Resolve-InstallerExitCode -ExitCode $instProc.ExitCode -InstallerType "MSI"
    }

    if ($installerOutcome -eq "SuccessRebootRequired") {
        Write-WarnMsg "Installation succeeded, but a Windows restart is required to complete setup."
    }
    elseif ($installerOutcome -eq "SuccessRebootInitiated") {
        Write-WarnMsg "Installation succeeded and Windows has initiated a restart."
    }

    # Locate actual installed executable (never fall back to src-tauri/target/release)
    $InstalledExe = Find-InstalledWindowsExecutable -AppName $AppName
    if (-not $InstalledExe -or -not (Test-Path $InstalledExe)) {
        Write-Err "Installation completed, but installed IdeaReGen.exe could not be located in Uninstall registry or standard install directories."
        exit 1
    }
    Write-Ok "Verified installed executable: $InstalledExe"

    $InstalledDir = Split-Path $InstalledExe -Parent
    $InstalledSidecar = Find-InstalledSidecar -InstalledDir $InstalledDir -Triple $Triple
    if ($TauriConfig.RequiresSidecar -and -not $InstalledSidecar) {
        Write-Err "tauri.conf.json requires externalBin 'binaries/backend-sidecar', but no valid sidecar binary was found in '$InstalledDir'."
        exit 1
    }
    elseif ($InstalledSidecar) {
        Write-Ok "Verified bundled sidecar: $InstalledSidecar"
    }

    $DesktopShortcutPath   = Join-Path ([Environment]::GetFolderPath("Desktop")) "$AppName.lnk"
    $StartMenuShortcutPath = Join-Path ([Environment]::GetFolderPath("Programs")) "$AppName.lnk"

    try {
        $WshShell = New-Object -ComObject WScript.Shell
        foreach ($shortcutPath in @($DesktopShortcutPath, $StartMenuShortcutPath)) {
            $shortcutDir = Split-Path $shortcutPath -Parent
            if (-not (Test-Path $shortcutDir)) {
                New-Item -ItemType Directory -Path $shortcutDir -Force | Out-Null
            }
            $shortcut = $WshShell.CreateShortcut($shortcutPath)
            $shortcut.TargetPath = $InstalledExe
            $shortcut.WorkingDirectory = $InstalledDir
            $shortcut.Description = "IdeaReGen - Ideate, Research, Generate"
            $shortcut.IconLocation = "$InstalledExe,0"
            $shortcut.Save()
        }
        Write-Ok "Registered Desktop shortcut:    $DesktopShortcutPath"
        Write-Ok "Registered Start Menu shortcut: $StartMenuShortcutPath"
    }
    catch {
        Write-WarnMsg "Could not create Windows shortcuts: $($_.Exception.Message)"
    }

    # ─── 7. Verification Summary & Launch ──────────────────────────────────────
    Write-Header "7. Installation Complete"
    Write-Host "  Application:    $InstalledExe"
    Write-Host "  Runtime .env:   $PersistentEnvPath"
    Write-Host "  Repo .env:      $RepoEnvPath"
    Write-Host "  Data directory: $PersistentDir"
    Write-Host ""

    if ($installerOutcome -ne "Success") {
        Write-Info "Please restart Windows before launching IdeaReGen."
    }
    elseif (Read-YesNo "Would you like to launch IdeaReGen now?" $true) {
        Write-Info "Launching IdeaReGen..."
        Start-Process -FilePath $InstalledExe
        Write-Ok "IdeaReGen launched!"
    }
    else {
        Write-Host "You can launch IdeaReGen anytime from your Desktop / Start Menu shortcut, or via:"
        Write-Host "  & `"$InstalledExe`""
    }
}

try {
    Invoke-IdeaReGenInstall
}
catch {
    Write-Err $_.Exception.Message
    if ($PSCommandPath) {
        exit 1
    }
    # When invoked via `iwr ... | iex`, avoid closing the user's interactive PowerShell session
    $global:LASTEXITCODE = 1
}
