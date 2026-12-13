# One-time setup for Windows. In PowerShell, from the project folder run:
#   powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

function Say($t) { Write-Host "`n$t" -ForegroundColor Cyan }

Say "1/5 Checking Python 3.10 or newer"
$py = $null
foreach ($cand in @(@("py", "-3"), @("python"))) {
  try {
    & $cand[0] $cand[1..9] -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" 2>$null
    if ($LASTEXITCODE -eq 0) { $py = $cand; break }
  } catch {}
}
if (-not $py) {
  Write-Host "Python 3.10+ was not found. Install it from https://www.python.org/downloads/ (tick 'Add python.exe to PATH') and run this again."
  exit 1
}
& $py[0] $py[1..9] --version

Say "2/5 Checking Node.js 20 or newer"
if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
  Write-Host "Node.js was not found. Install the LTS version from https://nodejs.org and run this again."
  exit 1
}
node --version

Say "3/5 Installing the notes engine (this can take a few minutes)"
& $py[0] $py[1..9] -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip | Out-Null
.\.venv\Scripts\python.exe -m pip install -e "engine[speech]"

Say "4/5 Downloading the speech model once (about 150 MB)"
.\.venv\Scripts\python.exe -c "from faster_whisper import WhisperModel; WhisperModel('base', device='cpu', compute_type='int8'); print('Speech model ready')"
if ($LASTEXITCODE -ne 0) { Write-Host "Could not download the speech model now. It will download on the first lecture instead." }

Say "5/5 Installing the desktop app"
Push-Location app
npm install --no-audit --no-fund
Pop-Location

Say "Checking what is ready"
.\.venv\Scripts\python.exe -m lecturenotes doctor

Write-Host @"

Setup is done. Start the app with:

    cd app
    npm start

For the best notes, sign in to Claude Code once (uses your Claude subscription):
    npm install -g @anthropic-ai/claude-code
    claude auth login
For free local notes without Claude, install Ollama from https://ollama.com and run:
    ollama pull qwen3:8b
"@
