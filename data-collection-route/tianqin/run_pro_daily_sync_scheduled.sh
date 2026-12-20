#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="/Users/zpjing/Downloads/ProjectAI/S_Research"
PYTHON="$PROJECT_ROOT/runtime/venvs/collectors/bin/python"
SCRIPT="$PROJECT_ROOT/data-collection-route/tianqin/pro_daily_sync.py"
STATE_DIR="$PROJECT_ROOT/runtime/state/pro-daily-sync"
LOG_FILE="$STATE_DIR/sync.log"
STAMP_FILE="$STATE_DIR/last_success_date.txt"
LOCK_DIR="$STATE_DIR/.lock"

mkdir -p "$STATE_DIR"

# Evaluate schedule strictly in Asia/Shanghai (handles US PST/PDT DST automatically)
BJ_DOW="$(TZ=Asia/Shanghai date +%u)"      # 1=Mon .. 7=Sun
BJ_HOUR="$(TZ=Asia/Shanghai date +%H)"     # 00..23
BJ_DATE="$(TZ=Asia/Shanghai date +%F)"     # YYYY-MM-DD
BJ_NOW="$(TZ=Asia/Shanghai date +%Y-%m-%dT%H:%M:%S%z)"

if [[ "${FORCE_RUN:-0}" != "1" ]]; then
  if [[ "$BJ_DOW" -lt 1 || "$BJ_DOW" -gt 5 || "$BJ_HOUR" != "16" ]]; then
    exit 0
  fi
  if [[ -f "$STAMP_FILE" && "$(cat "$STAMP_FILE")" == "$BJ_DATE" ]]; then
    exit 0
  fi
fi

# Atomic lock to prevent concurrent runs
if ! mkdir "$LOCK_DIR" 2>/dev/null; then
  echo "[$BJ_NOW] SKIP: another pro_daily_sync run holds lock" >> "$LOG_FILE"
  exit 0
fi
trap 'rmdir "$LOCK_DIR" 2>/dev/null || true' EXIT

echo "[$BJ_NOW] START: pro_daily_sync.py --scope all43 --index-only" >> "$LOG_FILE"
if "$PYTHON" "$SCRIPT" --scope all43 --index-only >> "$LOG_FILE" 2>&1; then
  echo "$BJ_DATE" > "$STAMP_FILE"
  echo "[$(TZ=Asia/Shanghai date +%Y-%m-%dT%H:%M:%S%z)] OK: synced $BJ_DATE" >> "$LOG_FILE"
else
  rc=$?
  echo "[$(TZ=Asia/Shanghai date +%Y-%m-%dT%H:%M:%S%z)] FAIL: exit=$rc" >> "$LOG_FILE"
  exit "$rc"
fi
