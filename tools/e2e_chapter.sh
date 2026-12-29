#!/usr/bin/env bash
# 章节叙事层验收（A1/A6/A7/A8/R7，共 5 项；A2-A5 需真实模型，见脚本内说明）
# 用法：bash tools/e2e_chapter.sh
# 说明：脚本自起临时内核（:8792，模板模式，数据在 /tmp）与站点壳（:8921），
#       通过真实教师账号创建并开始一轮，再用无头 Chrome 跑学生叙事验收。
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
KERNEL_PORT=8792
SITE_PORT=8921
DATA=/tmp/station-chap-data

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
  --host 127.0.0.1 --port "$KERNEL_PORT" > /tmp/chap_kernel.log 2>&1 &
KERNEL_PID=$!

for i in $(seq 1 40); do
  curl -s "http://127.0.0.1:$KERNEL_PORT/health" | grep -q '"ok":true' && break
  sleep 0.5
done
curl -s "http://127.0.0.1:$KERNEL_PORT/health" | grep -q '"ok":true' || { echo "内核启动失败"; tail -20 /tmp/chap_kernel.log; exit 1; }

echo "== 启动站点壳 =:"
cd "$ROOT"
PORT=$SITE_PORT HOST=127.0.0.1 STATION_KERNEL_BASE_URL="http://127.0.0.1:$KERNEL_PORT" \
  node server.mjs > /tmp/chap_site.log 2>&1 &
SITE_PID=$!
for i in $(seq 1 20); do
  curl -s "http://127.0.0.1:$SITE_PORT/api/health" | grep -q '"ok":true' && break
  sleep 0.5
done

# 教师建轮并开始，学生才可进入经营态
curl -s -c /tmp/chap_ck_t.txt -X POST "http://127.0.0.1:$SITE_PORT/api/auth/login" \
  -H 'Content-Type: application/json' \
  -d '{"email":"2024060020@buct.edu.cn","password":"teacher-2026"}' > /dev/null
curl -s -b /tmp/chap_ck_t.txt -X POST "http://127.0.0.1:$SITE_PORT/api/run/next" > /dev/null
curl -s -b /tmp/chap_ck_t.txt -X POST "http://127.0.0.1:$SITE_PORT/api/run/start" > /dev/null

echo "== 运行章节叙事验收 =="
STATION_SITE="http://127.0.0.1:$SITE_PORT" node tools/e2e_chapter.mjs
E2E_EXIT=$?

echo
if [ "$E2E_EXIT" -eq 0 ]; then
  echo "E2E CHAPTER PASS"
else
  echo "E2E CHAPTER FAIL (exit $E2E_EXIT)"
  echo "--- kernel log tail ---"; tail -30 /tmp/chap_kernel.log
  echo "--- site log tail ---"; tail -20 /tmp/chap_site.log
fi
exit $E2E_EXIT
