#!/usr/bin/env bash
# Background control for the live signal monitor (live_monitor/start_live_monitor.sh), so it is started, stopped and
# checked together with the Tianqin collector (ZPJ 2026-11-13: one command `tq-start` runs both).
#   ./live-monitor-service.sh start | stop | status
# Called by start- / stop- / status-tianqin-live-collector.sh. Does not change live_monitor/ itself.
set -euo pipefail
SOURCE="${BASH_SOURCE[0]}"
while [ -h "$SOURCE" ]; do
  DIR="$( cd -P "$( dirname "$SOURCE" )" >/dev/null 2>&1 && pwd )"
  SOURCE="$(readlink "$SOURCE")"
  [[ $SOURCE != /* ]] && SOURCE="$DIR/$SOURCE"
done
PROJECT_ROOT="$( cd -P "$( dirname "$SOURCE" )" >/dev/null 2>&1 && pwd )"
PID_FILE="$PROJECT_ROOT/runtime/state/live-monitor.pid"
LOG_FILE="$PROJECT_ROOT/runtime/logs/live-monitor.log"
HEARTBEAT="$PROJECT_ROOT/live_monitor/state/heartbeat.json"
mkdir -p "$PROJECT_ROOT/runtime/state" "$PROJECT_ROOT/runtime/logs"

# Every running monitor process: the one we started (pid file) and any started by hand in a terminal.
running_pids() {
  { [[ -f "$PID_FILE" ]] && cat "$PID_FILE" || true; pgrep -f "live_monitor/monitor_daemon.py" 2>/dev/null || true; } \
    | sort -u | while read -r p; do
      if [[ -n "$p" ]] && kill -0 "$p" 2>/dev/null; then
        echo "$p"
      fi
    done
}

case "${1:-status}" in
  start)
    PIDS="$(running_pids | tr '\n' ' ')"
    if [[ -n "${PIDS// /}" ]]; then
      echo "实时监控已在运行 (PID: ${PIDS% })，不重复启动。"
      exit 0
    fi
    echo "正在后台启动实时监控（信号 + 纸面账本）..."
    nohup "$PROJECT_ROOT/live_monitor/start_live_monitor.sh" < /dev/null > "$LOG_FILE" 2>&1 &
    MON_PID=$!
    disown "$MON_PID" 2>/dev/null || true
    echo "$MON_PID" > "$PID_FILE"
    echo "实时监控已在后台启动 (PID: $(cat "$PID_FILE"))，日志: $LOG_FILE"
    ;;
  stop)
    PIDS="$(running_pids)"
    if [[ -z "$PIDS" ]]; then
      echo "实时监控未在运行。"
      rm -f "$PID_FILE"
      exit 0
    fi
    for p in $PIDS; do
      echo "正在停止实时监控 (PID: $p)..."
      kill -TERM "$p" 2>/dev/null || true
    done
    for i in {1..20}; do
      [[ -z "$(running_pids)" ]] && break
      sleep 0.5
    done
    for p in $(running_pids); do kill -9 "$p" 2>/dev/null || true; done
    rm -f "$PID_FILE"
    echo "实时监控已停止。"
    ;;
  status)
    echo "=== 实时监控（信号 + 纸面账本）状态 ==="
    PIDS="$(running_pids | tr '\n' ' ')"
    if [[ -n "${PIDS// /}" ]]; then echo "运行状态: 运行中 (PID: ${PIDS% })"; else echo "运行状态: 未运行"; fi
    if [[ -f "$HEARTBEAT" ]]; then
      python3 -c "
import json
h = json.load(open('$HEARTBEAT'))
print('最新巡检:', h.get('updated_at', '无'), '| 轮次:', h.get('cycle', '?'), '| 当前持仓:', h.get('open_positions_count', '?'), '| 历史平仓:', h.get('closed_positions_count', '?'))
" 2>/dev/null || true
    fi
    [[ -f "$LOG_FILE" ]] && { echo "日志最后一行:"; tail -n 1 "$LOG_FILE"; }
    ;;
  *)
    echo "用法: $0 start|stop|status" >&2
    exit 2
    ;;
esac
