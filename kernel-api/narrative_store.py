# -*- coding: utf-8 -*-
"""kernel-api · 叙事账本（章节游戏层）

职责边界（红线 4 的延伸，见 docs/DESIGN-v4-chapter-game.md 验收 A6）：
- 本模块**只读写** data/users/<uid>/narrative.json，与计分状态完全隔离。
- 不 import game_engine，不 import station_graph，不触碰 ENGINE / leaderboard。
- 计分状态只以「调用方传入的只读快照 dict」形式进入，本模块绝不回写。

账本内容：
- chapters     每章的章首幕 / 会诊 / 要约 / 回应 / 情报 / 插曲 / 约谈
- promises     玩家做过的承诺与是否兑现（记忆生效的唯一依据）
- intel        情报流水（含来源、置信、是否命中真实方向）
- relations    三方关系值（纯叙事，不参与任何计分）
- stance       玩家在会诊里选了「听谁的」
"""
import json
import os
import threading
import time
from pathlib import Path

FILE_NAME = "narrative.json"
MAX_CHAPTERS = 8          # 7 期 + 终局，留一格余量
MAX_INTEL = 60


def _now() -> float:
    return time.time()


class NarrativeStore:
    """按 uid 隔离的叙事账本。线程安全，落盘用原子替换。"""

    def __init__(self, data_dir: Path):
        self._users_dir = Path(data_dir) / "users"
        self._users_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    # ---------------- 磁盘 ----------------
    def _path(self, uid: str) -> Path:
        safe = "".join(ch for ch in str(uid) if ch.isalnum() or ch in "-_.@")
        return self._users_dir / (safe or "local-dev") / FILE_NAME

    def _load(self, uid: str) -> dict:
        try:
            with open(self._path(uid), "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and "chapters" in data:
                return data
        except Exception:
            pass
        return self._fresh()

    def _save(self, uid: str, data: dict) -> None:
        p = self._path(uid)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(str(tmp), str(p))

    @staticmethod
    def _fresh() -> dict:
        return {
            "chapters": [],
            "promises": [],
            "intel": [],
            "relations": {"courier": 0, "student": 0, "logistics": 0},
            "stance": None,
            "updated_at": _now(),
        }

    # ---------------- 对外视图 ----------------
    def view(self, uid: str) -> dict:
        with self._lock:
            return self._load(uid)

    def chapter_of(self, uid: str, chapter: int) -> dict:
        """取（或补建）某一章的记录容器。"""
        data = self._load(uid)
        for ch in data["chapters"]:
            if int(ch.get("chapter", 0)) == int(chapter):
                return ch
        ch = {"chapter": int(chapter), "scene": None, "briefing": None,
              "offer": None, "offer_response": None, "intel": [],
              "incident": None, "interview": None, "asks_used": 0,
              "params": None, "created_at": _now()}
        data["chapters"].append(ch)
        data["chapters"] = data["chapters"][-MAX_CHAPTERS:]
        self._save(uid, data)
        return ch

    # ---------------- 读取上下文（喂给 Agent） ----------------
    def digest(self, uid: str, chapter: int) -> dict:
        """给 Agent 的账本摘要。只含有叙事价值的历史，不含任何计分数字。"""
        with self._lock:
            data = self._load(uid)
        prev = [c for c in data["chapters"] if int(c.get("chapter", 0)) < int(chapter)]
        prev.sort(key=lambda c: int(c.get("chapter", 0)))
        kept, broken = [], []
        for p in data["promises"]:
            if p.get("kept") is None:
                continue          # 尚未结算的承诺不算违约，也不夸成兑现
            (kept if p.get("kept") else broken).append(p)
        return {
            "previous_chapters": [
                {"chapter": c.get("chapter"), "title": (c.get("scene") or {}).get("title", "")}
                for c in prev
            ],
            "promises_kept": [
                {"from": p.get("from"), "ask": p.get("ask"), "chapter": p.get("chapter")}
                for p in kept[-4:]
            ],
            "promises_broken": [
                {"from": p.get("from"), "ask": p.get("ask"), "chapter": p.get("chapter")}
                for p in broken[-4:]
            ],
            "intel_recent": [
                {"source": i.get("source"), "text": i.get("text"), "chapter": i.get("chapter")}
                for i in data["intel"][-6:]
            ],
            "stance": data.get("stance"),
            "relations": data.get("relations") or {},
            "last_offer": next((c.get("offer") for c in reversed(prev) if c.get("offer")), None),
        }

    def digest_text(self, uid: str, chapter: int) -> str:
        """把 digest 压成一段自然语言，直接拼进 system 提示词。"""
        d = self.digest(uid, chapter)
        lines = []
        if d["previous_chapters"]:
            lines.append("已走过的章节：" + "、".join(
                f"第{c['chapter']}章「{c['title']}」" for c in d["previous_chapters"]))
        if d["promises_kept"]:
            lines.append("你过去兑现过的承诺：" + "；".join(
                f"（第{p['chapter']}章）{p['from']}要求「{p['ask']}」，你做到了" for p in d["promises_kept"]))
        if d["promises_broken"]:
            lines.append("你过去违背过的承诺：" + "；".join(
                f"（第{p['chapter']}章）{p['from']}要求「{p['ask']}」，你没有兑现" for p in d["promises_broken"]))
        if d["intel_recent"]:
            lines.append("你手里已有的情报：" + "；".join(
                f"{i['source']}说过「{i['text']}」" for i in d["intel_recent"]))
        if d["stance"]:
            lines.append(f"你在会诊时选择站在「{d['stance']}」这一边。")
        rel = d.get("relations") or {}
        if rel:
            lines.append("三方对你的态度（负数冷淡，正数亲近）：" +
                         "、".join(f"{k} {v:+d}" for k, v in rel.items()))
        return "\n".join(lines) if lines else "（这是第一章，还没有任何历史。）"

    # ---------------- 写入 ----------------
    def set_scene(self, uid: str, chapter: int, scene: dict) -> None:
        with self._lock:
            data = self._load(uid)
            for ch in data["chapters"]:
                if int(ch.get("chapter", 0)) == int(chapter):
                    ch["scene"] = scene
                    break
            else:
                data["chapters"].append({
                    "chapter": int(chapter), "scene": scene, "briefing": None,
                    "offer": None, "offer_response": None, "intel": [],
                    "incident": None, "interview": None, "asks_used": 0,
                    "params": None, "created_at": _now()})
                data["chapters"] = data["chapters"][-MAX_CHAPTERS:]
            data["updated_at"] = _now()
            self._save(uid, data)

    def set_briefing(self, uid: str, chapter: int, briefing: dict) -> None:
        self._patch_chapter(uid, chapter, "briefing", briefing)

    def set_offer(self, uid: str, chapter: int, offer: dict) -> None:
        self._patch_chapter(uid, chapter, "offer", offer)

    def set_incident(self, uid: str, chapter: int, incident: dict) -> None:
        self._patch_chapter(uid, chapter, "incident", incident)

    def set_interview(self, uid: str, chapter: int, interview: dict) -> None:
        self._patch_chapter(uid, chapter, "interview", interview)

    def set_params(self, uid: str, chapter: int, params: dict) -> None:
        self._patch_chapter(uid, chapter, "params", params)

    def _patch_chapter(self, uid: str, chapter: int, key: str, value) -> None:
        with self._lock:
            data = self._load(uid)
            for ch in data["chapters"]:
                if int(ch.get("chapter", 0)) == int(chapter):
                    ch[key] = value
                    break
            else:
                data["chapters"].append({
                    "chapter": int(chapter), "scene": None, "briefing": None,
                    "offer": None, "offer_response": None, "intel": [],
                    "incident": None, "interview": None, "asks_used": 0,
                    "params": None, key: value, "created_at": _now()})
                data["chapters"] = data["chapters"][-MAX_CHAPTERS:]
            data["updated_at"] = _now()
            self._save(uid, data)

    def record_offer_response(self, uid: str, chapter: int, response: dict) -> None:
        """记录玩家对要约的回应；accept 才进 promises（待下章兑现校验）。"""
        with self._lock:
            data = self._load(uid)
            offer = None
            for ch in data["chapters"]:
                if int(ch.get("chapter", 0)) == int(chapter) and ch.get("offer"):
                    ch["offer_response"] = response
                    offer = ch["offer"]
                    break
            if offer and response.get("action") in ("accept", "counter_accept"):
                data["promises"].append({
                    "from": offer.get("from"),
                    "ask": offer.get("ask"),
                    "condition": offer.get("condition"),
                    "give": offer.get("give"),
                    "chapter": int(chapter),
                    "kept": None,          # 下一章执行时校验
                })
            if offer and response.get("action") == "reject":
                rel = data.setdefault("relations", {})
                who = str(offer.get("from") or "")
                if who in rel:
                    rel[who] = int(rel.get(who, 0)) - 1
            data["updated_at"] = _now()
            self._save(uid, data)

    def settle_promises(self, uid: str, chapter: int, params: dict) -> list:
        """执行本期时校验：已接受的要约里，condition 是否被玩家真正做到。

        condition 形如 {"param": "merchant_price", "op": ">=", "value": 0.52}。
        要约在本章会诊时提出，约束的正是玩家本草要提交的参数，因此本草执行时结算。
        只读判断，绝不改 params、绝不改分数。返回本条被结算的承诺列表。
        """
        settled = []
        with self._lock:
            data = self._load(uid)
            for p in data["promises"]:
                if p.get("kept") is not None:
                    continue
                if int(p.get("chapter", 0)) > int(chapter):
                    continue
                p["kept"] = _check_condition(p.get("condition"), params)
                settled.append(dict(p))
                rel = data.setdefault("relations", {})
                who = str(p.get("from") or "")
                if who in rel:
                    rel[who] = int(rel.get(who, 0)) + (1 if p["kept"] else -2)
            data["updated_at"] = _now()
            self._save(uid, data)
        return settled

    def add_intel(self, uid: str, chapter: int, item: dict) -> None:
        with self._lock:
            data = self._load(uid)
            item = dict(item)
            item["chapter"] = int(chapter)
            item["ts"] = _now()
            data["intel"].append(item)
            data["intel"] = data["intel"][-MAX_INTEL:]
            for ch in data["chapters"]:
                if int(ch.get("chapter", 0)) == int(chapter):
                    ch.setdefault("intel", []).append(item)
                    ch["asks_used"] = int(ch.get("asks_used", 0)) + 1
                    break
            data["updated_at"] = _now()
            self._save(uid, data)

    def set_stance(self, uid: str, who: str) -> None:
        with self._lock:
            data = self._load(uid)
            data["stance"] = who
            rel = data.setdefault("relations", {})
            if who in rel:
                rel[who] = int(rel.get(who, 0)) + 1
            data["updated_at"] = _now()
            self._save(uid, data)

    def set_choice(self, uid: str, chapter: int, kind: str, choice: dict) -> None:
        """记录约谈 / 插曲的选择（纯叙事分支）。"""
        with self._lock:
            data = self._load(uid)
            for ch in data["chapters"]:
                if int(ch.get("chapter", 0)) == int(chapter):
                    ch[f"{kind}_choice"] = choice
                    break
            data["relations"] = data.get("relations") or {"courier": 0, "student": 0, "logistics": 0}
            who = str(choice.get("affects") or "")
            if who in data["relations"]:
                data["relations"][who] += int(choice.get("delta", 0) or 0)
            data["updated_at"] = _now()
            self._save(uid, data)

    def reset(self, uid: str) -> None:
        with self._lock:
            self._save(uid, self._fresh())

    def asks_used(self, uid: str, chapter: int) -> int:
        with self._lock:
            data = self._load(uid)
        for ch in data["chapters"]:
            if int(ch.get("chapter", 0)) == int(chapter):
                return int(ch.get("asks_used", 0) or 0)
        return 0


def _check_condition(cond, params) -> bool:
    """只读校验要约条件是否满足。条件缺失视为未承诺具体数值，按兑现计。"""
    if not cond or not isinstance(cond, dict):
        return True
    key = str(cond.get("param") or "")
    op = str(cond.get("op") or "")
    try:
        want = float(cond.get("value"))
    except (TypeError, ValueError):
        return True
    if not isinstance(params, dict) or key not in params:
        return False
    try:
        got = float(params[key])
    except (TypeError, ValueError):
        return False
    if op == ">=":
        return got >= want
    if op == ">":
        return got > want
    if op == "<=":
        return got <= want
    if op == "<":
        return got < want
    if op == "==":
        return abs(got - want) < 1e-9
    return True
