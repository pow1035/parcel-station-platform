# -*- coding: utf-8 -*-
"""
阶段四 · 知识点必答卡（SWOT / PEST / 结论三问）
设计对齐《第四阶段定稿版 V6.0》第九章：
  · 每格必须写，写清对象、数字、动作；字数不到不给分（与阶段一商业画布同一套规矩）
  · 空话（只有套话、没有数字和对象）按 20% 封顶，不按字数给分
  · 三个板块共 25 分：K1 SWOT 10 / K2 PEST 8 / K3 结论三问 7
全部由 Python 规则算，同一输入必得同一分。
"""

SWOT_MIN = 30          # 每格最低字数
PEST_MIN = 25
Q_MIN = 15
CHAR_LIMIT = 240

# 四格：key, 名称, 提示（写什么）, 必答三问（在卡片上直接显示，逼学生想）
SWOT_CELLS = [
    {"key": "S", "name": "S · 优势（Strengths）",
     "hint": "我们比别人强在哪：服务分、日均件量、场地面积、与快递商的协议年限。每条后面带一个数。",
     "terms": ["件量", "派费", "服务分", "场地", "平米", "协议", "快递商", "毛利", "投诉", "效率", "租金", "人工", "设备", "代收", "学生"],
     "asks": ["我们凭什么比隔壁强？", "这个优势还能撑几年？", "同行要花多少钱、多久才追得上？"]},
    {"key": "W", "name": "W · 劣势（Weaknesses）",
     "hint": "哪一条会先断：人手、场地、单件毛利、投诉处理能力。指到具体环节，不写“管理不够精细”。",
     "terms": ["人手", "兼职", "场地", "平米", "毛利", "投诉", "排队", "错件", "服务分", "现金", "负债", "设备", "离职", "慢", "丢件"],
     "asks": ["压力情景下哪个环节最先撑不住？", "现在最短的那块板有多短（给个数）？", "补这块板要花多少？"]},
    {"key": "O", "name": "O · 机会（Opportunities）",
     "hint": "校外/校内在变什么：宿舍扩建、外卖禁入、快递进校政策、新校区搬迁。变化能带来多少件量？",
     "terms": ["招生", "宿舍", "校区", "政策", "快递", "外卖", "扩建", "搬迁", "新生", "件量", "寄件", "打印", "团购", "代收", "宿舍楼"],
     "asks": ["什么变化会让件量涨？", "能涨多少件/日（给个数）？", "这个窗口有多久？"]},
    {"key": "T", "name": "T · 威胁（Threats）",
     "hint": "什么会打掉我们：派费下调、租金上涨、同行进校、学校收回场地。写清触发条件（件量跌破多少）。",
     "terms": ["派费", "降价", "租金", "涨租", "代收点", "同行", "竞争", "投诉", "收回", "招标", "件量", "罚款", "退出", "合同"],
     "asks": ["最可能发生的是哪一个？", "触发信号是什么数（如件量跌破 900 件/日）？", "发生时我们的缓冲还剩几个月？"]},
]

# PEST 四方面：宏观环境，压成一句话也要带对象和方向
PEST_CELLS = [
    {"key": "P", "name": "P · 政治/政策（Political）",
     "hint": "校园快递管理政策、学校场地招标周期、快递进校许可、寄递实名与安全要求。",
     "terms": ["政策", "监管", "投诉", "招标", "许可", "实名", "安全", "学校", "快递", "规定", "检查", "罚款", "场地"],
     "asks": ["哪条政策直接管到我们？", "变严还是变松？"]},
    {"key": "E", "name": "E · 经济（Economic）",
     "hint": "学生消费水平、派费单价走势、租金水平、人工成本。写方向（涨/跌）和幅度。",
     "terms": ["派费", "租金", "人工", "成本", "工资", "消费", "物价", "毛利", "学费", "件量", "涨价", "元"],
     "asks": ["哪一项成本在涨？", "涨多少（%）？"]},
    {"key": "S", "name": "S · 社会（Social）",
     "hint": "取件习惯（课间/晚间高峰）、宿舍作息、投诉敏感度、毕业季与开学季的件量波动。",
     "terms": ["取件", "高峰", "课间", "宿舍", "作息", "投诉", "排队", "毕业", "开学", "习惯", "学生", "满意度", "晚间"],
     "asks": ["学生的取件习惯怎么影响我们？", "哪个时段最挤？"]},
    {"key": "T", "name": "T · 技术（Technological）",
     "hint": "智能柜、扫码取件、系统对接、无人配送。哪一项会替代人工，哪一项是必须跟的。",
     "terms": ["智能柜", "柜", "扫码", "系统", "无人", "配送", "小程序", "自动化", "排班", "设备", "人工", "错件"],
     "asks": ["哪项技术会省人工？", "不跟会怎样？"]},
]

