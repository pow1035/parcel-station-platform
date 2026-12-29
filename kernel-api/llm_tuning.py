# -*- coding: utf-8 -*-
"""kernel-api · 模型调用参数调优（不改 C 源码）

C 的 llm_client.chat / chat_stream 把 payload 写成函数内局部字典，
接入层无法往里塞参数。这里在运行时替换 llm_client 模块里的 requests 代理，
在出站 body 上补 reasoning_effort，从而把推理强度开到最大。

为什么这么做而不改 C：
红线 3 要求 C 源码零改动。替换模块属性属于运行时包装，C 文件一个字节都不动，
且只影响 llm_client 这一个模块（其它地方 import requests 不受影响）。

实测（39.105.79.0 网关 / glm-5.3-flash）：
  reasoning_effort=low    -> reasoning_content 约 92 字符
  reasoning_effort=high   -> 约 195
  reasoning_effort=max    -> 约 161（该参数确实透传到上游，不是被忽略）
体量与 max_tokens 预算配套使用：预算给到 8000 才装得下思考加正文。
"""
import threading
import time

# 用户口径：额度自己承担，参数一律开满，不省 token 换速度。
REASONING_EFFORT = "max"

# 只给这些路径的请求补参数（兼容带 /v1、/v4/personal-api/v1 等各种前缀）
_COMPLETIONS_SUFFIX = "chat/completions"

_patched = False
_lock = threading.Lock()
_gate = None          # 保护 llm_client 全局配置的锁（由 main.LLM_LOCK 注入）
_apply = None         # 把某个 uid 的配置写入 llm_client 全局（由 provider_store 注入）
_current_uid = None   # 当前已应用到全局的 uid，避免每次请求都重写

class _Ctx(threading.local):
    uid = None
_tls = _Ctx()


DEFAULT_RETRY = 2              # 网关偶发限流（"usage limit reached"）时重试次数
RETRY_BACKOFF = 1.5            # 退避基数（秒），按次数线性增长


class _RequestsProxy:
    """把 llm_client 里的 requests 包一层，做两件事：
    1. 在 chat/completions 的出站 body 上补 reasoning_effort（把推理强度开到最大）；
    2. 网关偶发限流/5xx 时自动重试。

    为什么需要重试：这个网关会间歇性返回 429 或 "usage limit reached"，
    C 的 chat() 一遇异常就熔断整轮（_DISABLED=True），一次抖动会让后面所有请求
    全部降级。在接入层重试既不改 C 源码，也不会让一次抖动放大成整局不可用。
    只对「未产生任何数据」的连接错误与 429/5xx 重试，已有响应体的冲突不重试。
    """

    def __init__(self, real):
        self._real = real

    def __getattr__(self, name):
        return getattr(self._real, name)

    def post(self, url, *args, **kwargs):
        is_completion = _COMPLETIONS_SUFFIX in str(url)
        if is_completion:
            try:
                body = kwargs.get("json")
                if isinstance(body, dict) and "reasoning_effort" not in body:
                    body = dict(body)
                    body["reasoning_effort"] = REASONING_EFFORT
                    kwargs["json"] = body
            except Exception:
                pass      # 调优失败绝不能拖垮真正的请求
        return self._post_with_retry(url, args, kwargs, is_completion)

    def _post_with_retry(self, url, args, kwargs, is_completion):
        last_exc = None
        for attempt in range(DEFAULT_RETRY + 1):
            try:
                # 「切换全局配置 + 发出请求」必须原子完成：
                # 请求发出后，鉴权头与 body 已被 requests 取走，之后 iter_lines
                # 只读 resp 对象，不再碰模块全局，因此可以立即放锁。
                # 若只锁「发请求」而不锁「切配置」，并发时 A 的请求可能用上 B 的 key。
                uid = _tls.uid
                if _gate is not None and _apply is not None and uid:
                    with _gate:
                        _apply(uid)
                        resp = self._real.post(url, *args, **kwargs)
                elif _gate is not None:
                    with _gate:
                        resp = self._real.post(url, *args, **kwargs)
                else:
                    resp = self._real.post(url, *args, **kwargs)
            except Exception as e:
                last_exc = e
                if attempt < DEFAULT_RETRY and _retryable_exc(e):
                    time.sleep(RETRY_BACKOFF * (attempt + 1))
                    continue
                raise
            # 只对限流与服务端错误重试；4xx 里的参数错误重试也没用
            if is_completion and attempt < DEFAULT_RETRY and _retryable_status(resp.status_code):
                if _body_hint(resp).find("usage limit") >= 0 or resp.status_code == 429 or resp.status_code >= 500:
                    time.sleep(RETRY_BACKOFF * (attempt + 1))
                    continue
            return resp
        if last_exc:
            raise last_exc
        return self._real.post(url, *args, **kwargs)


def _retryable_status(code: int) -> bool:
    return code == 429 or code >= 500


def _retryable_exc(e: Exception) -> bool:
    """连接层错误可重试；鉴权、参数类错误重试无意义。"""
    name = type(e).__name__
    if name in ("ConnectionError", "Timeout", "ReadTimeout", "ConnectTimeout"):
        return True
    text = str(e).lower()
    return any(x in text for x in ("connection", "timed out", "timeout", "reset"))


def _body_hint(resp) -> str:
    try:
        return str(getattr(resp, "text", "") or "")[:400]
    except Exception:
        return ""


def install(gate=None, apply=None) -> bool:
    """幂等安装。gate 是保护 llm_client 全局配置的那把锁（main.LLM_LOCK）。

    有了 gate 之后，并发才真正成立：
    apply_for(uid) 把全局切到该 uid 的配置，紧接着发出请求（此刻 headers 与 body
    已经在 requests 内部取走），然后立刻放锁。之后的 iter_lines 只读 resp 对象，
    不再碰任何模块全局。所以三个 Agent 可以真并发，而不是排队。
    """
    global _patched, _gate, _apply
    with _lock:
        if gate is not None:
            _gate = gate
        if apply is not None:
            _apply = apply
        if _patched:
            return False
        try:
            from station_graph import llm_client as lc
            real = lc.requests
            if isinstance(real, _RequestsProxy):
                _patched = True
                return False
            lc.requests = _RequestsProxy(real)
            _patched = True
            return True
        except Exception as e:
            print(f"[llm_tuning] 安装失败：{type(e).__name__}: {e}")
            return False


class bound_uid:
    """with bound_uid(uid): ... 该线程内的模型调用自动用这个 uid 的配置。

    线程本地存储保证并发安全：三个 Agent 各跑在自己的线程里，
    互不影响谁在用哪个 key。
    """

    def __init__(self, uid: str):
        self.uid = uid
        self.prev = None

    def __enter__(self):
        self.prev = _tls.uid
        _tls.uid = self.uid
        return self

    def __exit__(self, *exc):
        _tls.uid = self.prev
        return False
