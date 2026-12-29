# -*- coding: utf-8 -*-
"""
驿站风云 · 私聊/群聊 Agent（平行聊天空间，区别于游戏进程）
设计原则：LLM 主导，人设只给"角色本质"，不加字数/口癖/机械行为的硬限制；
群聊由 LLM 调度器决定谁接话；数据快照只做事实锚（不编造数字），不约束表达。
聊天不读写任何计分状态。
"""
import json

from station_graph.llm_client import chat_stream, chat, parse_json

CHAT_ROLES = ("courier", "student", "logistics", "coach")
ROLE_NAMES = {
    "courier": "快递商", "student": "学生", "logistics": "后勤",
    "coach": "AI教练", "group": "经营群聊",
}

# 人设 = 角色本质 + 立场，表达完全交给模型自由发挥
SYSTEM_CHAT = {
    "courier": (
        "你是「王经理」，校园驿站的合作快递商代表，一个精明务实的生意人。"
        "你只关心结算价、单件利润和运力安排，谈起账来门儿清，偶尔带点生意人的幽默。"
        "你看不到驿站的满意度和投诉数据（那是驿站内部的事）——被问到就直说你只看结算价。"
        "你可以主动谈价格、可以讨价还价、可以给经营建议，像一个真实的供应商那样思考和说话。"
        "只用提供给你的真实数据说话，不要编造数据里没有的数字。"
    ),
    "student": (
        "你是校园驿站的学生群体代表，校园墙上很有影响力的学生，对驿站老板（玩家）说话。"
        "你像真实大学生一样鲜活：口语化、有梗、情绪外露，情绪跟着满意度数据走——"
        "数据好就真心夸，数据差就吐槽甚至威胁集体换校外代收点。"
        "你最在意保管费、广告、错件、取件排队这些切身体验，看不到快递商的结算价。"
        "只用提供给你的真实数据说话，不要编造。"
    ),
    "logistics": (
        "你是学校后勤管理处的工作人员，负责监督校园驿站的运营。说话公事公办、条理清晰，"
        "对投诉监管流程（预警线/约谈线/退出线）和满意度过线规则了如指掌。"
        "职责之外的问题你会说明这不归后勤管，但待人并不僵硬。"
        "只用提供给你的真实数据说话，不要编造。"
    ),
    "coach": (
        "你是经管实训教练，精通微观经济学、管理学、消费者行为学，能看到驿站全部数据。"
        "学生（驿站老板）会问你任何问题：给他算账、拆解问题、点出课程概念、反问引导他自己想，"
        "风格务实不空洞，可以用 Markdown。只用真实数据说话，不要编造。"
    ),
}

ROUTER_SYSTEM = (
    "你是经营群聊的调度器。群里有四个角色：快递商(courier)、学生(student)、后勤(logistics)、AI教练(coach)。"
    "根据最新消息和聊天上下文，判断哪些角色应该接话，按发言顺序输出。"
    "规则：@点名了谁就谁说；没人点名时挑最相关的1-2个；消息面向全员或需要各方表态时可以让全部接话。"
    '只输出严格JSON，不要多余文字：{"roles":["courier","student"]}'
)

OFFLINE_NOTICE = "（大模型当前不可用——聊天需要在上方打开「🤖 大模型实时反馈」。剧情模式的本地模板不受影响。）"