# 结论三问：结算之后必须回答，答不出来说明这次是“试数字”
CONCLUSION_QS = [
    {"key": "assume", "name": "① 核心假设（一句话，能被数字推翻）", "max": 3,
     "min": 20, "need_num": False,
     "terms": ["派费", "件量", "权重", "维持", "扩张", "副业", "退出", "毛利", "服务分", "万", "件"],
     "hint": "例如“派费只降 10%，件量还能维持 1,000 件/日”。写“我们会努力”不算假设。"},
    {"key": "falsify", "name": "② 证伪信号（出现什么数就说明我错了）", "max": 2,
     "min": Q_MIN, "need_num": True,
     "terms": ["件量", "毛利", "服务分", "投诉", "现金", "万", "元", "件", "跌", "低于"],
     "hint": "必须带阈值：件量跌破 900 件/日、单件毛利低于 0.35 元、服务分掉到 70 以下。"},
    {"key": "worst", "name": "③ 最坏能不能扛（现金 + 缓冲几个月）", "max": 2,
     "min": Q_MIN, "need_num": True,
     "terms": ["万", "现金", "月", "固定成本", "亏损", "储备", "扛", "缓冲"],
     "hint": "最坏情景实现值 + 现金储备 = 多少万；安全线 6 个月固定成本，缓冲几个月。"},
]

# 只有套话、没有对象和数字 → 判为空话
CLICHES = ["很重要", "意义重大", "加强管理", "不断提升", "努力做好", "高度重视",
           "进一步完善", "持续优化", "多措并举", "狠抓落实", "全面提升"]

import re

_PUNCT = re.compile(r"[\s，。、；：？！“”‘’（）()《》,.;:!?\-—_/\\|·…~]")


def _eff(text: str) -> str:
    """有效内容：去掉空白与标点后的字串（按字数讲道理，不按回车讲）"""
    return _PUNCT.sub("", text or "")


def _has_num(text: str) -> bool:
    return any(ch.isdigit() for ch in (text or ""))


def eff_len(text: str) -> int:
    """对外：有效字数（去空白与标点），UI 的字数条用它"""
    return len(_eff(text))


def _is_cliche(text: str) -> bool:
    t = _eff(text)
    if not t or _has_num(t):
        return False
    hit = sum(1 for c in CLICHES if c in t)
    uniq = len(set(t)) / max(1, len(t))
    return hit >= 2 or (hit >= 1 and uniq < 0.55)


def _is_spam(text: str) -> bool:
    """灌水：同一字符连打（≥5 个），或几乎全是数字/无中文（打 1111…、1234567890 凑字数）"""
    t = _eff(text)
    n = len(t)
    if n < 5:
        return False
    run, mx = 1, 1
    for i in range(1, n):
        run = run + 1 if t[i] == t[i - 1] else 1
        mx = max(mx, run)
    if mx >= 5:
        return True
    zh = sum(1 for ch in t if "\u4e00" <= ch <= "\u9fff")
    digits = sum(1 for ch in t if ch.isdigit())
    return (zh < 0.45 * n) and (digits > 0.4 * n)


