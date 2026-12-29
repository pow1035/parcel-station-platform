# -*- coding: utf-8 -*-
"""kernel-api · 章节叙事 Agent 层（导演 / 要约 / 情报 / 约谈）

核心原则（docs/DESIGN-v4-chapter-game.md）：
- P1 数字归数学，剧情归 Agent：本模块只吃只读快照、只吐文本，绝不写任何计分数字。
- P2 剧情层不设模板降级：模型不可用就抛 NarrativeUnavailable（转 409），
  调用失败或输出不可用抛 NarrativeFailed（转 502），页面上绝不出现任何模板文案替代。
  这是「吃 agent」唯一可验证的证明方式。
- 情报方向永不出错：Agent 必须返回结构化 direction 字段，与真实符号比对后才放行。
"""
import json

from station_graph.llm_client import chat, parse_json

PARAM_DOMAIN = {
    "merchant_price": (0.30, 0.90, float),
    "storage_level": (0, 2, int),
    "station_ad": (0, 2, int),
    "cabinet_hardware": ("低", "高", str),
    "staff_budget": ("低", "高", str),
}
ROLE_LABEL = {"courier": "快递商", "student": "学生", "logistics": "后勤", "coach": "教练"}

# 七章结构：章名由 Agent 依据状态生成，这里只给教学锚与待解矛盾，不给成品文案
CHAPTERS = [
    {"chapter": 1, "anchor": "参与约束与定价锚定", "course": "微观经济学",
     "conflict": "低价抢量与上游翻脸"},
    {"chapter": 2, "anchor": "满意度滞后一期传导", "course": "消费者行为学",
     "conflict": "当期利润与下期件量"},
    {"chapter": 3, "anchor": "木桶短板与要素配置", "course": "管理学",
     "conflict": "排队投诉与设备折旧"},
    {"chapter": 4, "anchor": "控制标准与偏差检测", "course": "管理学",
     "conflict": "增收档位与投诉累积"},
    {"chapter": 5, "anchor": "危机管理与利益相关者", "course": "管理学",
     "conflict": "整改成本与现金流"},
    {"chapter": 6, "anchor": "边际收益递减", "course": "微观经济学",
     "conflict": "冲量与口碑崩塌"},
    {"chapter": 7, "anchor": "约束条件下的目标达成", "course": "综合",
     "conflict": "清算与收尾"},
]
TOTAL_CHAPTERS = 7

# 插曲候选池：触发条件确定性判定（可复现、可测），展开由 Agent 决定
INCIDENTS = [
    {"key": "capacity_cut", "when": lambda s, r: float(r.get("merchant_survive_ratio", 1) or 1) < 0.5,
     "hook": "上游运力收缩，快递商开始减班"},
    {"key": "boycott", "when": lambda s, r: float(s.get("sat", 80) or 80) < 60 and int((r.get("storage_level") or 0)) >= 2,
     "hook": "学生因为保管费酝酿联合抵制"},
    {"key": "audit", "when": lambda s, r: 50 <= float(s.get("cum_complaint", 0) or 0) < 100,
     "hook": "后勤启动不定期抽查"},
    {"key": "cash_crunch", "when": lambda s, r: int(r.get("consec_loss") or s.get("consec_loss") or 0) >= 2,
     "hook": "连续亏损，现金流告急"},
    {"key": "word_of_mouth", "when": lambda s, r: float(r.get("sat_change", 0) or 0) <= -6,
     "hook": "口碑在校园墙上急剧恶化"},
]

NO_MODEL = ("尚未接入模型。章节剧情全部由你自己的模型实时生成，"
            "请先到「模型」页接入 OpenAI 兼容服务。")


class NarrativeUnavailable(Exception):
    """模型未接入：路由层转 409，页面显示接入提示，不做模板替代。"""


class NarrativeFailed(Exception):
    """模型已接入但调用失败或输出不可用：路由层转 502，提示重试。"""


