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

# 确保天勤国内行情直连，不受本地翻墙代理干扰
export NO_PROXY="*shinnytech.com,free-api.shinnytech.com,open-api.shinnytech.com,auth.shinnytech.com,127.0.0.1,localhost,${NO_PROXY:-}"
export no_proxy="$NO_PROXY"

if [[ ! -x "$PYTHON" ]]; then
  echo "Collectors Python 虚拟环境不存在: $PYTHON" >&2
  exit 2
fi

exec "$PYTHON" "$PROJECT_ROOT/data-collection-route/tianqin/pro_daily_sync.py" "$@"
