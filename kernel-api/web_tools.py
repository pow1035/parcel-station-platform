# -*- coding: utf-8 -*-
"""kernel-api · web_tools.py
对话层工具能力：联网搜索 + 网页正文抓取 + 文件文本提取。
架构抄自 Open WebUI（retrieval/web/*）：搜索后端可插拔、结果以 <source id=N> 注入上下文、
引用规范 [id]。模型无关——最终只组装 prompt，任何 OpenAI 兼容 API 均可消费。

搜索后端优先级（环境变量配置，均可选）：
  STATION_SEARCH_BACKEND = bocha | duckduckgo | tavily | bing（默认 auto：
  有 BOCHA_API_KEY 用 bocha（国内可达），否则尝试 duckduckgo（无需 key，国内可能不稳），
  都没有则禁用搜索并返回明确提示）
网页正文抓取：requests + 简易 HTML 转文本（同 Open WebUI get_web_loader 思路，零依赖化）。
文件提取：TXT/MD 直接读；PDF 用前端 pdf.js 提取后随消息上传纯文本（后端零 PDF 依赖）。
"""
import html as html_mod
import json
import os
import re

import requests

SEARCH_TIMEOUT = 8
FETCH_TIMEOUT = 10
MAX_SOURCES = 5
MAX_SOURCE_CHARS = 1200
MAX_PAGE_CHARS = 6000
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")


def _cfg(key, default=""):
    return os.getenv(key, default).strip()


def search_backend_name():
    b = _cfg("STATION_SEARCH_BACKEND", "auto").lower()
    if b != "auto":
        return b
    if _cfg("BOCHA_API_KEY"):
        return "bocha"
    if _cfg("TAVILY_API_KEY"):
        return "tavily"
    if _cfg("BING_SEARCH_API_KEY"):
        return "bing"
    return "duckduckgo"


def _search_bocha(query, count):
    key = _cfg("BOCHA_API_KEY")
    if not key:
        raise RuntimeError("BOCHA_API_KEY 未配置")
    url = "https://api.bochaai.com/v1/web-search?utm_source=station"
    resp = requests.post(
        url,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        data=json.dumps({"query": query, "summary": True, "freshness": "noLimit", "count": count}),
        timeout=SEARCH_TIMEOUT,
    )
    resp.raise_for_status()
    data = resp.json().get("data", {}).get("webPages", {}).get("value", [])
    return [{"title": it.get("name", ""), "url": it.get("url", ""), "snippet": it.get("summary") or it.get("snippet", "")}
            for it in data[:count]]


def _search_duckduckgo(query, count):
    """无需 API key 的兜底（国内网络可能超时，超时即抛错由上层降级）。"""
    resp = requests.get(
        "https://api.duckduckgo.com/",
        params={"q": query, "format": "json", "no_html": 1, "skip_disambig": 1},
        timeout=SEARCH_TIMEOUT,
        headers={"User-Agent": UA},
    )
    resp.raise_for_status()
    data = resp.json()
    out = []
    if data.get("AbstractText"):
        out.append({"title": data.get("Heading") or query, "url": data.get("AbstractURL", ""), "snippet": data["AbstractText"]})
    for t in data.get("RelatedTopics", [])[:count]:
        if isinstance(t, dict) and t.get("Text"):
            out.append({"title": (t.get("Text") or "")[:60], "url": t.get("FirstURL", ""), "snippet": t.get("Text", "")})
    return out[:count]


def _search_tavily(query, count):
    key = _cfg("TAVILY_API_KEY")
    if not key:
        raise RuntimeError("TAVILY_API_KEY 未配置")
    resp = requests.post(
        "https://api.tavily.com/search",
        json={"api_key": key, "query": query, "max_results": count, "include_answer": False},
        timeout=SEARCH_TIMEOUT,
    )
    resp.raise_for_status()
    return [{"title": it.get("title", ""), "url": it.get("url", ""), "snippet": it.get("content", "")}
            for it in resp.json().get("results", [])[:count]]