def _ask(system: str, user: str, temperature: float = 0.8, json_mode: bool = False) -> str:
    from station_graph import llm_client as _lc
    text = chat(system, user, temperature=temperature, json_mode=json_mode)
    text = (text or "").strip()
    if not text:
        # 区分「没接入」与「接入了但这次没成」：前者引导去配置，后者引导重试
        if _lc._DISABLED:
            raise NarrativeFailed("模型调用失败，本章剧情没有生成。请检查「模型」页的配置后重试。")
        raise NarrativeFailed("模型这次没有返回内容，请重试。")
    return text


def _ask_json(system: str, user: str, temperature: float = 0.6) -> dict:
    raw = _ask(system, user, temperature=temperature, json_mode=True)
    data = parse_json(raw)
    if not isinstance(data, dict) or not data:
        raise NarrativeFailed("模型返回的内容无法解析为结构化结果，请重试。")
    return data


# ============================================================
# 只读快照 → 提示词事实块（数字全部来自 math_core，这里只做格式化）
# ============================================================
def facts_text(state: dict, result: dict, chapter: int) -> str:
    r = result or {}
    lines = [f"当前是第 {chapter} 章（共 {TOTAL_CHAPTERS} 章）。"]
    if state.get("period"):
        lines.append(f"已完成 {state.get('last_period') or 0} 期经营。")
    lines.append(f"学生满意度 {float(state.get('sat', 80) or 80):.1f} 分"
                 f"（上期变化 {float(r.get('sat_change', 0) or 0):+.1f}）。")
    lines.append(f"累计投诉 {float(state.get('cum_complaint', 0) or 0):.0f} 起。")
    lines.append(f"累计利润 {float(state.get('total_profit', 0) or 0):,.0f} 元。")
    if r:
        lines.append(
            f"上期月件量 {float(r.get('Q_period', 0) or 0):,.0f} 件，"
            f"月利润 {float(r.get('profit_period', 0) or 0):,.0f} 元，"
            f"新增投诉 {float(r.get('new_complaint', 0) or 0):.0f} 起。")
        lines.append(
            f"上期结算单价 {float(r.get('merchant_price', 0.5) or 0.5):.2f} 元，"
            f"快递商单件利润 {float(r.get('merchant_unit_profit', 0.2) or 0.2):.3f} 元，"
            f"留存比例 {float(r.get('merchant_survive_ratio', 1) or 1):.0%}。")
        worst = max((("员工", float(r.get("d_staff", 0) or 0)),
                     ("设备", float(r.get("d_device", 0) or 0)),
                     ("广告", float(r.get("d_ad", 0) or 0)),
                     ("保管费", float(r.get("d_storage", 0) or 0))), key=lambda x: x[1])
        lines.append(f"当前最短板是「{worst[0]}」，该环节不满率 {worst[1]:.0%}。")
        lines.append(f"上月需求乘数 {float(r.get('demand_factor', 1) or 1):.2f}（由再上期满意度决定，滞后一期）。")
    if state.get("sat_low_streak"):
        lines.append(f"满意度已连续 {int(state['sat_low_streak'])} 期处于低位。")
    if state.get("consec_loss"):
        lines.append(f"已连续 {int(state['consec_loss'])} 期亏损。")
    return "\n".join(lines)


def _style_rules() -> str:
    return ("写作规范：全站禁用 emoji；禁用波浪号；禁止连续感叹号；"
            "数字用阿拉伯数字并带单位（元、件、起、期）；"
            "只使用给定的真实数字，禁止编造任何数据；不要写榜单、不要写分数、不要给玩家打分。")


# ============================================================
# 1. 导演 Agent · 章首幕
# ============================================================
SYSTEM_SCENE = (
    "你是校园快递驿站经营实训的剧情导演。你要为一章经营写开场。"
    "读者是扮演驿站站长的学生，他刚看完上一期的结算数字。"
    "你的任务是把冷数字翻译成校园里正在发生的事，并点出这一章他必须面对的取舍。"
    "章名必须 2 到 4 个字，用名词或动宾短语（例如：接手、爬坡、高峰、阴影、约谈、冲量、收官），"
    "禁止修饰语、禁止比喻、禁止序号。"
    "开场 3 到 4 句，写在校园里看得见的场景与人，不要复述数字表格。"
    "如果账本里有他违背或兑现的承诺，第一章句必须直接点出来，让相关角色带着情绪出场。"
    + _style_rules() +
    '只输出严格 JSON，不要多余文字：'
    '{"title":"章名","opening":["第1句","第2句","第3句"],'
    '"conflict":"本期待解矛盾一句话，点名两个对立诉求",'
    '"warning":"一句定性预警，没有就填空字符串"}'
)


