#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
PYTHON="$PROJECT_ROOT/runtime/venvs/collectors/bin/python"
SCRIPT="$PROJECT_ROOT/data-collection-route/tianqin/archive_append.py"
STATE_DIR="$PROJECT_ROOT/runtime/state/archive-append"
LOG_FILE="$STATE_DIR/sync.log"
STAMP_FILE="$STATE_DIR/last_scheduled_date.txt"
LOCK_DIR="$STATE_DIR/.lock"

mkdir -p "$STATE_DIR"

# 确保天勤国内行情直连，不受本地代理干扰
export NO_PROXY="*shinnytech.com,free-api.shinnytech.com,open-api.shinnytech.com,auth.shinnytech.com,127.0.0.1,localhost,${NO_PROXY:-}"
export no_proxy="$NO_PROXY"

# 严格按北京时间 (Asia/Shanghai) 判断交易日 15:25-15:59 窗口，自动兼容宿主机 PST/PDT/CST 时区切换
BJ_DOW="$(TZ=Asia/Shanghai date +%u)"       # 1=Mon .. 7=Sun
BJ_HM="$(TZ=Asia/Shanghai date +%H%M)"      # 0000..2359
BJ_DATE="$(TZ=Asia/Shanghai date +%F)"      # YYYY-MM-DD
BJ_NOW="$(TZ=Asia/Shanghai date +%Y-%m-%dT%H:%M:%S%z)"

EXTRA_ARGS=()
if [[ "${FORCE_RUN:-0}" != "1" ]]; then
  if [[ "$BJ_DOW" -lt 1 || "$BJ_DOW" -gt 5 ]]; then
    exit 0
  fi
  if [[ "$((10#$BJ_HM))" -lt 1525 || "$((10#$BJ_HM))" -ge 1600 ]]; then
    exit 0
  fi
  if [[ -f "$STAMP_FILE" && "$(cat "$STAMP_FILE")" == "$BJ_DATE" ]]; then
    exit 0
  fi
else
  EXTRA_ARGS+=("--allow-outside-window")
fi

# 原子锁防并发重入
if ! mkdir "$LOCK_DIR" 2>/dev/null; then
  echo "[$BJ_NOW] SKIP: another archive_append run holds lock" >> "$LOG_FILE"
  exit 0
fi
trap 'rmdir "$LOCK_DIR" 2>/dev/null || true' EXIT

echo "[$BJ_NOW] START: archive_append.py ${EXTRA_ARGS[*]:-}" >> "$LOG_FILE"
if "$PYTHON" "$SCRIPT" ${EXTRA_ARGS[@]+"${EXTRA_ARGS[@]}"} >> "$LOG_FILE" 2>&1; then
  echo "$BJ_DATE" > "$STAMP_FILE"
  echo "[$(TZ=Asia/Shanghai date +%Y-%m-%dT%H:%M:%S%z)] OK: archive_append finished for $BJ_DATE" >> "$LOG_FILE"
else
  rc=$?
  echo "[$(TZ=Asia/Shanghai date +%Y-%m-%dT%H:%M:%S%z)] FAIL: archive_append exit=$rc" >> "$LOG_FILE"
  exit "$rc"
fi
