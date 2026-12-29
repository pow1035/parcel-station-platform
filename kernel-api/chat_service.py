# -*- coding: utf-8 -*-
"""
kernel-api · 对话层（平行聊天空间）
- 按用户 uid 存 data/users/<uid>/chats.json
- 群聊：先 chat_bot.route_group 一次调度，再按序 build_group_turn + stream_reply
- 私聊：build_private_turn + stream_reply
- game 快照只来自会话的只读副本 game_ref（刷新时拷贝，绝不回写）
- 红线：聊天不读写任何计分状态
"""
import json
import threading
import time
import uuid
from pathlib import Path

from station_graph import chat_bot

GROUP_TITLE = "经营群聊"      # 契约：群聊固定一条种子会话「经营群聊」
GROUP_ID = "group"
PRIVATE_ROLES = ("courier", "student", "logistics", "coach")


class ChatError(Exception):
    """业务校验错误：路由层转成 400/404 + {"detail": 中文原因}。"""


def _now() -> float:
    return time.time()


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


class ChatStore:
    def __init__(self, data_dir: Path):
        self._data_dir = Path(data_dir)
        self._users_dir = self._data_dir / "users"
        self._users_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    # ---------- 存取 ----------
    def _path(self, uid: str) -> Path:
        safe = "".join(ch for ch in str(uid) if ch.isalnum() or ch in "-_.@")
        return self._users_dir / (safe or "local-dev") / "chats.json"

    def _load(self, uid: str):
        p = self._path(uid)
        try:
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                return data
        except Exception:
            pass
        return None

    def _save(self, uid: str, convs: list) -> None:
        p = self._path(uid)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(convs, f, ensure_ascii=False, indent=2)
        import os
        os.replace(str(tmp), str(p))

    def _ensure_seed(self, convs: list) -> list:
        """群聊固定一条种子会话「经营群聊」。"""
        if any(c["id"] == GROUP_ID for c in convs):
            return convs
        convs.insert(0, {
            "id": GROUP_ID,
            "title": GROUP_TITLE,
            "kind": "group",
            "updated_at": _now(),
            "unread": 0,
            "messages": [],
            "game_ref": None,
        })
        return convs

    def list_conversations(self, uid: str) -> list:
        with self._lock:
            convs = self._load(uid)
            if convs is None:
                convs = []
                self._save(uid, self._ensure_seed(convs))
            return self._ensure_seed(convs)

    def create_conversation(self, uid: str, kind: str, role: str | None = None) -> dict:
        with self._lock:
            convs = self._ensure_seed(self._load(uid) or [])
            if kind == "group":
                conv = {
                    "id": _new_id("grp"), "title": GROUP_TITLE, "kind": "group",
                    "updated_at": _now(), "unread": 0, "messages": [], "game_ref": None,
                }
            elif kind == "private":
                if role not in PRIVATE_ROLES:
                    raise ChatError("私聊会话 role 必须是 courier、student、logistics、coach 之一")
                conv = {
                    "id": _new_id("pv"), "title": chat_bot.ROLE_NAMES.get(role, role),
                    "kind": "private", "role": role,
                    "updated_at": _now(), "unread": 0, "messages": [], "game_ref": None,
                }
            else:
                raise ChatError("kind 必须是 group 或 private")
            convs.append(conv)
            self._save(uid, convs)
            return conv

    def delete_conversation(self, uid: str, conv_id: str) -> None:
        with self._lock:
            convs = self._ensure_seed(self._load(uid) or [])
            before = len(convs)
            convs = [c for c in convs if c["id"] != conv_id]
            if len(convs) == before:
                raise ChatError("会话不存在或已删除")
            self._save(uid, convs)

    def get_conversation(self, uid: str, conv_id: str) -> dict:
        convs = self.list_conversations(uid)
        for c in convs:
            if c["id"] == conv_id:
                return c
        raise ChatError("会话不存在")

    # ---------- 消息入队（POST 立即返回） ----------
    def enqueue_message(self, uid: str, conv_id: str, text: str, tools: dict | None = None) -> dict:
        """追加用户消息并登记待回复工单；HTTP 立即返回，回复走 SSE。
        tools: {"web_search": bool, "files": [{name, text}], "url": str}（可选，工具层参数）。"""
        text = str(text or "").strip()
        if not text:
            raise ChatError("消息内容不能为空")
        with self._lock:
            convs = self._ensure_seed(self._load(uid) or [])
            conv = next((c for c in convs if c["id"] == conv_id), None)
            if conv is None:
                raise ChatError("会话不存在")
            if conv["kind"] == "private" and not conv.get("role"):
                raise ChatError("私聊会话缺少角色，无法回复")
            ticket = _new_id("t")
            conv["messages"].append({"who": "me", "text": text, "ts": _now()})
            conv["updated_at"] = _now()
            conv.setdefault("pending", []).append({
                "ticket": ticket,
                "text": text,
                "at": _now(),
                "me_index": len(conv["messages"]) - 1,
                "tools": tools or {},
            })
            self._save(uid, convs)
            return {"ticket": ticket, "conversation": conv}

    def pop_ticket(self, uid: str, conv_id: str, ticket: str):
        """SSE 开始前取走工单（幂等：不存在返回 None）。"""
        with self._lock:
            convs = self._ensure_seed(self._load(uid) or [])
            conv = next((c for c in convs if c["id"] == conv_id), None)
            if conv is None:
                raise ChatError("会话不存在")
            pend = conv.get("pending", [])
            item = next((t for t in pend if t["ticket"] == ticket), None)
            if item is None:
                return None
            pend.remove(item)
            self._save(uid, convs)
            return item

    # ---------- 回复写回（SSE 流结束时调用） ----------
    def append_reply(self, uid: str, conv_id: str, role: str, text: str) -> None:
        with self._lock:
            convs = self._ensure_seed(self._load(uid) or [])
            conv = next((c for c in convs if c["id"] == conv_id), None)
            if conv is None:
                raise ChatError("会话不存在")
            conv["messages"].append({"who": role, "text": text, "ts": _now()})
            conv["updated_at"] = _now()
            conv["unread"] = int(conv.get("unread", 0)) + 1
            self._save(uid, convs)

    def mark_read(self, uid: str, conv_id: str) -> None:
        with self._lock:
            convs = self._ensure_seed(self._load(uid) or [])
            conv = next((c for c in convs if c["id"] == conv_id), None)
            if conv is None:
                raise ChatError("会话不存在")
            conv["unread"] = 0
            self._save(uid, convs)

    # ---------- game_ref 只读副本 ----------
    def refresh_game(self, uid: str, conv_id: str, snapshot: dict | None) -> dict:
        with self._lock:
            convs = self._ensure_seed(self._load(uid) or [])
            conv = next((c for c in convs if c["id"] == conv_id), None)
            if conv is None:
                raise ChatError("会话不存在")
            conv["game_ref"] = dict(snapshot or {})
            self._save(uid, convs)
            return conv

    def set_game_ref_if_absent(self, uid: str, conv_id: str, snapshot: dict | None) -> None:
        """发消息时若会话还没有 game_ref，就按当前快照补一份（只读副本）。"""
        if snapshot is None:
            return
        with self._lock:
            convs = self._ensure_seed(self._load(uid) or [])
            conv = next((c for c in convs if c["id"] == conv_id), None)
            if conv is None:
                return
            if conv.get("game_ref"):
                return
            conv["game_ref"] = dict(snapshot)
            self._save(uid, convs)
