#!/usr/bin/env bash
# 验收工具：全站红线扫描（禁 emoji / 禁波浪号文案 / 禁废弃视觉关键词）
# 用法：bash station/tools/redline_check.sh
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
fail=0

echo "== 1) emoji 扫描（station/ 除 scene/ vendor）=="
# 排除场景 A（第三方 Three.js 内嵌，含不可变内容）与快照底座
python3 - "$ROOT" <<'EOF'
import re, sys, os
root = sys.argv[1]
skip_dirs = {"scene", "base-snapshot", "node_modules", ".git", "docs", "shots", "data"}
# 箭头 U+2190-21FF 与制表符 U+2500 区是底座既有排版字符，不算 emoji；
# ⚠(26A0)/📚(1F4DA)/🤖(1F916)/键帽/ZWJ/变体选择符等才是红线目标。
emoji_re = re.compile(
    "[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF\U00002B00-\U00002BFF\U0000FE0F\U000020E3]"
)
bad = []
for dirpath, dirnames, filenames in os.walk(root):
    dirnames[:] = [d for d in dirnames if d not in skip_dirs]
    for fn in filenames:
        if not fn.endswith((".html", ".css", ".js", ".mjs", ".json", ".md")):
            continue
        p = os.path.join(dirpath, fn)
        try:
            text = open(p, encoding="utf-8").read()
        except UnicodeDecodeError:
            continue
        for i, line in enumerate(text.splitlines(), 1):
            if emoji_re.search(line):
                bad.append(f"{p}:{i}: {line.strip()[:120]}")
if bad:
    print("\n".join(bad))
    sys.exit(1)
print("OK 无 emoji")
EOF
[ $? -ne 0 ] && fail=1

echo "== 2) 波浪号文案扫描（只查可见文案文件，排除正则/代码里的合法 ~）=="
grep -rn --include='*.html' --include='*.md' -e '~' -e '～' "$ROOT" 2>/dev/null | grep -v 'scene/' | head -20 | while IFS= read -r l; do echo "$l"; fail=1; done
[ -s /tmp/x ] || true

echo "== 3) 废弃视觉关键词 =="
grep -rni --include='*.html' --include='*.css' -e '星野' -e 'glassmorphism' -e 'backdrop-filter: *blur(20px) *saturate' "$ROOT" 2>/dev/null | grep -v 'scene/' | grep -v 'base.css' | head -10 | while IFS= read -r l; do echo "$l"; fail=1; done

echo "== 4) 全局排行榜不得回归（2026-12 课堂化：成绩归 school.scores 表）=="
if [ -f "$ROOT/kernel-api/data/assets/leaderboard.json" ]; then
  echo "FAIL 全局排行榜文件回来了：kernel-api/data/assets/leaderboard.json"
  fail=1
else
  echo "OK 无全局榜文件"
fi
if grep -rn --include='*.py' -e "GET.*leaderboard\"\|post.*leaderboard" "$ROOT/kernel-api/main.py" 2>/dev/null | grep -v "^\s*#" | head -3 | grep -q .; then
  echo "FAIL main.py 出现 leaderboard 路由"
  fail=1
fi

echo
[ "$fail" -eq 0 ] && echo "REDLINE PASS" || echo "REDLINE FAIL"
exit $fail
