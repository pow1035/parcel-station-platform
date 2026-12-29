# -*- coding: utf-8 -*-
"""
驿站风云 · edge-tts 中文语音播报
- 按 Agent 角色分配不同中文音色；
- 同一文本+音色只合成一次，mp3 缓存在 assets/tts 目录；
- 任何失败（无网络、包缺失、文本为空）都静默返回 None，页面退回纯文字，不影响主流程。
"""
import asyncio
import hashlib
import os
import re

# 角色 → edge-tts 中文音色
VOICE_MAP = {
    "courier": "zh-CN-YunxiNeural",      # 快递商：年轻男声，干练
    "student": "zh-CN-XiaoxiaoNeural",  # 学生群体：女声，活泼
    "logistics": "zh-CN-YunyangNeural", # 学校后勤：男声，稳重
    "coach": "zh-CN-XiaoyiNeural",      # AI 教练：女声，知性
}

_TTS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "tts")
_MAX_TEXT_LEN = 600   # 单条播报文本上限，过长截断避免音频过大


def _clean_text(text: str) -> str:
    """去掉 Markdown 标记，避免被语音读出来。"""
    if not text:
        return ""
    text = re.sub(r"[#*`>\-]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:_MAX_TEXT_LEN]


def _cache_path(role: str, text: str) -> str:
    voice = VOICE_MAP.get(role, VOICE_MAP["coach"])
    key = hashlib.md5((voice + "|" + text).encode("utf-8")).hexdigest()
    return os.path.join(_TTS_DIR, f"{role}_{key}.mp3")


async def _synthesize(voice: str, text: str, path: str) -> None:
    import edge_tts  # 延迟导入：未安装/不可用时不影响主流程
    communicate = edge_tts.Communicate(text, voice)
    await communicate.save(path)


def get_tts_audio(role: str, text: str) -> str | None:
    """返回可播放的 mp3 本地路径；不可用时返回 None。"""
    clean = _clean_text(text)
    if not clean:
        return None
    path = _cache_path(role, clean)
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return path
    try:
        os.makedirs(_TTS_DIR, exist_ok=True)
        voice = VOICE_MAP.get(role, VOICE_MAP["coach"])
        asyncio.run(_synthesize(voice, clean, path))
        if os.path.exists(path) and os.path.getsize(path) > 0:
            return path
        return None
    except Exception:
        # 静默降级：保留文字，不播报
        return None
