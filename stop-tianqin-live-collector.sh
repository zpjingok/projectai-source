#!/usr/bin/env bash
set -euo pipefail
SOURCE="${BASH_SOURCE[0]}"
while [ -h "$SOURCE" ]; do
  DIR="$( cd -P "$( dirname "$SOURCE" )" >/dev/null 2>&1 && pwd )"
  SOURCE="$(readlink "$SOURCE")"
  [[ $SOURCE != /* ]] && SOURCE="$DIR/$SOURCE"
done
PROJECT_ROOT="$( cd -P "$( dirname "$SOURCE" )" >/dev/null 2>&1 && pwd )"
STATE_DIR="$PROJECT_ROOT/runtime/state/tianqin-live-market"

# ZPJ 2026-11-13: the live signal monitor is started with the collector, so stop it too.
"$PROJECT_ROOT/live-monitor-service.sh" stop || true

if [[ ! -f "$STATE_DIR/heartbeat.json" ]]; then
  echo "未检测到采集器心跳文件，采集器可能未运行。"
  exit 0
fi

PID=$(python3 -c "import json; print(json.load(open('$STATE_DIR/heartbeat.json')).get('pid', ''))" 2>/dev/null || true)

if [[ -z "$PID" ]] || ! kill -0 "$PID" 2>/dev/null; then
  echo "天勤采集器未在运行 (PID: ${PID:-未知})。"
  # Clean lock if stale
  rm -f "$STATE_DIR/.collector.lock"
  exit 0
fi

echo "正在向天勤采集器 (PID: $PID) 发送停止信号..."
kill -TERM "$PID"

for i in {1..30}; do
  if ! kill -0 "$PID" 2>/dev/null; then
    echo "天勤采集器已安全停止。"
    exit 0
  fi
  sleep 0.5
done

if kill -0 "$PID" 2>/dev/null; then
  echo "采集器未在限时内退出，强制终止 (kill -9 $PID)..."
  kill -9 "$PID"
  rm -f "$STATE_DIR/.collector.lock"
  echo "天勤采集器已被终止。"
fi