def build_scene(state: dict, result: dict, chapter: int, ledger_text: str) -> dict:
    meta = _chapter_meta(chapter)
    user = (
        f"{facts_text(state, result, chapter)}\n\n"
        f"【本章教学锚】{meta['anchor']}（{meta['course']}）\n"
        f"【本章预定矛盾】{meta['conflict']}\n\n"
        f"【叙事账本】\n{ledger_text}\n\n"
        "请写这一章的章首幕。"
    )
    data = _ask_json(SYSTEM_SCENE, user, temperature=0.9)
    title = str(data.get("title") or "").strip()
    title = title if 2 <= len(title) <= 4 else meta["conflict"][:2]
    opening = data.get("opening")
    if isinstance(opening, str):
        opening = [opening]
    opening = [str(x).strip() for x in (opening or []) if str(x).strip()][:4]
    if not opening:
        raise NarrativeFailed("模型没有给出有效的开场内容，请重试。")
    return {
        "chapter": chapter,
        "title": title,
        "opening": opening,
        "conflict": str(data.get("conflict") or meta["conflict"]).strip(),
        "warning": str(data.get("warning") or "").strip(),
        "anchor": meta["anchor"],
        "course": meta["course"],
    }


def _chapter_meta(chapter: int) -> dict:
    for c in CHAPTERS:
        if c.get("chapter") == chapter:
            return c
    return CHAPTERS[-1]


# ============================================================
# 2. 会诊 Agent · 执行前三方各一句话
# ============================================================
SYSTEM_BRIEF = (
    "你是校园快递驿站的会诊记录员。执行决策之前，三方各说一句话。"
    "三个角色的立场必须清晰可辨："
    "快递商只谈结算单价与自己的单件利润，绝不谈满意度和投诉；"
    "学生只谈保管费、广告、错件、排队这些切身感受，绝不谈结算价；"
    "后勤只谈投诉余量与监管流程，公事公办。"
    "每句不超过 40 字，必须是这个角色会说的原话，不要解说、不要加引号外的旁白。"
    "如果账本里有相关角色被违背的承诺，该角色的语气要明显变冷。"
    "另外，如果这一期三方之间存在真实的利益冲突，可以让后说的角色针对前一个角色的话做出反应"
    "（例如学生回应快递商、后勤回应学生）。三者诉求一致时不要硬造冲突。"
    + _style_rules() +
    '只输出严格 JSON：{"courier":"...","student":"...","logistics":"...",'
    '"to":{"角色":"它回应的是哪个角色，没有就留空"}}'
)


def build_briefing(state: dict, result: dict, chapter: int, ledger_text: str) -> dict:
    user = (f"{facts_text(state, result, chapter)}\n\n【叙事账本】\n{ledger_text}\n\n"
            "请让三方各说一句话。")
    data = _ask_json(SYSTEM_BRIEF, user, temperature=0.85)
    out = {}
    for role in ("courier", "student", "logistics"):
        text = str(data.get(role) or "").strip()
        if text:
            out[role] = text
    if len(out) < 2:
        raise NarrativeFailed("模型没有给出有效的会诊内容，请重试。")
    # 谁在回应谁：只用于前端把两句连成一段对话，不改任何数值
    to = data.get("to") if isinstance(data.get("to"), dict) else {}
    reply_to = {}
    for role in ("courier", "student", "logistics"):
        target = str(to.get(role) or "").strip()
        if target in ("courier", "student", "logistics") and target != role and target in out:
            reply_to[role] = target
    return {"chapter": chapter, "lines": out, "reply_to": reply_to}


