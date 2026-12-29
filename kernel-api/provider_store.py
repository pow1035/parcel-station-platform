# -*- coding: utf-8 -*-
"""kernel-api · 模型接入（两层：平台默认 + 用户覆盖）

模型解析优先级（每个请求按 uid 现算，绝不让一个人的设置影响另一个人）：
1. 用户覆盖：data/users/<uid>/provider.json（用户在「模型」页自己接的服务）
2. 平台默认：data/provider.default.json，或环境变量
   STATION_DEFAULT_BASE_URL / STATION_DEFAULT_MODEL / STATION_DEFAULT_API_KEY
3. 都没有 → 未接入

为什么必须是两层：
station_graph.llm_client 用的是模块级全局变量（ARK_API_KEY 等），进程内只有一份。
早期实现把用户接入配置也写成全站唯一的一份文件，结果是「谁最后保存谁生效」，
而且任何人点「清除」会把所有人的模型一起清掉。现在改为：配置按 uid 分开存，
每次用到模型之前，按当前 uid 解析出该用户的生效配置并写进 llm_client 的全局，
用完即止（调用方需持有 LLM_LOCK，见 main.py）。

密钥只留服务端：接口一律只回掩码 key_hint，永不回明文。
"""
import json
import os
import threading
import time
from pathlib import Path

PROBE_TIMEOUT = 20          # 列表 / 探活超时（秒）
PROBE_MAX_TOKENS = 16
DEFAULT_FILE = "provider.default.json"
USER_FILE = "provider.json"


class ProviderError(Exception):
    """接入配置校验错误：路由层转 400 + {"detail": 中文原因}。"""


def _normalize_base_url(raw: str) -> str:
    url = str(raw or "").strip().rstrip("/")
    if not url:
        raise ProviderError("请填写 Base URL")
    if not (url.startswith("http://") or url.startswith("https://")):
        raise ProviderError("Base URL 需以 http:// 或 https:// 开头")
    host = url.split("//", 1)[1].split("/", 1)[0].split(":", 1)[0].lower()
    if url.startswith("http://") and host not in ("127.0.0.1", "localhost", "::1"):
        raise ProviderError("http 只允许本机地址；外部服务请使用 https")
    return url


def key_hint(api_key: str) -> str:
    """密钥掩码：只暴露首 3 位与末 4 位，够用户确认是自己那把。"""
    key = str(api_key or "")
    if not key:
        return ""
    if len(key) <= 8:
        return "*" * len(key)
    return key[:3] + "*" * 6 + key[-4:]


