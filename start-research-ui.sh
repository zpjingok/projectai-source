#!/usr/bin/env bash
set -euo pipefail
PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PYTHON_BIN="${PYTHON:-python3.12}"
VENV="$PROJECT_ROOT/.venv"
export PIP_CACHE_DIR="$PROJECT_ROOT/.pip-cache"
export TMPDIR="$PROJECT_ROOT/.tmp"
mkdir -p "$PIP_CACHE_DIR" "$TMPDIR"

if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "Python 3.12 is required. Set PYTHON to its executable path, then run this script again." >&2
  exit 2
fi
if [[ ! -x "$VENV/bin/python" ]]; then
  "$PYTHON_BIN" -m venv "$VENV"
fi
MARKER="$VENV/.requirements-installed"
if [[ ! -f "$MARKER" || "$PROJECT_ROOT/requirements.txt" -nt "$MARKER" ]]; then
  "$VENV/bin/python" -m pip install --disable-pip-version-check -r "$PROJECT_ROOT/requirements.txt"
  : > "$MARKER"
fi
STUDY_ROOT="${RESEARCH_UI_STORAGE_ROOT:-$PROJECT_ROOT/strategy-research-v2}"
if [[ ! -f "$STUDY_ROOT/index.json" ]]; then
  echo "Research store is missing: $STUDY_ROOT/index.json" >&2
  echo "Place the authorized strategy-research-v2 workspace beside research-ui before starting the workbench." >&2
  exit 3
fi
exec "$VENV/bin/python" "$PROJECT_ROOT/research-ui/server.py" \
  --port "${RESEARCH_UI_PORT:-8780}" \
  --storage-root "$STUDY_ROOT" \
  "$@"
