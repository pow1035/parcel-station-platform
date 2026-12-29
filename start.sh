#!/bin/bash
# 一键启动：内核（:8790）+ 站点壳（:8788）
# 用法：./start.sh
set -e
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

if lsof -nP -iTCP:8790 -sTCP:LISTEN >/dev/null 2>&1; then
  echo "内核已在 8790 运行"
else
  echo "启动内核 8790 ..."
  ( cd kernel-api && nohup ./run.sh > /tmp/station-kernel.log 2>&1 & )
  sleep 10
fi

if lsof -nP -iTCP:8788 -sTCP:LISTEN >/dev/null 2>&1; then
  echo "站点已在 8788 运行"
else
  echo "启动站点 8788 ..."
  nohup node server.mjs > /tmp/station-site.log 2>&1 &
  sleep 2
fi

echo
echo "站点: http://127.0.0.1:8788"
echo "内核: http://127.0.0.1:8790/docs"
