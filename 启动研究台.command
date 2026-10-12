#!/usr/bin/env bash
set -euo pipefail
PROJECT_ROOT="$(cd -- "$(dirname -- "$0")" && pwd)"
cd "$PROJECT_ROOT"
exec "$PROJECT_ROOT/start-research-ui-mac.sh" "$@"
