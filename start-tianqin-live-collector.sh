#!/usr/bin/env bash
set -euo pipefail
SOURCE="${BASH_SOURCE[0]}"
while [ -h "$SOURCE" ]; do
  DIR="$( cd -P "$( dirname "$SOURCE" )" >/dev/null 2>&1 && pwd )"
  SOURCE="$(readlink "$SOURCE")"
  [[ $SOURCE != /* ]] && SOURCE="$DIR/$SOURCE"
done
PROJECT_ROOT="$( cd -P "$( dirname "$SOURCE" )" >/dev/null 2>&1 && pwd )"
PYTHON="$PROJECT_ROOT/runtime/venvs/collectors/bin/python"

# 确保天勤国内行情直连，不受本地 7890 翻墙代理干扰
export NO_PROXY="*shinnytech.com,free-api.shinnytech.com,open-api.shinnytech.com,auth.shinnytech.com,127.0.0.1,localhost,${NO_PROXY:-}"
export no_proxy="$NO_PROXY"

if [[ ! -x "$PYTHON" ]]; then
  echo "Collectors Python 虚拟环境不存在: $PYTHON" >&2
  exit 2
fi

STATE_DIR="$PROJECT_ROOT/runtime/state/tianqin-live-market"
mkdir -p "$STATE_DIR" "$PROJECT_ROOT/runtime/logs"

LOG_FILE="$PROJECT_ROOT/runtime/logs/tianqin-live-collector.log"

# ZPJ 2026-11-13: one command (tq-start) also starts the live signal monitor (paper ledger) in the background.
# Pass --no-monitor to start the collector only. Foreground mode (-f) is collector only, as before.
WITH_MONITOR=1
ARGS=()
for a in "$@"; do
  if [[ "$a" == "--no-monitor" ]]; then WITH_MONITOR=0; else ARGS+=("$a"); fi
done
set -- ${ARGS[@]+"${ARGS[@]}"}
start_monitor() {
  if [[ "$WITH_MONITOR" == "1" ]]; then
    "$PROJECT_ROOT/live-monitor-service.sh" start
  fi
}

if [[ "${1:-}" == "--foreground" || "${1:-}" == "-f" ]]; then
  echo "正在前台启动天勤实时行情采集器..."
  exec "$PYTHON" "$PROJECT_ROOT/data-collection-route/tianqin/live_collector.py" "${@:2}"
else
  # Background daemon mode
  # Check if already running (both via heartbeat PID and via pgrep)
  RUNNING_PID=""
  if [[ -f "$STATE_DIR/heartbeat.json" ]]; then
    PID=$(python3 -c "import json; print(json.load(open('$STATE_DIR/heartbeat.json')).get('pid', ''))" 2>/dev/null || true)
    STATUS=$(python3 -c "import json; print(json.load(open('$STATE_DIR/heartbeat.json')).get('status', ''))" 2>/dev/null || true)
    if [[ -n "$PID" && "$STATUS" != "stopped" ]] && kill -0 "$PID" 2>/dev/null; then
      RUNNING_PID="$PID"
    fi
  fi
  if [[ -z "$RUNNING_PID" ]]; then
    RUNNING_PID=$(pgrep -f "data-collection-route/tianqin/live_collector.py" 2>/dev/null | head -n 1 || true)
  fi

  if [[ -n "$RUNNING_PID" ]]; then
    echo "天勤实时行情采集器已在运行中 (PID: $RUNNING_PID)。"
    echo "如需重启请先运行: ./stop-tianqin-live-collector.sh"
    start_monitor
    exit 0
  fi

  # Clear stale lock if no running process
  rm -f "$STATE_DIR/.collector.lock"

  echo "正在后台启动天勤实时行情采集器..."
  echo "日志输出至: $LOG_FILE"
  nohup "$PYTHON" -u "$PROJECT_ROOT/data-collection-route/tianqin/live_collector.py" "$@" < /dev/null > "$LOG_FILE" 2>&1 &
  COLLECTOR_PID=$!
  disown "$COLLECTOR_PID" 2>/dev/null || true
  echo "天勤采集器已在后台启动 (PID: $COLLECTOR_PID)。"
  start_monitor
  echo "查看状态: ./status-tianqin-live-collector.sh"
  echo "停止采集: ./stop-tianqin-live-collector.sh"
fi
