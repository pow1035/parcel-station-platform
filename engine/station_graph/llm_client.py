# -*- coding: utf-8 -*-
"""
驿站风云 · 大模型客户端
通过火山方舟（Volcano Ark）OpenAI 兼容接口调用豆包大模型。
- 已配置 ARK_API_KEY：走真实 LLM；
- 未配置（或调用失败）：自动降级为"本地规则反馈"，保证演示/答辩时系统始终可运行。
"""
import json
import os
import requests
from dotenv import load_dotenv

load_dotenv()

ARK_API_KEY = os.getenv("ARK_API_KEY", "").strip()
ARK_BASE_URL = os.getenv("ARK_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3").strip().rstrip("/")
# 模型可填：火山方舟控制台的"接入点 ID（ep-xxx）"或公开模型 ID（如 doubao-1-5-pro-32k-250115）
ARK_MODEL = os.getenv("ARK_MODEL", "doubao-1-5-pro-32k-250115").strip()

LLM_TIMEOUT_CONNECT = 10   # 建连超时（秒）
LLM_TIMEOUT_READ = 30     # 分片读超时（秒）：流式下按每个分片计时，推理再久也不会整体阻塞
LLM_MAX_TOKENS = 200      # 单次生成上限：压缩输出长度，缩短大模型生成等待
_DISABLED = False       # 熔断开关：一旦调用失败，本次运行不再重试，全部走本地规则
_FORCE_LOCAL = False    # 手动开关：强制走本地规则（演示提速，不调用大模型）


def set_force_local(flag: bool) -> None:
    """开启后所有 chat 调用直接返回空串，走本地规则模板（秒出结果）。"""
    global _FORCE_LOCAL
    _FORCE_LOCAL = bool(flag)


def llm_available() -> bool:
    """是否配置了可用且未熔断的 API Key。"""
    return bool(ARK_API_KEY) and not _DISABLED and not _FORCE_LOCAL


def llm_configured() -> bool:
    """是否填了 API Key（不管有没有成功调用）。"""
    return bool(ARK_API_KEY)


def llm_disabled() -> bool:
    """是否因调用失败已熔断（本次运行固定走本地规则）。"""
    return _DISABLED


def chat(system: str, user: str, temperature: float = 0.7, json_mode: bool = False) -> str:
    """调用豆包大模型（SSE 流式接收，避免推理模型长思考触发整体读超时），返回文本。
    任何失败返回空字符串（由调用方降级）。"""
    global _DISABLED
    if not ARK_API_KEY or _DISABLED or _FORCE_LOCAL:
        return ""
    url = f"{ARK_BASE_URL}/chat/completions"
    payload: dict = {
        "model": ARK_MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": temperature,
        "max_tokens": LLM_MAX_TOKENS,
        "stream": True,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    try:
        resp = requests.post(
            url,
            headers={
                "Authorization": f"Bearer {ARK_API_KEY}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=(LLM_TIMEOUT_CONNECT, LLM_TIMEOUT_READ),
            stream=True,
        )
        resp.raise_for_status()
        content_parts: list[str] = []
        for line in resp.iter_lines():
            if not line:
                continue
            text = line.decode("utf-8", errors="ignore")
            if not text.startswith("data:"):
                continue
            data = text[5:].strip()
            if data == "[DONE]":
                break
            try:
                chunk = json.loads(data)
                delta = chunk["choices"][0].get("delta", {})
                piece = delta.get("content")
                if piece:
                    content_parts.append(piece)
            except (KeyError, IndexError, json.JSONDecodeError):
                continue
        return "".join(content_parts).strip()
    except (requests.RequestException, KeyError, IndexError) as e:
        _DISABLED = True   # 熔断：本次运行不再重试，避免演示时每期都卡在超时上
        print(f"[LLM调用失败，已熔断并降级为本地规则反馈] {type(e).__name__}: {e}")
        return ""


def chat_stream(system: str, history: list[dict], user: str, temperature: float = 0.7,
                max_tokens: int = 400):
    """聊天用流式接口：逐段 yield 文本增量。
    - 未配置 / 强制本地 / 已熔断：不 yield 任何内容（调用方据此降级）；
    - 请求失败：打印警告但不触发全局熔断（聊天失败不应影响剧情模式的 LLM）。
    history 为 OpenAI 消息格式的多轮列表：[{"role":"user"/"assistant","content":...}]。"""
    if not ARK_API_KEY or _DISABLED or _FORCE_LOCAL:
        return
    url = f"{ARK_BASE_URL}/chat/completions"
    messages = [{"role": "system", "content": system}] + list(history) + [{"role": "user", "content": user}]
    payload: dict = {
        "model": ARK_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": True,
    }
    try:
        resp = requests.post(
            url,
            headers={
                "Authorization": f"Bearer {ARK_API_KEY}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=(LLM_TIMEOUT_CONNECT, LLM_TIMEOUT_READ),
            stream=True,
        )
        resp.raise_for_status()
        for line in resp.iter_lines():
            if not line:
                continue
            text = line.decode("utf-8", errors="ignore")
            if not text.startswith("data:"):
                continue
            data = text[5:].strip()
            if data == "[DONE]":
                break
            try:
                chunk = json.loads(data)
                delta = chunk["choices"][0].get("delta", {})
                piece = delta.get("content")
                if piece:
                    yield piece
            except (KeyError, IndexError, json.JSONDecodeError):
                continue
    except (requests.RequestException, KeyError, IndexError) as e:
        print(f"[聊天LLM调用失败，本条消息降级本地回复] {type(e).__name__}: {e}")
        return


def parse_json(text: str) -> dict:
    """容错解析 LLM 的 JSON 输出（去掉围栏/多余文字后再解析）。"""
    if not text:
        return {}
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        try:
            start, end = text.find("{"), text.rfind("}")
            if start != -1 and end > start:
                return json.loads(text[start:end + 1])
        except (json.JSONDecodeError, TypeError):
            pass
    return {}
#（注：内容由AI生成）