# ============================================================
# 3. 要约 Agent · 带条件的交易
# ============================================================
SYSTEM_OFFER = (
    "你是校园快递驿站经营实训里的利益相关方，现在要主动向站长提一个有条件的交易。"
    "规则："
    "① condition.param 只能是这五个之一：merchant_price（元，0.30 到 0.90）、"
    "storage_level（0 到 2）、station_ad（0 到 2）、cabinet_hardware（低/中/高）、staff_budget（低/中/高）；"
    "② condition.value 必须在该字段的合法取值范围内，否则这个交易玩家根本做不到；"
    "③ give 是你能提供的回报，只能是叙事或情报层面的东西（例如保持运力、提前告知上游动向、"
    "在校园墙上帮你说话、暂缓投诉），禁止承诺改变任何结算数字；"
    "④ 条件是你要他做到的事，必须与他这批决策直接相关。"
    "【立场铁律】只有快递商能拿结算单价 merchant_price 谈条件。"
    "学生只关心保管费 storage_level、广告 station_ad、取件体验（设备 cabinet_hardware），"
    "绝不能谈结算单价；"
    "后勤只管投诉与监管流程，只能拿保管费、广告、员工与设备投入谈条件，"
    "绝不能谈结算单价，也不谈自己的经营收益。"
    "选错角色谈错字段，整段交易就不成立。"
    + _style_rules() +
    '只输出严格 JSON：{"from":"courier|student|logistics","ask":"一句话要求",'
    '"condition":{"param":"merchant_price","op":">=|<=|===","value":0.52},'
    '"give":"你能给什么","reason":"不超过30字的动机"}'
)

# 每个角色允许谈的参数（服务端强校验，模型越界就换角色重生成）
ROLE_PARAMS = {
    "courier": {"merchant_price"},
    "student": {"storage_level", "station_ad", "cabinet_hardware"},
    "logistics": {"storage_level", "station_ad", "staff_budget", "cabinet_hardware"},
}
# 兜底参数：模型谈错字段时，用它替一个该角色真正能谈的字段
ROLE_FALLBACK_PARAM = {
    "courier": "merchant_price",
    "student": "storage_level",
    "logistics": "storage_level",
}


def build_offer(state: dict, result: dict, chapter: int, ledger_text: str) -> dict:
    user = (f"{facts_text(state, result, chapter)}\n\n【叙事账本】\n{ledger_text}\n\n"
            "谁会在这个节点主动提交易？请你选一个最有动机的角色，替他说出条件。")
    data = _ask_json(SYSTEM_OFFER, user, temperature=0.9)
    who = str(data.get("from") or "").strip()
    if who not in ("courier", "student", "logistics"):
        who = "courier"
    ask = str(data.get("ask") or "").strip()
    if not ask:
        raise NarrativeFailed("模型没有给出有效的要约，请重试。")
    cond = _sanitize_condition(data.get("condition"))
    # 立场校验：模型让后勤去谈结算价这类越界要约必须纠正，
    # 否则后勤会说出「把结算价压到 0.45」这种它根本无权开口的话。
    allowed = ROLE_PARAMS.get(who, set())
    if cond.get("param") and cond["param"] not in allowed:
        cond = _sanitize_condition({
            "param": ROLE_FALLBACK_PARAM.get(who, "storage_level"),
            "op": "==" if who != "courier" else ">=",
            "value": 0 if who != "courier" else 0.5,
        })
    return {
        "chapter": chapter, "from": who, "from_name": ROLE_LABEL.get(who, who),
        "ask": ask,
        "condition": cond,
        "condition_text": _condition_text(cond),
        "give": str(data.get("give") or "").strip(),
        "reason": str(data.get("reason") or "").strip(),
    }


def _sanitize_condition(cond) -> dict:
    """把模型给的条件夹到合法域内，保证玩家真的可以满足它。"""
    if not isinstance(cond, dict):
        return {}
    key = str(cond.get("param") or "").strip()
    if key not in PARAM_DOMAIN:
        return {}
    lo, hi, kind = PARAM_DOMAIN[key]
    op = str(cond.get("op") or ">=").strip()
    if op not in (">=", ">", "<=", "<", "=="):
        op = ">="
    if kind is str:
        val = str(cond.get("value") or "").strip()
        if val not in (lo, hi, "中"):
            val = hi if op in (">=", ">") else lo
        return {"param": key, "op": "==" if op == "==" else op, "value": val}
    try:
        val = float(cond.get("value"))
    except (TypeError, ValueError):
        val = float(lo)
    val = max(float(lo), min(float(hi), val))
    val = round(val, 2) if kind is float else int(round(val))
    return {"param": key, "op": op, "value": val}


