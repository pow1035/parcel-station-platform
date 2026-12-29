#!/usr/bin/env bash
# 一键联调验收：起内核（模板模式）+ 站点壳，跑完整课堂生命周期断言，全部通过才算绿。
# 用法：bash station/tools/e2e_school.sh
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
KERNEL_PORT=8791
SITE_PORT=8920
DATA=/tmp/station-e2e-data

# 解释器：优先仓库自建 .venv，其次系统 python3；也可用 STATION_VENV_PYTHON 覆盖
PYTHON="${STATION_VENV_PYTHON:-$ROOT/.venv/bin/python}"
[ -x "$PYTHON" ] || PYTHON="$(command -v python3)"

cleanup() {
  [ -n "${KERNEL_PID:-}" ] && kill "$KERNEL_PID" 2>/dev/null
  [ -n "${SITE_PID:-}" ] && kill "$SITE_PID" 2>/dev/null
  wait 2>/dev/null
}
trap cleanup EXIT

rm -rf "$DATA"; mkdir -p "$DATA"

echo "== 启动内核（模板模式，零网络）=="
cd "$ROOT/kernel-api"
STATION_KERNEL_API_ROOT="$DATA" \
STATION_C_ROOT="$ROOT/engine" \
STATION_ALLOW_TEMPLATE=1 \
STATION_TEACHER_PASSWORD=teacher-2026 \
  "$PYTHON" -m uvicorn main:app \
  --host 127.0.0.1 --port "$KERNEL_PORT" > /tmp/e2e_school_kernel.log 2>&1 &
KERNEL_PID=$!

for i in $(seq 1 40); do
  curl -s "http://127.0.0.1:$KERNEL_PORT/health" | grep -q '"ok":true' && break
  sleep 0.5
done
curl -s "http://127.0.0.1:$KERNEL_PORT/health" | grep -q '"ok":true' || { echo "内核启动失败"; tail -20 /tmp/e2e_school_kernel.log; exit 1; }
echo "内核就绪 (:8791)"

echo "== 启动站点壳 =:"
cd "$ROOT"
PORT=$SITE_PORT HOST=127.0.0.1 STATION_KERNEL_BASE_URL="http://127.0.0.1:$KERNEL_PORT" \
  node server.mjs > /tmp/e2e_school_site.log 2>&1 &
SITE_PID=$!
for i in $(seq 1 20); do
  curl -s "http://127.0.0.1:$SITE_PORT/api/health" | grep -q '"ok":true' && break
  sleep 0.5
done
echo "站点壳就绪 (:8920)"

STATION_SITE="http://127.0.0.1:$SITE_PORT" node tools/e2e_school.mjs
E2E_EXIT=$?

echo
if [ "$E2E_EXIT" -eq 0 ]; then
  echo "E2E SCHOOL PASS"
else
  echo "E2E SCHOOL FAIL (exit $E2E_EXIT)"
  echo "--- kernel log tail ---"; tail -30 /tmp/e2e_school_kernel.log
  echo "--- site log tail ---"; tail -20 /tmp/e2e_school_site.log
fi
exit $E2E_EXIT
