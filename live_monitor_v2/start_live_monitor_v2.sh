#!/bin/zsh
set -eu
ROOT="${0:A:h:h}"
cd "$ROOT"
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPYCACHEPREFIX="$ROOT/live_monitor_v2/state/python-cache"
PY="$ROOT/.venv/bin/python"
if [[ ! -x "$PY" ]]; then PY="$ROOT/runtime/venvs/collectors/bin/python"; fi
MODE="${1:---web}"
case "$MODE" in
  --replay) exec "$PY" -B live_monitor_v2/monitor_daemon_v2.py --state-dir live_monitor_v2/runtime/replay-role_split_ma20_order_v1 --replay-local --lookback-bars 400 ;;
  --once) exec "$PY" -B live_monitor_v2/monitor_daemon_v2.py --once ;;
  --live) exec "$PY" -B live_monitor_v2/manage_live_monitor_v2.py start ;;
  --stop) exec "$PY" -B live_monitor_v2/manage_live_monitor_v2.py stop ;;
  --status) exec "$PY" -B live_monitor_v2/manage_live_monitor_v2.py status ;;
  --restart) exec "$PY" -B live_monitor_v2/manage_live_monitor_v2.py restart ;;
  --web)
    print "V2独立后端：http://127.0.0.1:8781；请到 http://127.0.0.1:8780 现有监控面板切换 V1 / V2。"
    exec "$PY" -B live_monitor_v2/web_server_v2.py --port 8781 ;;
  *) print "用法: $0 [--web|--replay|--once|--live|--stop|--status|--restart]"; exit 2 ;;
esac