def _condition_text(cond: dict) -> str:
    if not cond:
        return ""
    key = cond.get("param")
    op = cond.get("op")
    val = cond.get("value")
    name = {"merchant_price": "结算单价", "storage_level": "保管费档",
            "station_ad": "广告档", "cabinet_hardware": "设备投入",
            "staff_budget": "员工投入"}.get(key, key)
    unit = " 元" if key == "merchant_price" else ""
    sym = {">=": "不低于", ">": "高于", "<=": "不高于", "<": "低于", "==": "等于"}.get(op, op)
    if key == "merchant_price":
        return f"{name}{sym} {val:.2f}{unit}"
    if key in ("storage_level", "station_ad"):
        return f"{name}{sym} {int(val)} 档"
    return f"{name}{sym} {val}"


# ============================================================
# 4. 情报 Agent · 质询
# ============================================================
TRUTH_TOPICS = ("demand", "survive", "complaint", "sat")

SYSTEM_ASK = (
    "你是校园快递驿站里的一个角色，正在被站长单独问话。"
    "你要给出一个他本来不知道的信息。信息可以模糊、可以只给趋势、可以不精确，"
    "但方向绝对不能错，因为说反了会害他做错决策。"
    "你不掌握的话题就直说你不知道，不要编。"
    "立场约束：快递商不掌握满意度与投诉；学生不掌握结算价与留存比例；后勤只掌握投诉与监管。"
    + _style_rules() +
    '只输出严格 JSON：{"text":"你的回答，不超过60字",'
    '"topic":"demand|survive|complaint|sat 之一，回答涉及哪个隐藏量",'
    '"direction":"up|down|flat，这个量接下来会变大、变小还是不变",'
    '"confidence":"high|medium|low"}'
)


def build_ask(role: str, state: dict, result: dict, chapter: int,
              question: str, ledger_text: str, truth: dict) -> dict:
    user = (
        f"{facts_text(state, result, chapter)}\n\n【叙事账本】\n{ledger_text}\n\n"
        f"【你的身份】{ROLE_LABEL.get(role, role)}\n"
        f"【站长问你】{question or '现在最该注意什么？'}\n\n"
        f"【你能看到的真实走向（只能用这些，方向必须与之一致）】\n"
        f"{_truth_text(truth)}"
    )
    data = _ask_json(SYSTEM_ASK, user, temperature=0.85)
    text = str(data.get("text") or "").strip()
    if not text:
        raise NarrativeFailed("模型没有给出有效的回答，请重试。")
    topic = str(data.get("topic") or "").strip()
    direction = str(data.get("direction") or "flat").strip()
    return {
        "chapter": chapter, "source": role, "source_name": ROLE_LABEL.get(role, role),
        "question": question, "text": text, "topic": topic,
        "direction": direction,
        "confidence": str(data.get("confidence") or "medium").strip(),
        "expected": truth.get(topic, "flat"),
        "direction_ok": check_direction(direction, truth.get(topic, "flat")),
    }


def _truth_text(truth: dict) -> str:
    label = {"demand": "下期需求乘数", "survive": "快递商留存比例",
             "complaint": "新增投诉", "sat": "学生满意度"}
    arrow = {"up": "上升", "down": "下降", "flat": "基本不变"}
    return "\n".join(f"- {label.get(k, k)}：{arrow.get(v, v)}" for k, v in truth.items())


def check_direction(got: str, expected: str) -> bool:
    """A5 验收：情报方向必须与真实走向一致。flat 视为安全（不给方向就不算说反）。"""
    if expected in ("", None) or expected == "flat":
        return True
    if got == "flat":
        return True
    return got == expected