def _relevance(text: str, terms) -> tuple:
    """相关性：这一格有没有说到驿站快递生意里的东西。返回 (档位 0/0.5/1, 命中词)"""
    t = text or ""
    if not terms:
        return 1.0, []
    hits = [w for w in terms if w in t]
    # 长词优先去重（“智能柜”命中就不再重复算“柜”）
    hits = sorted(set(hits), key=len, reverse=True)
    kept = []
    for w in hits:
        if not any(w != k and w in k for k in kept):
            kept.append(w)
    k = len(kept)
    if k >= 2:
        return 1.0, kept
    if k == 1:
        return 0.5, kept
    return 0.0, []


def _cell_detail(text: str, full: float, min_chars: int, terms=None) -> dict:
    """单格打分明细（UI 与评分共用同一份口径，避免两处算两样）

    得分 = 满分 × (0.35×字数达成 + 0.25×有数字 + 0.40×相关性)

    四道拦截（任一触发就压上限）：
      · 灌水（同一字符连打 / 全是数字）→ 直接 0 分
      · 有效字数 < 30% 门槛 → 封顶 15%（写“1”“好”这种不给分）
      · 空话（套话且无对象）→ 封顶 20%
      · 数字加分要求字数 ≥ 60% 门槛
    相关性看这一格有没有说到驿站的生意：件量、派费、服务分、场地、投诉、租金……
    """
    t = _eff(text)
    n = len(t)
    rel, hits = _relevance(text or "", terms or [])
    d = {"score": 0.0, "why": "没写", "n": n, "rel": rel, "hits": hits,
         "spam": False, "cliche": False, "num_ok": False, "blocked": ""}
    if n == 0:
        return d
    if _is_spam(text):
        d.update(score=0.0, spam=True, blocked="灌水",
                 why=f"{n} 字，但连续重复字符/纯数字凑字数，判灌水，0 分")
        return d

    q = min(1.0, n / max(1, min_chars))
    num_ok = _has_num(t) and n >= 0.6 * min_chars
    d["num_ok"] = num_ok
    sc = full * (0.35 * q + (0.25 if num_ok else 0.0) + 0.40 * rel)
    parts = [f"{n} 字"]

    if _is_cliche(text):
        d.update(score=round(min(sc, full * 0.2), 1), cliche=True, blocked="空话",
                 why=f"{n} 字，但只有套话、没有对象和数字，按空话封顶 20%")
        return d
    if n < 0.3 * min_chars:
        d.update(score=round(min(full * 0.15, sc), 1), blocked="凑数",
                 why=f"{n} 字，远不到 {min_chars} 字，按凑数封顶 15%")
        return d

    if n < min_chars:
        parts.append(f"不足 {min_chars} 字")
    if _has_num(t) and not num_ok:
        parts.append(f"有数字但不到 {int(0.6 * min_chars)} 字，数字不加分")
    elif not _has_num(t):
        parts.append("没有数字")
    if rel >= 1.0:
        parts.append("贴题：" + "／".join(hits[:3]))
    elif rel > 0:
        parts.append("只沾到一点（" + hits[0] + "），再补一条驿站的具体事")
    else:
        parts.append("跑题：没提到件量/派费/服务分/场地/投诉这类驿站的事，相关性 0 分")
        d["blocked"] = "跑题"
    d.update(score=round(min(full, sc), 1), why="，".join(parts))
    return d


def _cell_score(text: str, full: float, min_chars: int, terms=None) -> tuple:
    """兼容旧调用：只要 (得分, 评语)"""
    d = _cell_detail(text, full, min_chars, terms)
    return d["score"], d["why"]


def _rel_label(rel: float) -> str:
    return {1.0: "贴题", 0.5: "沾一点", 0.0: "跑题"}.get(rel, "—")


