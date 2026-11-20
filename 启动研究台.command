#!/usr/bin/env bash
set -euo pipefail
PROJECT_ROOT="$(cd -- "$(dirname -- "$0")" && pwd)"
cd "$PROJECT_ROOT"

# ZPJ 2026-11-13 / 2026-11-20: 一键启动三项联动服务
# 1) 天勤实时行情采集器 (后台守护进程)
# 2) 实时信号与纸面账本监控 (后台守护进程)
# 3) 研究台 Web 界面并在浏览器自动打开 (前台服务，若已启动则不重复拉起后台)
# 环境变量 NO_LIVE_SERVICES=1 时仅启动研究台。

if [[ "${NO_LIVE_SERVICES:-0}" != "1" ]]; then
  echo "=================================================="
  echo " 🚀 一键启动：天勤采集器 + 实时监控 + 研究台"
  echo "=================================================="
  echo "[1/3] 检查/启动 天勤实时行情采集器..."
  "$PROJECT_ROOT/start-tianqin-live-collector.sh" || echo "⚠️ 天勤采集器启动异常（研究台照常启动）；查看: ./status-tianqin-live-collector.sh"
  echo
  echo "[2/3] 检查/启动 实时信号与纸面账本监控..."
  "$PROJECT_ROOT/live-monitor-service.sh" start || echo "⚠️ 实时监控启动异常（研究台照常启动）；查看: ./live-monitor-service.sh status"
  echo
fi

echo "[3/3] 正在启动研究台 Web 界面并在浏览器打开..."
PORT="${RESEARCH_UI_PORT:-8780}"
# 延迟 1.5 秒自动唤起浏览器打开研究台页面
(sleep 1.5 && open "http://127.0.0.1:$PORT") &

exec "$PROJECT_ROOT/start-research-ui-mac.sh" "$@"