def compute_truth(state: dict, result: dict) -> dict:
    """用 math_core 的口径算出各隐藏量接下来会怎么走。只读，不改任何状态。"""
    from station_graph.config import (
        DEMAND_FACTOR_LOW, DEMAND_FACTOR_SLOPE, DEMAND_FACTOR_HIGH,
    )
    r = result or {}
    truth = {}
    # 下期需求乘数完全由本期满意度决定（滞后一期），可以精确算
    sat = float(state.get("sat", 80) or 80)
    nxt = max(DEMAND_FACTOR_LOW, min(DEMAND_FACTOR_HIGH,
                                     DEMAND_FACTOR_LOW + sat * DEMAND_FACTOR_SLOPE))
    cur = float(r.get("demand_factor", 1.0) or 1.0)
    truth["demand"] = _dir(nxt - cur)
    # 留存比例：上期实际值低于 1 说明已经在收缩
    ratio = float(r.get("merchant_survive_ratio", 1.0) or 1.0)
    truth["survive"] = "down" if ratio < 0.95 else "flat"
    # 投诉：按上期新增与档位不满的最短板粗判趋势
    newc = float(r.get("new_complaint", 0) or 0)
    worst = max((float(r.get(k, 0) or 0) for k in ("d_staff", "d_device", "d_ad", "d_storage")),
                default=0.0)
    if newc >= 15 or worst >= 0.14:
        truth["complaint"] = "up"
    elif newc <= 6 and worst <= 0.04:
        truth["complaint"] = "down"
    else:
        truth["complaint"] = "flat"
    # 满意度：上期变化方向
    truth["sat"] = _dir(float(r.get("sat_change", 0) or 0), eps=1.0)
    return truth


def _dir(delta: float, eps: float = 0.02) -> str:
    if delta > eps:
        return "up"
    if delta < -eps:
        return "down"
    return "flat"


# ============================================================
# 5. 约谈 Agent · 投诉越线后的强制分支
# ============================================================
INTERVIEW_CHOICES = [
    {"key": "own_up", "label": "认错整改", "affects": "logistics", "delta": 1,
     "note": "接受整改期限，把资源压到投诉源头"},
    {"key": "deflect", "label": "推诿申辩", "affects": "logistics", "delta": -1,
     "note": "强调客观原因，责任不在驿站"},
    {"key": "bet", "label": "提出对赌", "affects": "student", "delta": 1,
     "note": "拿下一期投诉数据做承诺，赌赢翻盘赌输清算"},
]

SYSTEM_INTERVIEW = (
    "你是学校后勤管理处的负责人，正在就累计投诉越线一事约谈驿站站长。"
    "你要先说明来意（约谈的依据是累计投诉越过了哪条线），再给他三条回应方式，"
    "并用后勤的口吻分别说明每条路会怎么走。"
    "不要给出分数，不要评判对错，只讲流程与后果。"
    + _style_rules() +
    '只输出严格 JSON：{"opening":"两句开场，交代来意与依据",'
    '"choices":[{"key":"own_up","say":"这条路后勤会怎么回应"},'
    '{"key":"deflect","say":"..."},{"key":"bet","say":"..."}]}'
)


def build_interview(state: dict, result: dict, chapter: int, ledger_text: str) -> dict:
    cum = float(state.get("cum_complaint", 0) or 0)
    line = "约谈线" if cum < 100 else "清退线"
    user = (
        f"{facts_text(state, result, chapter)}\n\n【叙事账本】\n{ledger_text}\n\n"
        f"【触发依据】累计投诉 {cum:.0f} 起，已越过{line}。\n"
        "请按后勤的口吻发起一次约谈，并给三条回应方式。"
    )
    data = _ask_json(SYSTEM_INTERVIEW, user, temperature=0.8)
    said = {}
    for item in (data.get("choices") or []):
        if isinstance(item, dict) and item.get("key") in ("own_up", "deflect", "bet"):
            said[item["key"]] = str(item.get("say") or "").strip()
    choices = []
    for c in INTERVIEW_CHOICES:
        choices.append({**c, "say": said.get(c["key"], "")})
    opening = str(data.get("opening") or "").strip()
    if not opening:
        raise NarrativeFailed("模型没有给出有效的约谈内容，请重试。")
    return {"chapter": chapter, "opening": opening, "choices": choices,
            "trigger": f"累计投诉 {cum:.0f} 起"}


