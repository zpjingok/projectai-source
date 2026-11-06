#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

COLLECTOR_PY="${PROJECT_ROOT}/runtime/venvs/collectors/bin/python"
FALLBACK_PY="${PROJECT_ROOT}/.venv/bin/python"

if [[ -x "${COLLECTOR_PY}" ]]; then
  PYTHON_BIN="${COLLECTOR_PY}"
elif [[ -x "${FALLBACK_PY}" ]]; then
  PYTHON_BIN="${FALLBACK_PY}"
else
  PYTHON_BIN="python3"
fi

echo "============================================================"
echo "📡 启动 STR-LIB-0002 (6_adaptive_depth_sync) 实时监控守护进程"
echo "解释器: ${PYTHON_BIN}"
echo "配置文件: ${SCRIPT_DIR}/config.json"
echo "状态输出: ${SCRIPT_DIR}/state/实时监控看板.md"
echo "============================================================"

exec "${PYTHON_BIN}" "${SCRIPT_DIR}/monitor_daemon.py" "$@"
