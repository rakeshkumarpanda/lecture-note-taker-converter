#!/usr/bin/env bash
# One-time setup for Mac (and Linux). Run from the project folder:  bash scripts/setup.sh
set -euo pipefail
cd "$(dirname "$0")/.."

say() { printf '\n\033[1m%s\033[0m\n' "$1"; }

say "1/5 Checking Python 3.10 or newer"
PY=""
for c in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)'; then PY="$c"; break; fi
done
if [ -z "$PY" ]; then
  echo "Python 3.10+ was not found. Install it from https://www.python.org/downloads/ (or: brew install python) and run this again."
  exit 1
fi
echo "Using $($PY --version)"

say "2/5 Checking Node.js 20 or newer"
if ! command -v node >/dev/null 2>&1; then
  echo "Node.js was not found. Install the LTS version from https://nodejs.org and run this again."
  exit 1
fi
node --version

say "3/5 Installing the notes engine (this can take a few minutes)"
"$PY" -m venv .venv
.venv/bin/python -m pip install --upgrade pip >/dev/null
.venv/bin/python -m pip install -e "engine[speech]"

say "4/5 Downloading the speech model once (about 150 MB)"
.venv/bin/python -c "from faster_whisper import WhisperModel; WhisperModel('base', device='cpu', compute_type='int8'); print('Speech model ready')" || \
  echo "Could not download the speech model now. It will download on the first lecture instead."

say "5/5 Installing the desktop app"
(cd app && npm install --no-audit --no-fund)

say "Checking what is ready"
.venv/bin/python -m lecturenotes doctor || true

cat <<'MSG'

Setup is done. Start the app with:

    cd app && npm start

For the best notes, sign in to Claude Code once (uses your Claude subscription):
    npm install -g @anthropic-ai/claude-code && claude auth login
For free local notes without Claude, install Ollama from https://ollama.com and run:
    ollama pull qwen3:8b
MSG