# ============================================================
# 6. 插曲 Agent · 状态触发的候选池，Agent 选材与展开
# ============================================================
SYSTEM_INCIDENT = (
    "你是校园快递驿站经营实训的剧情导演。系统已经按当前状态筛出了一批可发生的插曲，"
    "你要从中挑一个最有戏剧张力、且与这一章矛盾最贴合的，写成一场具体的小插曲。"
    "必须具备：一个具体场景（谁、在哪、什么时候）、一个必须当场做的选择、两个以上选项。"
    "选项的后果只能说叙事影响，禁止承诺任何数字变化。"
    + _style_rules() +
    '只输出严格 JSON：{"key":"选中的候选 key","title":"插曲标题，2到6字",'
    '"scene":"3到4句场景描写","choices":[{"label":"选项文案","say":"这个选择会带来什么"}]}'
)


def incident_candidates(state: dict, result: dict) -> list:
    """确定性候选池：同状态必然得到同一批候选（A7 可复现性）。"""
    out = []
    for item in INCIDENTS:
        try:
            if item["when"](state or {}, result or {}):
                out.append({"key": item["key"], "hook": item["hook"]})
        except Exception:
            continue
    return out


def build_incident(state: dict, result: dict, chapter: int, ledger_text: str,
                   candidates: list) -> dict:
    pool = "\n".join(f"- {c['key']}：{c['hook']}" for c in candidates)
    user = (
        f"{facts_text(state, result, chapter)}\n\n【叙事账本】\n{ledger_text}\n\n"
        f"【本次可用的插曲候选】\n{pool}\n\n"
        "请挑一个展开成具体场景。"
    )
    data = _ask_json(SYSTEM_INCIDENT, user, temperature=0.95)
    keys = [c["key"] for c in candidates]
    key = str(data.get("key") or "").strip()
    if key not in keys:                       # 模型越界选题则退回候选池首项
        key = keys[0] if keys else ""
    choices = []
    for c in (data.get("choices") or [])[:3]:
        if isinstance(c, dict) and str(c.get("label") or "").strip():
            choices.append({"label": str(c["label"]).strip(),
                            "say": str(c.get("say") or "").strip()})
    scene = str(data.get("scene") or "").strip()
    if not scene or not choices:
        raise NarrativeFailed("模型没有给出有效的插曲内容，请重试。")
    return {"chapter": chapter, "key": key,
            "title": str(data.get("title") or "插曲").strip()[:6],
            "scene": scene, "choices": choices,
            "candidates": keys}


# ============================================================
# 7. 纪事 Agent · 终局回顾
# ============================================================
SYSTEM_RECAP = (
    "你是校园快递驿站经营实训的记述者。这一局已经结束，你要写一份纪事。"
    "要求：①按玩家真实的七章决策序列写成一篇连贯叙事，不要写成流水账；"
    "②给快递商、学生、后勤各写一句最终评价，用他们自己的口吻；"
    "③点出他这一局实际踩到的课程知识点，只能从给定的知识点清单里挑，不要自造；"
    "④不写分数、不写排名、不做评判式说教。"
    + _style_rules() +
    '只输出严格 JSON：{"chronicle":["段落1","段落2","段落3"],'
    '"endings":{"courier":"...","student":"...","logistics":"..."},'
    '"concepts":[{"name":"概念名","where":"在哪一章体现的"}]}'
)


# 知识清单（名词解释级）：从 COURSE_KNOWLEDGE 抽取核心概念，逐条给出定义与出处。
# 结构化输出，前端渲染成「知识清单」模块；不含分数、不参与计分（红线：叙事层零交叉）。
SYSTEM_GLOSSARY = (
    "你是经管实训课程的知识管理员。根据给定的知识点清单和玩家七期真实经营数据，"
    "挑选这一局真正涉及到的知识点（6 到 12 条），逐条输出名词解释。"
    "每条格式：概念名 + 一句话定义（不超过60字，像名词解释词典那样准确）+ 它在玩家的哪一期决策里体现。"
    "定义必须忠实于给定的知识点内容，不得编造数字；可以引用玩家真实数据做例子。"
    + _style_rules() +
    '只输出严格 JSON：{"glossary":[{"name":"概念名","definition":"一句话定义",'
    '"where":"第几期·什么决策","course":"微观经济学/管理学/消费者行为学"}]}'
)


