#!/bin/bash
# 安装内核依赖（pypi.org 直连失败时走清华镜像）
# 在仓库根目录执行 `python3 -m venv .venv` 建好虚拟环境后，本脚本优先用它。
set -e
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PIP="${STATION_VENV_PIP:-}"
if [ -z "$PIP" ]; then
  if [ -x "$DIR/../.venv/bin/pip" ]; then
    PIP="$DIR/../.venv/bin/pip"
  else
    PIP="$(command -v pip3 || command -v pip)"
  fi
fi
"$PIP" install -r "$DIR/requirements.txt" \
  || "$PIP" install -i https://pypi.tuna.tsinghua.edu.cn/simple -r "$DIR/requirements.txt"
