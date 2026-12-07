#!/usr/bin/env bash
set -euo pipefail
PROJECT_ROOT="$(cd -- "$(dirname -- "$0")" && pwd)"
cd "$PROJECT_ROOT"
PYTHON="${PYTHON:-$PROJECT_ROOT/runtime/python/cpython-3.12.10-macos-aarch64-none/bin/python3.12}"
if [[ ! -x "$PYTHON" ]]; then
  echo "Project Python 3.12 is missing: $PYTHON" >&2
  exit 2
fi
export NO_OPEN_BROWSER="${NO_OPEN_BROWSER:-1}"
exec "$PYTHON" "$PROJECT_ROOT/research-ui/scripts/workbench_lifecycle.py" "$@"