def build_glossary(state: dict, concepts: list) -> dict:
    """名词解释级知识清单：与叙事纪事相互独立，失败可单独重试（502，无模板降级）。"""
    hist = state.get("history") or []
    perf_lines = []
    for item in hist[:7]:
        r = item.get("result") or {}
        p = item.get("params") or {}
        perf_lines.append(
            f"第{item.get('period')}期: 定价{p.get('p_m')}元 员工{p.get('S')} 设备{p.get('H')} "
            f"广告{p.get('A')} 保管{p.get('storage')} → 月利润 {float(r.get('profit_period', 0) or 0):,.0f}元，"
            f"满意度 {float(r.get('sat_new', 0) or 0):.1f}，投诉 {float(r.get('new_complaint', 0) or 0):.0f} 起")
    user = (
        "【知识点清单（只能从中挑选）】\n" +
        "\n".join(f"- {x}" for x in concepts[:40]) +
        "\n\n【玩家七期真实决策与结果】\n" + ("\n".join(perf_lines) or "（无记录）")
    )
    data = _ask_json(SYSTEM_GLOSSARY, user, temperature=0.5)
    items = []
    for it in (data.get("glossary") or []):
        if isinstance(it, dict) and str(it.get("name") or "").strip():
            items.append({
                "name": str(it.get("name")).strip(),
                "definition": str(it.get("definition") or "").strip(),
                "where": str(it.get("where") or "").strip(),
                "course": str(it.get("course") or "").strip(),
            })
    if not items:
        raise NarrativeFailed("模型没有给出有效的知识清单，请重试。")
    return {"glossary": items[:12]}


def build_recap(state: dict, chapter_log: list, concepts: list,
                ledger_text: str, score: dict) -> dict:
    log = "\n".join(
        f"第{c.get('chapter')}章「{(c.get('scene') or {}).get('title','')}」："
        f"决策 {c.get('params') or '未记录'}；"
        f"要约 {(c.get('offer') or {}).get('ask') or '无'}；"
        f"回应 {(c.get('offer_response') or {}).get('action') or '无'}"
        for c in chapter_log
    ) or "（没有章节记录）"
    user = (
        f"【本局结果】\n"
        f"综合分 {score.get('final_score')}，"
        f"累计利润 {float(score.get('total_profit', 0) or 0):,.0f} 元，"
        f"平均满意度 {float(score.get('sat_avg', 0) or 0):.1f} 分，"
        f"累计投诉 {float(score.get('cum', 0) or 0):.0f} 起，"
        f"{'出局' if score.get('terminated') else '存活到收官'}。\n\n"
        f"【七章决策序列】\n{log}\n\n"
        f"【叙事账本】\n{ledger_text}\n\n"
        f"【可选课程知识点】\n" + "\n".join(f"- {x}" for x in concepts[:24])
    )
    data = _ask_json(SYSTEM_RECAP, user, temperature=0.85)
    chronicle = [str(x).strip() for x in (data.get("chronicle") or []) if str(x).strip()]
    if isinstance(data.get("chronicle"), str):
        chronicle = [str(data["chronicle"]).strip()]
    if not chronicle:
        raise NarrativeFailed("模型没有给出有效的纪事内容，请重试。")
    endings = data.get("endings") if isinstance(data.get("endings"), dict) else {}
    got = []
    allowed = {c for c in concepts}
    for item in (data.get("concepts") or []):
        if isinstance(item, dict):
            name = str(item.get("name") or "").strip()
            if name:
                hit = next((c for c in allowed if name in c or c in name), None)
                got.append({"name": name, "where": str(item.get("where") or "").strip(),
                            "matched": bool(hit)})
    return {"chronicle": chronicle[:5],
            "endings": {k: str(v).strip() for k, v in endings.items()
                        if k in ("courier", "student", "logistics")},
            "concepts": got[:8]}
