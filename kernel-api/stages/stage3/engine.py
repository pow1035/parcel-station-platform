# -*- coding: utf-8 -*-
"""阶段三计算层：把 `model.py` 的数值内核包成界面/图工作流可用的 API。

分三层：
1. 纯计算：`service_round` / `market_round` / `evaluate` —— 全部委托 `model.py`，
   保证与展示站阶段三引擎同口径，本文件不重复实现任何公式；
2. 过程材料：关键中间计算日志（模型已返回 `log`）、角色反馈、诊断；
3. 交付材料：两期台账、自动复盘、可下载的 Markdown 报告、知识点映射、思考题。

所有函数都是确定性的：同样的基线 + 同样的八项决策，输出完全一致。
"""
from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional

from .data import CFG, DECISION_NAMES, S3_KB
from .knowledge_data import KNOWLEDGE
from .roles import build_market_roles, build_service_roles
from .model import (Stage3InputError, carrier_retention, clamp, js_round,
                    run_market_round as _run_market_round,
                    run_service_round as _run_service_round,
                    unit_contribution, validate_baseline as _validate_baseline,
                    validate_market_input as _validate_market_input,
                    validate_service_input as _validate_service_input,
                    evaluate as _evaluate)

__all__ = [
    "Stage3InputError", "clamp", "js_round", "unit_contribution", "retention",
    "validate_baseline", "validate_service_input", "validate_market_input",
    "service_round", "market_round", "evaluate",
    "build_ledger", "build_review", "build_report",
    "knowledge_for_decision", "questions", "diagnose",
]