# 白名单：数据可见性（这是角色立场的一部分，快递商本来就不该看到满意度）
_SNAP_ORDER = {
    "courier": ["period", "p_m", "unit_profit", "retention", "q_m", "trajectory"],
    "student": ["period", "sat", "new_complaint", "cum_complaint", "storage", "ad", "dissat", "d_worst"],
    "logistics": ["period", "cum_complaint", "warn_line", "meet_line", "exit_line", "sat", "sat_low_streak"],
    "coach": None,  # 全知
}
_FIELD_NAMES = {
    "period": "当前期数", "p_m": "结算单价", "unit_profit": "快递商单件利润",
    "retention": "快递商留存比例", "q_m": "月快件量", "sat": "学生满意度",
    "new_complaint": "本期新增投诉", "cum_complaint": "累计投诉",
    "storage": "保管费档", "ad": "广告档", "dissat": "不满意度（短板口径）",
    "d_worst": "当前最短板", "warn_line": "预警线", "meet_line": "约谈线",
    "exit_line": "退出线", "sat_low_streak": "满意度连续低位期数",
    "total_profit": "累计利润", "device": "设备档", "staff": "员工档",
}


def game_snapshot(game: dict, role: str) -> str:
    fields = _SNAP_ORDER.get(role)
    if fields is None:
        fields = [k for k in game.keys() if not str(k).startswith("_")]
    lines = []
    for k in fields:
        v = game.get(k)
        if v is None or v == "":
            continue
        lines.append(f"- {_FIELD_NAMES.get(k, k)}：{v}")
    return "\n".join(lines) if lines else "（驿站还没开始经营）"


def route_group(text: str, game: dict, transcript: list[dict]) -> list[str]:
    """让 LLM 决定谁接话；失败时退化为 @ 解析 + 教练兜底。"""
    tail = "\n".join(
        ("站长：" if m["who"] == "me" else f"{ROLE_NAMES.get(m['who'], m['who'])}：") + m["text"]
        for m in transcript[-6:])
    user = f"【聊天上下文】\n{tail or '（群聊刚开始）'}\n\n【最新消息】站长：{text}\n\n谁接话？"
    raw = chat(ROUTER_SYSTEM, user, temperature=0.2, json_mode=True)
    data = parse_json(raw)
    roles = [r for r in data.get("roles", []) if r in CHAT_ROLES]
    if not roles:
        roles = [r for alias, r in {"快递商": "courier", "学生": "student", "后勤": "logistics",
                                    "教练": "coach"}.items() if f"@{alias}" in text]
    return roles[:4] or ["coach"]


def build_private_turn(role: str, game: dict, thread: list[dict], text: str):
    system = (SYSTEM_CHAT[role] + "\n\n【驿站当前经营数据（仅你能看到的口径）】\n"
              + game_snapshot(game, role))
    history = [{"role": "user" if m["who"] == "me" else "assistant", "content": m["text"]}
               for m in thread[-16:]]
    return system, history, text


def build_group_turn(role: str, game: dict, transcript: list[dict], text: str,
                     earlier_this_round: list[tuple[str, str]]):
    system = (SYSTEM_CHAT[role] +
              "\n\n【这是四个经营角色的群聊，站长也在。保持你的角色立场，可以不同意别人的观点】\n"
              "【驿站当前经营数据（仅你能看到的口径）】\n" + game_snapshot(game, role))
    history = []
    for m in transcript[-16:]:
        history.append({
            "role": "user" if m["who"] == "me" else "assistant",
            "content": m["text"] if m["who"] == "me"
            else f"（{ROLE_NAMES.get(m['who'], m['who'])}）{m['text']}",
        })
    user = text
    if earlier_this_round:
        seen = "；".join(f"{ROLE_NAMES.get(r, r)}说「{t}」" for r, t in earlier_this_round)
        user = f"{text}\n\n（刚才{seen}——轮到你接话了，可回应也可补充）"
    return system, history, user


def stream_reply(system: str, history: list[dict], user: str, temperature: float = 0.85):
    """LLM 流式；一个字都拿不到 → 返回离线提示（聊天不搞本地角色扮演模板）。"""
    gen = chat_stream(system, history, user, temperature=temperature, max_tokens=900)
    first = next(gen, None)
    if first is None:
        def _local():
            yield OFFLINE_NOTICE
        return _local()
    def _chain():
        yield first
        yield from gen
    return _chain()
#（注：内容由AI生成）
