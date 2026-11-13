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

echo "=== 天勤实时行情采集器状态 ==="
if [[ ! -f "$STATE_DIR/heartbeat.json" ]]; then
  echo "状态: 未启动 (未找到 heartbeat.json)"
  echo
  "$PROJECT_ROOT/live-monitor-service.sh" status
  exit 0
fi

python3 -c "
import json
from pathlib import Path
state_dir = Path('$STATE_DIR')
hb_file = state_dir / 'heartbeat.json'
manifest_file = state_dir / 'manifest.json'

hb = json.loads(hb_file.read_text()) if hb_file.exists() else {}
manifest = json.loads(manifest_file.read_text()) if manifest_file.exists() else {}

print(f'运行状态: {hb.get(\"status\", \"未知\")}')
print(f'运行模式: {hb.get(\"mode\", \"未知\")}')
print(f'进程 PID: {hb.get(\"pid\", \"未知\")}')
print(f'轮询轮次: {hb.get(\"cycle\", hb.get(\"cycles\", 0))}')
print(f'最新心跳: {hb.get(\"last_heartbeat\", hb.get(\"updated_at\", hb.get(\"stopped_at\", \"无\")))}')
print(f'监控合约数: {hb.get(\"symbols_count\", 0)}')
print(f'就绪序列数: {hb.get(\"ready_count\", hb.get(\"serials_ready\", 0))} / {hb.get(\"serials_count\", hb.get(\"serials_total\", 0))}')

latest_times = manifest.get('latest_bar_times', {})
if latest_times:
    print('\n各标的最新 K 线时间采样 (前 8 项):')
    for k, v in list(latest_times.items())[:8]:
        print(f'  - {k}: {v}')
"

# ZPJ 2026-11-13: the live signal monitor runs with the collector; show it here too.
echo
"$PROJECT_ROOT/live-monitor-service.sh" status