# ---------------------------------------------------------------- 纯计算（薄封装）
def validate_baseline(base: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    return _validate_baseline(base)


def validate_service_input(draft: Optional[Mapping[str, Any]]) -> Dict[str, Dict[str, Any]]:
    return _validate_service_input(draft)


def validate_market_input(draft: Optional[Mapping[str, Any]]) -> Dict[str, Dict[str, Any]]:
    return _validate_market_input(draft)


def retention(pay: float) -> float:
    """快递商留存 u = 0.7 − p_m 的分段映射，供界面直接显示。"""
    return carrier_retention(pay)


def service_round(base: Mapping[str, Any], draft: Mapping[str, Any]) -> Dict[str, Any]:
    b = validate_baseline(base)
    opts = _validate_service_input(draft)
    r = _run_service_round(b, draft)
    r["roleReactions"] = build_service_roles(b, opts, r)
    return r


def market_round(r1: Mapping[str, Any], draft: Mapping[str, Any],
                 base: Mapping[str, Any]) -> Dict[str, Any]:
    b = validate_baseline(base)
    opts = _validate_market_input(draft)
    r = _run_market_round(r1, draft, b)
    r["premiumOk"] = bool(r.get("qualityReady"))
    r["roleReactions"] = build_market_roles(b, r1, opts, r)
    return r


def evaluate(base: Mapping[str, Any], r1: Mapping[str, Any],
             r2: Mapping[str, Any]) -> Dict[str, Any]:
    return _evaluate(validate_baseline(base), r1, r2)


# ---------------------------------------------------------------- 台账
def build_ledger(base: Mapping[str, Any], r1: Optional[Mapping[str, Any]],
                 r2: Optional[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    b = validate_baseline(base)

    def row(name: str, unit: str, bv: Any, v1: Any, v2: Any, digits: int,
            better: str = "up") -> Dict[str, Any]:
        last = v2 if v2 is not None else v1
        change = None if last is None else js_round(float(last) - float(bv), digits)
        first = bv if v1 is None else v1
        return {"name": name, "unit": unit, "base": js_round(float(bv), digits),
                "r1": js_round(float(first), digits),
                "r2": js_round(float(first if v2 is None else v2), digits),
                "change": change, "digits": digits, "better": better}

    def get(src: Optional[Mapping[str, Any]], key: str, scale: float = 1.0) -> Optional[float]:
        if not src:
            return None
        value = src.get(key)
        return None if value is None else float(value) * scale

    profit_total = None
    if r1 or r2:
        profit_total = float((r1 or {}).get("serviceProfitDelta") or 0) + float((r2 or {}).get("marketProfitDelta") or 0)

    return [
        row("满意度", "分", b["satisfaction"], get(r1, "satisfaction"), get(r2, "satisfaction"), 1),
        row("错件率", "%", b["errorRate"] * 100, get(r1, "errorRate", 100), get(r2, "errorRate", 100), 1, "down"),
        row("取件时长", "分钟", b["pickupMin"], get(r1, "pickupMin"), get(r2, "pickupMin"), 1, "down"),
        row("本期新增投诉", "起", b["lastComplaints"], get(r1, "newComplaints"), get(r2, "newComplaints"), 0, "down"),
        row("累计投诉", "起", b["cumComplaints"], get(r1, "cumComplaints"), get(r2, "cumComplaints"), 0, "down"),
        row("市场份额", "%", b["share"] * 100, get(r1, "share", 100), get(r2, "share", 100), 1),
        row("日均件量", "件/日", b["dailyVolume"], get(r1, "dailyVolume"), get(r2, "dailyVolume"), 0),
        row("员工满意度", "分", 72.0, get(r1, "empSat"), get(r2, "empSat"), 1),
        row("合作稳定性", "分", CFG["coop_base"], get(r1, "cooperationStability"), get(r2, "cooperationStability"), 1),
        row("NPS", "分", b["nps"], get(r1, "nps"), get(r2, "nps"), 0),
        row("两期利润累计", "元", 0.0, get(r1, "serviceProfitDelta"), profit_total, 0),
    ]


# ---------------------------------------------------------------- 诊断
def diagnose(base: Mapping[str, Any]) -> List[Dict[str, str]]:
    b = validate_baseline(base)
    out: List[Dict[str, str]] = []
    if b["errorRate"] >= 0.06:
        out.append({"k": "reliability", "dim": "可靠性",
                    "why": f"错件率 {b['errorRate'] * 100:.1f}%，高于 6% 容忍线",
                    "fix": "扫码 / 双人复核 + 计件错件扣罚"})
    if b["pickupMin"] >= 3:
        out.append({"k": "speed", "dim": "响应性",
                    "why": f"平均取件 {b['pickupMin']:.1f} 分钟，高峰排队明显",
                    "fix": "高峰加人 + 弹性排班"})
    if b["cumComplaints"] >= CFG["warning_complaints"]:
        out.append({"k": "assurance", "dim": "保证性",
                    "why": f"累计投诉 {b['cumComplaints']} 起，已过 {CFG['warning_complaints']} 起预警线"
                           f"，距 {CFG['meeting_complaints']} 起约谈线只剩 {max(0, CFG['meeting_complaints'] - b['cumComplaints'])} 起",
                    "fix": "补救流程 + 赔付承诺"})
    if b["satisfaction"] < 80:
        out.append({"k": "empathy", "dim": "移情性",
                    "why": f"满意度 {b['satisfaction']:.1f} 分，低于 80 分合作基线",
                    "fix": "现场关怀与主动沟通"})
    if not out:
        out.append({"k": "hold", "dim": "守成", "why": "四项指标都在容忍线内",
                    "fix": "维持流程，重点转向市场竞争"})
    return out[:3]


# ---------------------------------------------------------------- 复盘
def build_review(base: Mapping[str, Any], r1: Mapping[str, Any], r2: Mapping[str, Any],
                 score: Mapping[str, Any]) -> Dict[str, Any]:
    b = validate_baseline(base)
    m = score["metrics"]
    items: List[Dict[str, str]] = []

    sat_gain = float(m["satGain"])
    err_gain = float(m["errGain"])
    cut = int(m["complaintCut"])
    share_gain = float(m["shareGain"])

    sat_ok = sat_gain >= 5
    err_ok = err_gain >= 0.02
    cut_ok = cut >= 5

    def _err_phrase() -> str:
        pts = err_gain * 100
        if pts > 0.05:
            return f"错件率下降 {pts:.1f} 个百分点"
        if pts < -0.05:
            return f"错件率上升 {-pts:.1f} 个百分点"
        return "错件率基本持平"

    def _new_phrase() -> str:
        before, after = int(round(float(b["lastComplaints"]))), int(round(float(r2["newComplaints"])))
        if after < before:
            return f"本期新增投诉减少 {before - after} 起（上期 {before} 起 → 本期 {after} 起）"
        if after > before:
            return f"本期新增投诉增加 {after - before} 起（上期 {before} 起 → 本期 {after} 起）"
        return f"本期新增投诉持平（上期 {before} 起 → 本期 {after} 起）"

    def _cum_phrase() -> str:
        # 累计投诉不清零：每期都会把新增投诉累加上去，方向要按累计值本身判断
        before, after = int(round(float(b["cumComplaints"]))), int(round(float(r2["cumComplaints"])))
        if after > before:
            return f"累计投诉仍在上升（{before} 起 → {after} 起，+{after - before} 起）"
        if after < before:
            return f"累计投诉下降（{before} 起 → {after} 起，-{before - after} 起）"
        return f"累计投诉持平（{before} 起 → {after} 起）"

    items.append({
        "title": "服务线：满意度、错件、投诉有没有同时动",
        "level": "good" if (sat_ok and err_ok) else ("warn" if (sat_ok or err_ok) else "bad"),
        "text": (f"满意度 {sat_gain:+.1f} 分、{_err_phrase()}、"
                 f"{_new_phrase()}；{_cum_phrase()}。"
                 + ("三项同向，服务底盘修住了。" if (sat_ok and err_ok and cut_ok)
                    else "改善没落在同一方向：先看是满意度没兑现，还是错件没压住。")),
    })

    follow = r2["input"]["competitiveResponse"] == "follow"
    items.append({
        "title": "份额线：份额是买来的还是换来的",
        "level": "good" if (share_gain >= 0.02 and not follow) else ("warn" if share_gain > 0 else "bad"),
        "text": (f"份额从 {b['share'] * 100:.1f}% 到 {r2['share'] * 100:.1f}%（{share_gain * 100:+.1f} 个点）。"
                 + ("没打价格战，靠差异化与定价组合拿的。" if not follow
                    else "跟价换来的份额，下一轮价格战会原样吐回去，且毛利与合作稳定性双降。")),
    })

    premium = r2["input"]["pricing"] == "premium"
    items.append({
        "title": "定价线：加价与品质是否自洽",
        "level": "good" if (r2.get("premiumOk") or not premium) else "bad",
        "text": (f"3-2 单件毛利 {r2['margin2']:.2f} 元/件，市场利润 {r2['marketProfitDelta']:+,} 元。"
                 + ("品质门槛达标，溢价站得住。" if r2.get("premiumOk")
                    else ("品质未达标仍收增值费，学生把它当成“服务差还多收钱”，份额与满意度同时被扣。"
                          if premium else "没动价格，利润主要来自结构而非加价。"))),
    })

    pay = float(r2["payPerPiece"])
    u_carrier = CFG["carrier_zero_profit_point"] - pay
    safe = u_carrier >= CFG["carrier_safe_margin"]
    risky = u_carrier < CFG["carrier_warn_margin"]
    items.append({
        "title": "谈判线：派费底线守住了没有",
        "level": "good" if safe else ("warn" if not risky else "bad"),
        "text": (f"派费 {pay:.2f} 元/件，快递商单件毛利 u = 0.70 − {pay:.2f} = {u_carrier:+.2f} 元；"
                 f"留存 {r2['retention'] * 100:.1f}%，合作稳定性 {r2['cooperationStability']:.1f} 分。"
                 + (f"仍在安全区（u ≥ {CFG['carrier_safe_margin']:.2f}），供给上限没有被压。"
                    if safe else
                    (f"进入预警区（{CFG['carrier_warn_margin']:.2f} ≤ u < {CFG['carrier_safe_margin']:.2f}）："
                     "留存开始下滑，qS 被压，想放量也放不出去。"
                     if not risky else
                     f"u 已低于 {CFG['carrier_warn_margin']:.2f}，贴着 0.70 元零利润点，快递商随时可能把件分给竞品。"))),
    })

    total = float(score["total"])
    if score["status"] == "terminated":
        verdict = "累计投诉触及 140 起清退线：本阶段判为投诉清退，策略再漂亮也记 0 分，需重做。"
    elif score["status"] == "abandoned":
        verdict = "满意度跌到 20 分弃用线：学生集体弃用，本阶段直接出局。"
    elif score["status"] == "meeting":
        verdict = f"累计投诉进入约谈区（{r2['cumComplaints']} 起）：综合分扣 8 分，还需提交整改方案。"
    elif total >= 85:
        verdict = "三条线同向：服务修住、份额拿到、谈判留有余地，可作为示范组合。"
    elif total >= 75:
        verdict = "整体过线，但至少有一条线是“用别处的代价换来的”，答辩时要讲清代价。"
    elif total >= 60:
        verdict = "刚过及格线：指标有改善但结构不自洽，下一轮容易被反噬。"
    else:
        verdict = "未过线：先回 3-1 把服务底盘修住，再谈市场动作。"

    return {"items": items, "verdict": verdict, "questions": list(QUESTIONS)}


# ---------------------------------------------------------------- 报告
def build_report(base: Mapping[str, Any], r1: Mapping[str, Any], r2: Mapping[str, Any],
                 score: Mapping[str, Any], review: Mapping[str, Any]) -> str:
    b = validate_baseline(base)
    L: List[str] = ["# 驿站风云 · 第三阶段（服务管控与市场竞争）复盘报告", ""]
    L += ["## 一、接手基线", "",
          f"- 日均件量 {b['dailyVolume']} 件/日，满意度 {b['satisfaction']:.1f} 分，"
          f"错件率 {b['errorRate'] * 100:.1f}%，取件 {b['pickupMin']:.1f} 分钟。",
          f"- 累计投诉 {b['cumComplaints']} 起（不清零），上一期新增 {b['lastComplaints']} 起，"
          f"累计利润 {b['cumProfit']:,} 元，派费 {b['payPerPiece']:.2f} 元/件。",
          f"- 市场份额 {b['share'] * 100:.1f}%，服务能力上限 {b['capacityDaily']} 件/日，"
          f"需求上限 {CFG['demand_cap_daily']} 件/日。", ""]

    L += ["## 二、第 3-1 期 服务管控", "",
          f"- 决策：激励 {r1['picks']['incentive']}；排班 {r1['picks']['staffing']}；"
          f"补救 {r1['picks']['remedy']}；方向 {r1['picks']['serviceFocus']}。",
          f"- 结果：满意度 {r1['satisfaction']:.1f} 分，错件率 {r1['errorRate'] * 100:.1f}%，"
          f"取件 {r1['pickupMin']:.1f} 分钟，新增投诉 {r1['newComplaints']} 起，累计 {r1['cumComplaints']} 起。",
          f"- 投入 {r1['serviceCost']:,} 元，单期利润变化 {r1['serviceProfitDelta']:+,} 元，"
          f"员工满意度 {r1['empSat']:.1f} 分（流失风险 {r1['turnoverRisk'] * 100:.1f}%）。", ""]

    L += ["## 三、第 3-2 期 市场竞争", "",
          f"- 决策：差异化 {r2['picks']['differentiation']}；定价 {r2['picks']['pricing']}；"
          f"竞品 {r2['picks']['competitiveResponse']}；谈判 {r2['picks']['negotiation']}。",
          f"- 结果：满意度 {r2['satisfaction']:.1f} 分，份额 {r2['share'] * 100:.2f}%，"
          f"件量 {r2['dailyVolume']} 件/日，派费 {r2['payPerPiece']:.2f} 元/件，留存 {r2['retention'] * 100:.1f}%。",
          f"- 市场投入 {r2['marketCost']:,} 元，单期利润变化 {r2['marketProfitDelta']:+,} 元，"
          f"单件毛利 {r2['margin2']:.2f} 元/件，合作稳定性 {r2['cooperationStability']:.1f} 分。", ""]

    L += ["## 四、两期台账", "",
          "| 指标 | 单位 | 基线 | 3-1 | 3-2 | 累计变化 |", "| --- | --- | --- | --- | --- | --- |"]
    for x in build_ledger(b, r1, r2):
        d = x["digits"]
        ch = "—" if x["change"] is None else f"{x['change']:+.{d}f}"
        L.append(f"| {x['name']} | {x['unit']} | {x['base']:.{d}f} | {x['r1']:.{d}f} | {x['r2']:.{d}f} | {ch} |")
    L.append("")

    if score.get("flags"):
        L += ["## 五、触发的监管与门槛", ""]
        L += [f"- {f}" for f in score["flags"]]
        L.append("")

    L += ["## 六、自动复盘", ""]
    for it in review["items"]:
        L.append(f"- **{it['title']}**：{it['text']}")
    L += ["", f"结论：{review['verdict']}", ""]

    L += ["## 七、评分", "", "| 维度 | 权重 | 得分 |", "| --- | --- | --- |",
          f"| 服务 | 40% | {score['service']:.1f} |",
          f"| 市场 | 35% | {score['market']:.1f} |",
          f"| 谈判与协作 | 25% | {score['negotiation']:.1f} |",
          f"| 综合 | 100% | {score['total']:.1f}（等级 {score['grade']}，状态 {score['status']}） |", ""]

    L += ["## 八、八项决策 → 课程知识点", "", "| 决策项 | 课程 | 知识点 |", "| --- | --- | --- |"]
    index = {k["id"]: k for k in KNOWLEDGE}
    for dec, name in DECISION_NAMES.items():
        kps = [index[i] for i in S3_KB.get(dec, []) if i in index]
        course = kps[0]["course"] if kps else "—"
        L.append(f"| {name} | {course} | " + "；".join(f"{k['id']} {k['title']}" for k in kps) + " |")
    L.append("")

    L += ["## 九、课后自答", ""]
    for i, q in enumerate(review["questions"], 1):
        L.append(f"{i}. {q}")
    L += ["", "说明：阶段三为轻推演，两期不逐期对账；3-1 只判服务，3-2 在 3-1 结果上判市场；"
              "所有数字由同一确定性模型算出，可逐项复算。"]
    return "\n".join(L)


# ---------------------------------------------------------------- 知识点与思考题
def knowledge_for_decision(decision: str) -> List[str]:
    return list(S3_KB.get(decision, []))


def questions() -> List[str]:
    return list(QUESTIONS)


QUESTIONS: List[str] = [
    "用期望理论解释：为什么「计件 + 错件扣罚」在错件率 7% 时有效，而在错件率 2% 时可能反而伤士气？",
    "按单件贡献 0.56 元、30 天一期计算：标准组合 3-1 投入 4,500 元，要多做多少件才能回本？实际件量增长够吗？",
    "如果竞品把向快递商收的派费压到 0.45 元/件抢量（快递商单件毛利 u 从 0.15 抬到 0.25），你要跟就得在 0.55 元的基础上让掉 0.10 元。你的 BATNA 是什么？底线该定在「留存×件量×毛利」的临界点，还是 0.70 元零利润点？",
    "用 SERVQUAL 五维说明：你在 3-1 补的那一维，为什么是当期最短板？另外四维的容忍线各自是多少？",
    "把两期合成一张损益表：哪一项投入的边际回报最高？给出计算过程与判断依据。",
]
