# Builds the Windows installer (.exe) on this computer, the same way GitHub does.
# Needs: Python 3.10 to 3.12 and Node.js 22. Run in PowerShell:
#   powershell -ExecutionPolicy Bypass -File scripts\build-installer.ps1
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Say($m) { Write-Host ""; Write-Host "== $m" -ForegroundColor Cyan }
function Run($exe, [string[]]$a) {
  & $exe @a
  if ($LASTEXITCODE -ne 0) { throw "This step failed: $exe $($a -join ' ')" }
}

$Py = $null
foreach ($c in @("py -3.12", "py -3.11", "py -3.10", "python")) {
  $parts = $c.Split(" ")
  try {
    & $parts[0] @($parts[1..9] | Where-Object { $_ }) --version *> $null
    if ($LASTEXITCODE -eq 0) { $Py = $parts; break }
  } catch {}
}
if (-not $Py) { Write-Host "Python 3.12 is missing. Install it from https://www.python.org/downloads/ and tick 'Add python.exe to PATH'."; exit 1 }
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { Write-Host "Node.js is missing. Install Node 22 LTS from https://nodejs.org"; exit 1 }

Say "1 of 4: Python tools (in .build-venv, nothing else on your computer changes)"
Run $Py[0] (@($Py[1..9] | Where-Object { $_ }) + @("-m", "venv", ".build-venv"))
$VPy = Join-Path $Root ".build-venv\Scripts\python.exe"
Run $VPy @("-m", "pip", "install", "--upgrade", "pip")
Run $VPy @("-m", "pip", "install", "-e", "engine[speech]", "pyinstaller")

Say "2 of 4: Packing the notes engine"
Remove-Item -Recurse -Force engine\dist, engine\build -ErrorAction SilentlyContinue
Push-Location engine\packaging
Run $VPy @("-m", "PyInstaller", "lecturenotes.spec", "--noconfirm", "--distpath", "..\dist", "--workpath", "..\build")
Pop-Location
Run "engine\dist\lecturenotes\lecturenotes.exe" @("doctor", "--json") | Select-Object -Last 1

Say "3 of 4: App parts"
Push-Location app
Run "npm.cmd" @("install", "--no-audit", "--no-fund")

Say "4 of 4: Building the installer for Windows x64"
$env:CSC_IDENTITY_AUTO_DISCOVERY = "false"
Run "npx.cmd" @("electron-builder", "--win", "--x64", "--publish", "never")
Pop-Location

Say "Done. Your installer is in: $Root\app\dist"
Get-ChildItem app\dist\*.exe | ForEach-Object { $_.FullName }