def score_knowledge(swot: dict, pest: dict, concl: dict) -> dict:
    """K1 SWOT 10 + K2 PEST 8 + K3 结论三问 7 = 25"""
    k1_cells, k2_cells, k3_cells = [], [], []
    per = 10.0 / len(SWOT_CELLS)
    for c in SWOT_CELLS:
        txt = (swot or {}).get(c["key"], "")
        d = _cell_detail(txt, per, SWOT_MIN, c.get("terms"))
        k1_cells.append({"格": c["name"], "字数": d["n"], "相关性": _rel_label(d["rel"]),
                         "得分": d["score"], "满分": round(per, 1), "评语": d["why"],
                         "_rel": d["rel"], "_hits": d["hits"], "_blocked": d["blocked"]})
    per2 = 8.0 / len(PEST_CELLS)
    for c in PEST_CELLS:
        txt = (pest or {}).get(c["key"], "")
        d = _cell_detail(txt, per2, PEST_MIN, c.get("terms"))
        k2_cells.append({"格": c["name"], "字数": d["n"], "相关性": _rel_label(d["rel"]),
                         "得分": d["score"], "满分": round(per2, 1), "评语": d["why"],
                         "_rel": d["rel"], "_hits": d["hits"], "_blocked": d["blocked"]})
    for q in CONCLUSION_QS:
        txt = (concl or {}).get(q["key"], "")
        d = _cell_detail(txt, float(q["max"]), q["min"], q.get("terms"))
        s, why = d["score"], d["why"]
        if q["need_num"] and not _has_num(txt):
            s = min(s, q["max"] * 0.4)
            why += "；没有阈值/数字，扣到 40%"
        k3_cells.append({"问": q["name"], "字数": d["n"], "相关性": _rel_label(d["rel"]),
                         "得分": round(s, 1), "满分": q["max"], "评语": why,
                         "_rel": d["rel"], "_hits": d["hits"], "_blocked": d["blocked"]})

    k1 = round(sum(c["得分"] for c in k1_cells), 1)
    k2 = round(sum(c["得分"] for c in k2_cells), 1)
    k3 = round(sum(c["得分"] for c in k3_cells), 1)
    total = round(k1 + k2 + k3, 1)

    # ---- 教练建议：先说“跟驿站没关系/灌水”，再谈补数字 ----
    advice = []
    spam_cells = [c.get("格") or c.get("问") for c in k1_cells + k2_cells + k3_cells
                  if "灌水" in c["评语"]]
    if spam_cells:
        advice.append("这几格是凑字数（连续重复字符或纯数字）：" + "、".join(spam_cells) +
                      "——这类内容 0 分，删掉重写。")
    off_topic = []
    for spec, row in list(zip(SWOT_CELLS, k1_cells)) + list(zip(PEST_CELLS, k2_cells)):
        src = swot if spec in SWOT_CELLS else pest
        txt = (src or {}).get(spec["key"], "")
        if _eff(txt) and "灌水" not in row["评语"] and _relevance(txt, spec.get("terms"))[0] == 0:
            off_topic.append(spec["key"])
    if off_topic:
        advice.append("跑题的格：" + "、".join(off_topic) +
                      "——没提到驿站自己的事。每格至少落到一个具体对象：件量、派费、服务分、场地平米、投诉起数、租金、人工。")
    weak_swot = [c["格"] for c in k1_cells if c["得分"] < c["满分"] * 0.6]
    if weak_swot:
        advice.append("SWOT 这几格还站不住：" + "、".join(weak_swot) +
                      "——先让它跟驿站有关，再补一个数。")
    if k2 < 8 * 0.6:
        advice.append("PEST 写得太泛：挑一条政策、一项成本、一个取件高峰，写到具体数字。")
    if not _has_num((concl or {}).get("falsify", "")):
        advice.append("证伪信号没有阈值：写“件量跌破多少件/日”，评审时才有话可接。")
    if not _has_num((concl or {}).get("worst", "")):
        advice.append("“最坏能不能扛”要算出来：最坏实现值 + 现金储备 = 多少万，相当于几个月固定成本。")
    if not any(_eff((swot or {}).get(k, "")) for k in ("S", "W", "O", "T")):
        advice.append("SWOT 四格全空：没有这一步，后面的配筹码只能靠感觉。")

    return {"k1": k1, "k2": k2, "k3": k3, "total": total,
            "cells": {"swot": k1_cells, "pest": k2_cells, "concl": k3_cells},
            "advice": advice}