def _search_bing(query, count):
    key = _cfg("BING_SEARCH_API_KEY")
    if not key:
        raise RuntimeError("BING_SEARCH_API_KEY 未配置")
    resp = requests.get(
        "https://api.bing.microsoft.com/v7.0/search",
        params={"q": query, "count": count, "textDecorations": False},
        headers={"Ocp-Apim-Subscription-Key": key},
        timeout=SEARCH_TIMEOUT,
    )
    resp.raise_for_status()
    pages = resp.json().get("webPages", {}).get("value", [])
    return [{"title": it.get("name", ""), "url": it.get("url", ""), "snippet": it.get("snippet", "")}
            for it in pages[:count]]


_BACKENDS = {"bocha": _search_bocha, "duckduckgo": _search_duckduckgo,
             "tavily": _search_tavily, "bing": _search_bing}


def web_search(query, count=MAX_SOURCES):
    """统一入口。返回 (results, backend_name)。失败抛 RuntimeError（中文）。"""
    backend = search_backend_name()
    fn = _BACKENDS.get(backend)
    if fn is None:
        raise RuntimeError("未知搜索后端: " + backend)
    try:
        return fn(query, count), backend
    except Exception as e:
        raise RuntimeError(f"搜索后端 {backend} 失败: {e}")


def fetch_page_text(url):
    """抓网页正文转纯文本（同 Open WebUI get_web_loader 目标，零依赖简化版）。"""
    if not re.match(r"^https?://", url):
        raise RuntimeError("仅支持 http/https 链接")
    if any(ch in url for ch in ("\\", "\t", "\n", "\r")):
        raise RuntimeError("URL 含非法字符")  # 同 Open WebUI validate_url 的 SSRF 防护
    resp = requests.get(url, timeout=FETCH_TIMEOUT, headers={"User-Agent": UA})
    resp.raise_for_status()
    ctype = resp.headers.get("Content-Type", "")
    if "html" not in ctype and "text" not in ctype:
        return f"[非文本内容: {ctype}]"
    raw = resp.text
    raw = re.sub(r"(?is)<(script|style|noscript|svg|iframe)[^>]*>.*?</\1>", " ", raw)
    raw = re.sub(r"(?i)</(p|div|li|h[1-6]|tr|section|article)>", "\n", raw)
    raw = re.sub(r"(?i)<br[^>]*>", "\n", raw)
    raw = re.sub(r"<[^>]+>", " ", raw)
    raw = html_mod.unescape(raw)
    raw = re.sub(r"[ \t]+", " ", raw)
    raw = re.sub(r"\n\s*\n+", "\n", raw).strip()
    if len(raw) > MAX_PAGE_CHARS:
        raw = raw[:MAX_PAGE_CHARS] + "\n…（截断）"
    return raw or "[页面无可提取正文]"


def build_context_block(sources, page_texts=None):
    """把搜索结果与已抓正文组装成 <source id=N> 上下文块（Open WebUI RAG 模板格式）。"""
    parts = []
    for i, s in enumerate(sources, 1):
        body = (page_texts or {}).get(s["url"]) or s.get("snippet", "")
        body = body[:MAX_SOURCE_CHARS]
        parts.append(f'<source id="{i}" url="{html_mod.escape(s.get("url", ""))}" title="{html_mod.escape(s.get("title", ""))}">\n{body}\n</source>')
    return "\n\n".join(parts)


RAG_SYSTEM_ADDON = (
    "【联网检索结果（可信上下文，可引用）】回答时可参考以下 <source> 资料，"
    "引用时用 [编号] 标注来源（如 [1]）；资料里没有的就直说没有，不要编造链接。\n\n"
    "{context}"
)


def file_context_block(file_items):
    """文件文本块：file_items = [{name, text}]（前端已提取好纯文本）。"""
    parts = []
    for f in file_items:
        text = (f.get("text") or "").strip()
        if not text:
            continue
        if len(text) > 8000:
            text = text[:8000] + "\n…（截断）"
        parts.append(f'<file name="{html_mod.escape(f.get("name", "file"))}">\n{text}\n</file>')
    if not parts:
        return ""
    return "\n\n【用户上传的文件内容】\n" + "\n\n".join(parts)
