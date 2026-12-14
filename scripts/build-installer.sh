#!/usr/bin/env bash
# Builds the Mac installer (.dmg) on this computer, the same way GitHub does.
# Needs: Python 3.10 to 3.12 and Node.js 22. Run from anywhere:
#   bash scripts/build-installer.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

say() { printf '\n== %s\n' "$1"; }

PY=""
for c in python3.12 python3.11 python3.10 python3; do
  if command -v "$c" >/dev/null 2>&1; then PY="$c"; break; fi
done
[ -n "$PY" ] || { echo "Python 3.12 is missing. Install it from https://www.python.org/downloads/"; exit 1; }
command -v npm >/dev/null 2>&1 || { echo "Node.js is missing. Install Node 22 LTS from https://nodejs.org"; exit 1; }

case "$(uname -s)" in
  Darwin) OS=mac ;;
  Linux) OS=linux ;;
  *) echo "On Windows, run scripts\\build-installer.ps1 instead."; exit 1 ;;
esac
case "$(uname -m)" in
  arm64|aarch64) ARCH=arm64 ;;
  *) ARCH=x64 ;;
esac

say "1 of 4: Python tools (in .build-venv, nothing else on your computer changes)"
"$PY" -m venv .build-venv
VPY=".build-venv/bin/python"
"$VPY" -m pip install --upgrade pip
"$VPY" -m pip install -e "engine[speech]" pyinstaller

say "2 of 4: Packing the notes engine"
rm -rf engine/dist engine/build
(cd engine/packaging && "../../$VPY" -m PyInstaller lecturenotes.spec --noconfirm --distpath ../dist --workpath ../build)
engine/dist/lecturenotes/lecturenotes doctor --json | tail -n 1
if [ "$OS" = mac ]; then
  tar -czf engine/dist/engine-bin.tgz -C engine/dist lecturenotes
fi

say "3 of 4: App parts"
(cd app && npm install --no-audit --no-fund)

say "4 of 4: Building the installer for $OS $ARCH"
(cd app && CSC_IDENTITY_AUTO_DISCOVERY=false npx electron-builder "--$OS" "--$ARCH" --publish never)

say "Done. Your installer is in: $ROOT/app/dist"
ls -1 app/dist/*.dmg app/dist/*.AppImage 2>/dev/null || true