def _read_cfg(path: Path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and data.get("base_url") and data.get("model"):
            return {
                "base_url": str(data.get("base_url")),
                "model": str(data.get("model")),
                "api_key": str(data.get("api_key") or ""),
                "updated_at": float(data.get("updated_at") or 0.0),
            }
    except Exception:
        pass
    return None


def _write_cfg(path: Path, cfg) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


# 推理型模型关键词：这些模型会先产 reasoning_content，需要更大的输出预算
_REASONING_HINTS = ("reasoner", "reasoning", "r1", "glm-5", "glm-4.5", "qwq", "thinking",
                    "o1", "o3", "o4", "-think")
# 用户口径：额度自己承担，参数一律开满，优先质量与完整度而不是省 token。
# 推理模型实测思考约 800 至 1800 token，正文 200 至 400，给 8000 是「绝对够用」。
READ_TIMEOUT = 120                # 等下一个数据块的上限（秒）：要装得下推理模型的思考期
CONNECT_TIMEOUT = 15              # 建连上限（秒）
DEFAULT_MAX_TOKENS = 8000         # 推理模型
PLAIN_MAX_TOKENS = 4000           # 普通模型（C 原值 200 是为压缩等待，会截断长复盘）


def _token_budget(model: str) -> int:
    """按模型名给输出预算。一律给足，不为省 token 牺牲完整度。"""
    name = str(model or "").lower()
    if any(h in name for h in _REASONING_HINTS):
        return DEFAULT_MAX_TOKENS
    return PLAIN_MAX_TOKENS


class ProviderStore:
    """两层模型接入：平台默认 + 按用户覆盖。"""

    def __init__(self, data_dir: Path):
        self._data_dir = Path(data_dir)
        self._users_dir = self._data_dir / "users"
        self._default_path = self._data_dir / DEFAULT_FILE
        self._legacy_path = self._data_dir / USER_FILE
        self._lock = threading.RLock()
        self._default = self._load_default()
        self._migrate_legacy()

    # ---------- 平台默认 ----------
    def _load_default(self):
        """环境变量优先（部署时用），其次读默认配置文件。"""
        env_key = os.environ.get("STATION_DEFAULT_API_KEY", "").strip()
        env_base = os.environ.get("STATION_DEFAULT_BASE_URL", "").strip()
        env_model = os.environ.get("STATION_DEFAULT_MODEL", "").strip()
        if env_key and env_base and env_model:
            return {"base_url": env_base.rstrip("/"), "model": env_model,
                    "api_key": env_key, "updated_at": 0.0}
        return _read_cfg(self._default_path)

    def default_summary(self) -> dict:
        with self._lock:
            cfg = self._default
            if not cfg:
                return {"configured": False, "base_url": "", "model": "",
                        "key_hint": "", "updated_at": 0.0}
            return {"configured": bool(cfg["api_key"]), "base_url": cfg["base_url"],
                    "model": cfg["model"], "key_hint": key_hint(cfg["api_key"]),
                    "updated_at": cfg["updated_at"]}

    def set_default(self, base_url: str, model: str, api_key: str) -> dict:
        """管理员写入平台默认（只有运维会调；页面上不暴露此入口）。"""
        url = _normalize_base_url(base_url)
        name = str(model or "").strip()
        key = str(api_key or "").strip()
        if not name:
            raise ProviderError("请填写默认模型名")
        if not key:
            raise ProviderError("请填写默认 API Key")
        cfg = {"base_url": url, "model": name, "api_key": key, "updated_at": time.time()}
        with self._lock:
            _write_cfg(self._default_path, cfg)
            self._default = cfg
        return self.default_summary()

    # ---------- 用户覆盖 ----------
    def _user_path(self, uid: str) -> Path:
        safe = "".join(ch for ch in str(uid) if ch.isalnum() or ch in "-_.@")
        return self._users_dir / (safe or "local-dev") / USER_FILE

    def _load_user(self, uid: str):
        return _read_cfg(self._user_path(uid))

    def _migrate_legacy(self) -> None:
        """旧版只有一份全站共用的 data/provider.json：把它升级为平台默认，
        避免升级后所有人的模型配置凭空消失。"""
        legacy = _read_cfg(self._legacy_path)
        if not legacy:
            return
        if self._default is None:
            try:
                _write_cfg(self._default_path, legacy)
                self._default = legacy
            except Exception:
                pass
        try:
            self._legacy_path.unlink()
        except Exception:
            pass

    # ---------- 解析 ----------
    def resolve(self, uid: str):
        """返回 (cfg, source)，source 为 "user" / "default" / ""。"""
        with self._lock:
            u = self._load_user(uid)
            if u and u.get("api_key"):
                return u, "user"
            if self._default and self._default.get("api_key"):
                return self._default, "default"
            return None, ""

    def apply_for(self, uid: str):
        """把该 uid 的生效配置写进 llm_client 的模块全局，并返回来源。
        调用方必须持有 LLM_LOCK（llm_client 的全局是进程内唯一的一份）。

        同时按模型能力给足 token 预算。C 把 LLM_MAX_TOKENS 写死为 200，
        那是给「纯聊天模型」调的压缩值；推理模型（如 GLM-5.3、deepseek-reasoner）
        会先输出 reasoning_content，200 token 全被思考吃掉，content 恒为空，
        表现为「模型没有返回内容」。这里不改 C 源码，只在接入层把预算调够。
        """
        from station_graph import llm_client as lc
        cfg, source = self.resolve(uid)
        with self._lock:
            if cfg:
                lc.ARK_BASE_URL = cfg["base_url"]
                lc.ARK_MODEL = cfg["model"]
                lc.ARK_API_KEY = cfg["api_key"]
                lc.LLM_MAX_TOKENS = _token_budget(cfg["model"])
                # 推理模型在 thinking 阶段不发任何 SSE 数据，C 的 30 秒读超时会在
                # 它开口之前就判死（表现为「模型没有返回内容」）。这里放宽到 120 秒。
                lc.LLM_TIMEOUT_READ = READ_TIMEOUT
                lc.LLM_TIMEOUT_CONNECT = CONNECT_TIMEOUT
            else:
                lc.ARK_BASE_URL = ""
                lc.ARK_MODEL = ""
                lc.ARK_API_KEY = ""
                lc.LLM_MAX_TOKENS = 200
            lc._DISABLED = False       # 换配置后重新给一次机会，不沿用上次熔断
        return source

    # ---------- 对外视图 ----------
    def summary(self, uid: str) -> dict:
        cfg, source = self.resolve(uid)
        if not cfg:
            return {"configured": False, "base_url": "", "model": "", "key_hint": "",
                    "updated_at": 0.0, "source": "", "default_available":
                    bool(self._default and self._default.get("api_key"))}
        return {
            "configured": True,
            "base_url": cfg["base_url"],
            "model": cfg["model"],
            "key_hint": key_hint(cfg["api_key"]),
            "updated_at": cfg["updated_at"],
            "source": source,                       # user = 自有覆盖；default = 平台默认
            "default_available": bool(self._default and self._default.get("api_key")),
        }

    def configured(self, uid: str) -> bool:
        cfg, _ = self.resolve(uid)
        return bool(cfg and cfg.get("api_key"))

    def model(self, uid: str) -> str:
        cfg, _ = self.resolve(uid)
        return cfg["model"] if cfg else ""

    def raw(self, uid: str):
        """内部使用：返回该 uid 生效配置的副本（含明文密钥，探活/列表用）。"""
        cfg, _ = self.resolve(uid)
        return dict(cfg) if cfg else None

    def has_user_override(self, uid: str) -> bool:
        u = self._load_user(uid)
        return bool(u and u.get("api_key"))

    # ---------- 写入 ----------
    def save(self, uid: str, base_url: str, model: str, api_key=None) -> dict:
        """保存该用户自己的接入配置（覆盖平台默认）。
        api_key 为空时沿用该用户已保存的密钥；再没有就沿用平台默认的密钥。"""
        url = _normalize_base_url(base_url)
        name = str(model or "").strip()
        if not name:
            raise ProviderError("请先获取模型列表并选择一个模型")
        with self._lock:
            prev = self._load_user(uid) or {}
            fallback = prev.get("api_key") or (self._default or {}).get("api_key", "")
            key = str(api_key).strip() if api_key is not None and str(api_key).strip() else fallback
            if not key:
                raise ProviderError("请填写 API Key")
            cfg = {"base_url": url, "model": name, "api_key": key,
                   "updated_at": time.time()}
            _write_cfg(self._user_path(uid), cfg)
        return self.summary(uid)

    def clear(self, uid: str) -> dict:
        """清除该用户的覆盖配置，回落到平台默认（不影响其他任何人）。"""
        with self._lock:
            p = self._user_path(uid)
            try:
                p.unlink()
            except FileNotFoundError:
                pass
            except Exception:
                pass
        return self.summary(uid)


# ---------- 探活 / 列表（都在服务端发起，绕开浏览器 CORS） ----------
def _requests():
    import requests
    return requests


def list_models(base_url: str, api_key: str) -> list:
    url = _normalize_base_url(base_url)
    headers = {"Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    try:
        resp = _requests().get(f"{url}/models", headers=headers, timeout=PROBE_TIMEOUT)
    except Exception as e:
        raise ProviderError(f"无法连接到模型服务：{type(e).__name__}")
    if resp.status_code >= 400:
        raise ProviderError(f"模型服务返回 {resp.status_code}：{resp.text[:160]}")
    try:
        data = resp.json()
    except Exception:
        raise ProviderError("模型服务的模型列表不是合法 JSON，请确认这是 OpenAI 兼容接口")
    items = data.get("data") if isinstance(data, dict) else None
    if items is None and isinstance(data, dict):
        items = data.get("models")
    out = []
    for item in items or []:
        mid = item.get("id") if isinstance(item, dict) else item
        if isinstance(mid, str) and mid and mid not in out:
            out.append(mid)
    return out


def test_chat(base_url: str, api_key: str, model: str) -> str:
    url = _normalize_base_url(base_url)
    name = str(model or "").strip()
    if not name:
        raise ProviderError("请先选择一个模型")
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    payload = {"model": name, "messages": [{"role": "user", "content": "连接测试，请回复：OK"}],
               "max_tokens": PROBE_MAX_TOKENS, "stream": False}
    try:
        resp = _requests().post(f"{url}/chat/completions", headers=headers, json=payload,
                                timeout=PROBE_TIMEOUT, verify=False)
    except Exception as e:
        raise ProviderError(f"无法连接到模型服务：{type(e).__name__}")
    if resp.status_code >= 400:
        raise ProviderError(f"模型服务返回 {resp.status_code}：{resp.text[:160]}")
    try:
        data = resp.json()
        return str(data["choices"][0]["message"].get("content") or "").strip()
    except Exception:
        raise ProviderError("模型返回内容无法解析，请确认这是 OpenAI 兼容接口")
