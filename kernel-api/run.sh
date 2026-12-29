#!/bin/bash
# kernel-api 启动脚本：启动 FastAPI 内核（端口 8790）
# 解释器优先级：STATION_VENV_PYTHON > 仓库根 .venv > 系统 python3
set -e
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"
VENV_PY="${STATION_VENV_PYTHON:-}"
if [ -z "$VENV_PY" ]; then
  if [ -x "$DIR/../.venv/bin/python" ]; then
    VENV_PY="$DIR/../.venv/bin/python"
  else
    VENV_PY="$(command -v python3)"
  fi
fi
exec "$VENV_PY" -m uvicorn main:app --port 8790
