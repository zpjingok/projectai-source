#!/usr/bin/env bash
set -euo pipefail
PROJECT_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PYTHON="${PYTHON:-$PROJECT_ROOT/runtime/python/cpython-3.12.10-macos-aarch64-none/bin/python3.12}"
if [[ ! -x "$PYTHON" ]]; then
  echo "Project Python 3.12 is missing: $PYTHON" >&2
  echo "Install it with the project-local uv runtime, then retry." >&2
  exit 2
fi
export PYTHON
export RESEARCH_FROZEN_DATASET_COMPRESSION="${RESEARCH_FROZEN_DATASET_COMPRESSION:-1}"
exec bash "$PROJECT_ROOT/start-research-ui.sh" "$@"