def knowledge_ready(swot: dict, pest: dict, concl: dict) -> tuple:
    """闸门：八格要够字数且不能跑题/灌水，结论三问都要填。返回 (是否通过, 还缺什么)"""
    miss = []
    for c in SWOT_CELLS:
        txt = (swot or {}).get(c["key"], "")
        if _eff_len(txt) < SWOT_MIN:
            miss.append(f"SWOT·{c['key']}")
        elif _is_spam(txt) or _relevance(txt, c.get("terms"))[0] == 0:
            miss.append(f"SWOT·{c['key']}（跑题/灌水）")
    for c in PEST_CELLS:
        txt = (pest or {}).get(c["key"], "")
        if _eff_len(txt) < PEST_MIN:
            miss.append(f"PEST·{c['key']}")
        elif _is_spam(txt) or _relevance(txt, c.get("terms"))[0] == 0:
            miss.append(f"PEST·{c['key']}（跑题/灌水）")
    for q in CONCLUSION_QS:
        txt = (concl or {}).get(q["key"], "")
        if _eff_len(txt) < q["min"]:
            miss.append(q["name"][:4])
        elif _is_spam(txt):
            miss.append(q["name"][:4] + "（灌水）")
    return (not miss), miss


def _eff_len(t):
    return len(_eff(t))


# =====================================================================
# 教练知识点速查表：学生写之前点开看，教练给建议时按这张表说话
# 字段：格 / 这一格该盯什么（关键词） / 合格线 / 最常见的错
# =====================================================================
COACH_TABLE = {
    "SWOT": [
        ["S 优势", "件量、派费、服务分、场地平米、协议年限", "≥30 字 + 1 个能换成钱的数", "写“服务好、位置好”，没有一个数"],
        ["W 劣势", "人手、场地、毛利、投诉处理、排队长", "≥30 字 + 短板有多短（给数）", "写“管理不精细”，指不到环节"],
        ["O 机会", "招生扩招、宿舍扩建、外卖禁入、快递进校", "≥30 字 + 能涨多少件/日", "写“市场需求大”，不落到本校"],
        ["T 威胁", "派费下调、涨租、新代收点、场地收回", "≥30 字 + 触发条件（件量跌破多少）", "写“竞争激烈”，没有触发数"],
    ],
    "PEST": [
        ["P 政策", "校园快递管理规定、招标周期、进校许可、实名安检", "≥25 字 + 变严还是变松", "抄“国家重视物流”，与本驿无关"],
        ["E 经济", "派费单价、租金、人工工资、学生消费力", "≥25 字 + 涨跌幅度（%）", "只说“成本上升”，不给幅度"],
        ["S 社会", "取件高峰（课间/晚间）、宿舍作息、投诉敏感点", "≥25 字 + 哪个时段多挤", "写“学生需求多样”，不给时段"],
        ["T 技术", "智能柜、扫码取件、系统对接、无人配送", "≥25 字 + 省几人/降多少错件", "罗列技术名词，不说替代谁"],
    ],
    "结论": [
        ["① 核心假设", "押哪条路、押多少、靠什么数成立", "≥20 字，一句话能被数字推翻", "写“我们会努力做好”"],
        ["② 证伪信号", "件量、毛利、服务分、投诉的阈值", "≥15 字，必须带阈值", "写“情况不好就调整”"],
        ["③ 最坏能扛", "最坏实现值 + 现金 = 多少万，够几个月固定成本", "≥15 字，必须带数", "写“风险可控”"],
    ],
}

