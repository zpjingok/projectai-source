#!/usr/bin/env bash
set -euo pipefail
PROJECT_ROOT="$(cd -- "$(dirname -- "$0")" && pwd)"
cd "$PROJECT_ROOT"

# ZPJ 2026-11-13: one double-click starts all three services.
# 1) Tianqin collector + 2) live signal monitor (both in the background; already running = left as is),
# then 3) the workbench in this window. A collector problem must not stop the workbench from starting.
# Set NO_LIVE_SERVICES=1 to start the workbench only.
if [[ "${NO_LIVE_SERVICES:-0}" != "1" ]]; then
  echo "=== 启动后台服务：天勤采集器 + 实时监控 ==="
  "$PROJECT_ROOT/start-tianqin-live-collector.sh" || echo "⚠️ 采集器 / 实时监控启动出错（研究台照常启动）；查看: ./status-tianqin-live-collector.sh"
  echo
fi

exec "$PROJECT_ROOT/start-research-ui-mac.sh" "$@"
