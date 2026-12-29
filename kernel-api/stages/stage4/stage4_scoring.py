# -*- coding: utf-8 -*-
"""
阶段四 · 评分（100 分 = 量化 50 + 知识点引导 25 + 文字 25，全部由 Python 规则算出）
    量化 50 ── 组合决策 18（情景匹配/对冲/自算现金）+ 结算结果 22（vs 最优单一）
              + 止损线 10
    引导 25 ── SWOT 10 + PEST 8 + 结论三问 7（见 stage4_knowledge.py）
    文字 25 ── 复盘归因 15 + 备选方案 10
不用大模型：这一阶段的评价要能被复核（同一输入必得同一分），也是"虚拟仿真软件赛道"的要求。
"""
from .stage4_config import (
    STRATEGY_LIST, SCENARIO_CARDS, SCORE_DECISION, SCORE_RESULT, SCORE_REVIEW,
    EXPANSION_SERVICE_MIN,
)
from .stage4_engine import normalize_weights

CAUSE_OPTIONS = [
    "组合本身没配好：该重仓的没重仓、该留的没留",
    "情景判断错了：没预料到这个冲击",
    "执行能力不够：服务分、人员、流程撑不住",
    "运气：抽签位置不好",
]


def _score_decision(settled: dict, my_cash) -> dict:
    """权重与情景匹配 10 + 对冲 8 + 自算现金流 7。"""
    w = settled["weights"]
    frac = settled["frac"]
    sc = settled["base3"]["scenario"]
    svc = float(settled["base3"]["baseline"]["service_score"])
    notes = []
    fit = 10.0

    if sc == "保守":
        if frac["扩张"] > 0.60:
            fit -= 4.0
            notes.append("保守情景里把六成以上筹码压在扩张上：需求没增长，8 万投入摊不薄")
        if frac["退出"] > 0.50:
            fit -= 3.0
            notes.append("保守情景下过半筹码选择退出：等于把还能赚钱的盘子提前关掉")
    elif sc == "中性":
        if max(frac.values()) >= 0.85:
            fit -= 4.0
            notes.append("中性情景单押一个策略 85% 以上：收入与成本两头都在动，没有缓冲")
        if frac["副业"] == 0 and frac["扩张"] == 0:
            fit -= 2.0
            notes.append("中性情景完全不加新收入：派费被压 10%、租金涨 8%，只靠维持会被挤薄")
    else:                                        # 压力
        if frac["扩张"] > 0.40:
            fit -= 5.0
            notes.append("压力情景下四成以上押扩张：派费降 30% 时扩张的期望已经被打到很低"
                         "（本情景期望 "
                         f"{settled['table']['扩张']['expect']:,.1f} 万），再加 8 万投入是加速失血")
        if frac["退出"] == 0 and frac["维持"] == 0:
            fit -= 3.0
            notes.append("压力情景里没有任何保现金的筹码：一句“扛过去”不能当方案")
    if svc < EXPANSION_SERVICE_MIN and frac["扩张"] > 0.30:
        fit -= 1.5
        notes.append(f"服务分 {svc:.0f} 分低于 {EXPANSION_SERVICE_MIN:.0f}，"
                     "扩张的执行能力本身要打折，却还重仓扩张")

    hhi = settled["hhi"]
    if hhi <= 0.40:
        hedge, hedge_note = 8.0, "四个策略分散得开，单一情景冲击打不穿，组合起到了对冲作用。"
    elif hhi <= 0.60:
        hedge, hedge_note = 6.0, "有两个以上方向，风险有分散，但没有为最坏情景留出专门的筹码。"
    elif hhi <= 0.85:
        hedge, hedge_note = 3.5, "筹码集中在一个方向，只有一条路可走，情景一变就要重来。"
    else:
        hedge, hedge_note = 1.5, "几乎全押一个策略：这不是战略，是一次下注。"

    calc, calc_note = 0.0, "没有提交自己算的三年现金流，这一块拿不到分。"
    if my_cash and my_cash > 0:
        err = abs(my_cash - settled["combo"]) / abs(settled["combo"]) if settled["combo"] else 1.0
        if err <= 0.10:
            calc, calc_note = 7.0, "三年现金流算得准，口径与系统一致。"
        elif err <= 0.20:
            calc, calc_note = 5.0, f"三年现金流差 {err * 100:.0f}%，口径大致对但有漏项。"
        elif err <= 0.35:
            calc, calc_note = 2.5, (f"三年现金流差 {err * 100:.0f}%，"
                                    "常见漏项是负债利息与一次性投入。")
        else:
            calc, calc_note = 0.5, (f"三年现金流差 {err * 100:.0f}%，"
                                    f"系统按你的配置算是 {settled['combo']:,.1f} 万，"
                                    "先把“收入−成本−利息”这条线重算一遍。")

    raw = max(0.0, min(SCORE_DECISION, fit + hedge + calc))
    k = 18.0 / SCORE_DECISION                     # 25 分口径 → 18 分口径
    parts = [p.rstrip("。") for p in (notes + [hedge_note, calc_note]) if p]
    reason = "；".join(parts) + "。"
    return {"name": "组合决策（情景匹配 + 对冲 + 测算）", "score": round(raw * k, 1),
            "max": 18.0, "reason": reason,
            "parts": {"情景匹配": round(fit * k, 1), "对冲": round(hedge * k, 1),
                      "现金流测算": round(calc * k, 1)}}


def _score_result(settled: dict, cf: dict) -> dict:
    """与本情景最优单一方案比（都按各自风险调整后），达标即满分。"""
    best = settled["table"][cf["best"]]
    bench = max(0.5, cf["best_cash"] * (1 - best["risk"] * 0.5))
    ratio = max(0.0, settled["combo_adj"]) / bench
    score = min(SCORE_RESULT, SCORE_RESULT * ratio) * (22.0 / SCORE_RESULT)
    gap = cf["gap"]
    if ratio >= 0.98:
        note = (f"与最优单一方案（{cf['best']}）基本持平（差距 {gap:+.1f} 万），"
                "组合没有白分散。")
    elif ratio >= 0.85:
        note = (f"比最优单一方案（{cf['best']}）少 {gap:.1f} 万，"
                "换来的是抗情景变化的能力，这个交换是合理的。")
    elif ratio >= 0.60:
        note = (f"比最优单一方案（{cf['best']}）少 {gap:.1f} 万，"
                "分散过头了——留了太多筹码在最差的那条路上。")
    else:
        note = (f"只拿到最优单一方案（{cf['best']}，{cf['best_cash']:.1f} 万）的 {ratio * 100:.0f}%，"
                f"少 {gap:.1f} 万：这次组合既没吃到最好的，也没防住最坏的。")
    return {"name": "结算结果（风险调整后 vs 最优单一）", "score": round(score, 1),
            "max": 22.0, "reason": note,
            "parts": {"达成率": round(ratio * 100, 1)}}


def _score_review(review: dict, settled: dict, cf: dict) -> dict:
    """归因 15 + 备选方案 10 + 止损线 10。"""
    review = review or {}
    cause = review.get("cause") or ""
    plan_b = (review.get("plan_b") or "").strip()
    stop = (review.get("stop_line") or "").strip()
    notes = []

    # 归因：能不能说到自己身上（情景是抽的，怪抽签最没意义）
    if not cause:
        attr, attr_note = 0.0, "没有做归因：差距摆在那里，不说清为什么等于没复盘。"
    elif "运气" in cause:
        attr, attr_note = 3.0, ("把差距归给抽签：同一情景全班用的是同一个抽样分位，"
                                "差距只可能来自配置，不来自运气。")
    elif "情景判断" in cause:
        attr, attr_note = 7.0, ("归到情景：情景是抽的、不能选，能改的是“在每个情景里怎么配”，"
                                "归因要落到配置上。")
    else:
        attr = 13.0
        attr_note = f"归因落在{('组合配置' if '组合' in cause else '执行能力')}上，方向对。"
        if len((review.get("note") or "").strip()) >= 30:
            attr = 15.0
            attr_note += "还写清了具体是哪一块（哪条筹码、哪个能力）。"
        elif len((review.get("note") or "").strip()) == 0:
            attr = 11.0
            attr_note += "但没写出具体是哪一条，答辩时容易被追问。"

    # 备选方案：必须是"如果……就……"的条件动作
    cond = any(k in plan_b for k in ("如果", "若", "一旦", "万一"))
    has_num = any(ch.isdigit() for ch in plan_b)
    act = any(k in plan_b for k in ("减", "停", "退", "转", "砍", "撤", "卖", "降", "调"))
    if len(plan_b) < 20:
        planb, planb_note = 0.0, "没有备选方案：战略只准备了一条路，等于把风险全押在预测上。"
    else:
        planb = 4.0
        planb_note = "写了备选方案"
        if cond:
            planb += 2.5
        if has_num and act:
            planb += 3.5
            planb_note += "，且是可执行的条件动作（有阈值、有动作）"
        elif act:
            planb += 1.5
            planb_note += "，有动作但没有触发阈值"
        planb_note += "。"

    # 止损线：风险官的底线，必须有数字
    if not stop:
        stop_pts, stop_note = 0.0, "没有设止损线：风险官没给底线，等于允许无限亏损。"
    elif any(ch.isdigit() for ch in stop) and any(
            k in stop for k in ("就", "则", "立即", "停止", "退出", "减", "关")):
        stop_pts, stop_note = 10.0, "止损线有阈值也有动作，可以直接执行。"
    elif any(ch.isdigit() for ch in stop):
        stop_pts, stop_note = 6.0, "止损线有数字，但没写“到线之后做什么动作”。"
    else:
        stop_pts, stop_note = 2.5, "止损线没有数字，“差不多就停”不是执行标准。"

    text = min(25.0, attr + planb)                 # 文字 25：归因 15 + 备选 10
    text_item = {"name": "文字：复盘归因与备选方案", "score": round(text, 1),
                 "max": 25.0,
                 "reason": "；".join([p.rstrip("。") for p in (attr_note, planb_note) if p]) + "。",
                 "parts": {"归因": round(attr, 1), "备选方案": round(planb, 1)}}
    stop_item = {"name": "量化：止损线（风险官底线）", "score": round(stop_pts, 1),
                 "max": 10.0, "reason": stop_note,
                 "parts": {"止损线": stop_pts}}
    return text_item, stop_item


def score_stage4(settled: dict, cf: dict, my_cash, review: dict = None,
                 knowledge: dict = None) -> dict:
    """knowledge = stage4_knowledge.score_knowledge() 的返回；不传则引导 25 分记 0。"""
    review = review or {}
    text_item, stop_item = _score_review(review, settled, cf)
    items = [_score_decision(settled, my_cash),
             _score_result(settled, cf),
             stop_item,
             text_item]
    know_items = []
    if knowledge:
        for nm, key, mx in (("K1 SWOT 四格（S/W/O/T）", "k1", 10),
                            ("K2 PEST 四方面", "k2", 8),
                            ("K3 结论三问（假设/证伪/最坏）", "k3", 7)):
            know_items.append({"name": nm, "score": knowledge[key], "max": mx,
                               "reason": _k_reason(knowledge, key)})
        items += know_items
    else:
        items.append({"name": "知识点引导（SWOT/PEST/结论三问）", "score": 0.0,
                      "max": 25.0, "reason": "没有提交知识点卡，引导 25 分不进入总分。"})
    total = sum(i["score"] for i in items)

    advice = []
    if not my_cash:
        advice.append("没提交自己算的三年现金流，决策分里少了 7 分的测算项。")
    if settled["hhi"] > 0.60:
        advice.append(f"筹码集中度 {settled['hhi']:.2f}（1＝全押一个方向），"
                      "四个策略至少留两个有实质权重（各 ≥20%）才叫组合。")
    if cf["gap"] > 0:
        advice.append(f"与最优单一方案（{cf['best']}）差 {cf['gap']:.1f} 万："
                      "复盘时要说清这 1 份差距是“主动买保险”还是“配错了”，两者评价不同。")
    worst = min(STRATEGY_LIST, key=lambda k: settled["per_cash"][k])
    if settled["frac"][worst] >= 0.30:
        advice.append(f"你把 {settled['frac'][worst] * 100:.0f}% 的筹码放在本情景最差的"
                      f"「{worst}」（{settled['per_cash'][worst]:.1f} 万）上，要么给出理由，要么调仓。")
    if not (review.get("stop_line") or "").strip():
        advice.append("风险官还没设止损线：给一个数字（现金低于多少万就退出），比写十句“控制风险”有用。")
    if knowledge:
        advice += knowledge.get("advice", [])
    else:
        advice.append("没做知识点卡：SWOT 四格与结论三问是这 25 分，也是答辩时最容易被追问的地方。")
    return {"items": items, "total": round(total, 1), "advice": advice,
            "comment": _comment(total, settled, cf, review)}


def _comment(total: float, settled: dict, cf: dict, review: dict) -> str:
    if total >= 85:
        head = "这一局配置与复盘都站得住"
    elif total >= 70:
        head = "配置方向对，但有一处明显偏了"
    elif total >= 55:
        head = "能算清账，但配置与情景不咬合"
    else:
        head = "这一局更像下注，不像战略"
    tail = (f"结果 {settled['combo_adj']:.1f} 万（风险调整后），"
            f"最优单一 {cf['best']} {cf['best_cash']:.1f} 万")
    if not (review.get("stop_line") or "").strip():
        tail += "；缺止损线"
    return f"{head}：{tail}。"


def _k_reason(knowledge: dict, key: str) -> str:
    cells = (knowledge.get("cells") or {}).get(
        {"k1": "swot", "k2": "pest", "k3": "concl"}[key], [])
    weak = [c for c in cells if c["得分"] < c["满分"] * 0.6]
    full = knowledge[key]
    mx = {"k1": 10, "k2": 8, "k3": 7}[key]
    if not weak:
        return f"{full}/{mx}：八格都带数字，站得住。"
    names = [c.get("格") or c.get("问", "") for c in weak]
    return f"{full}/{mx}：{'、'.join(n[:12] for n in names[:3])} 这几格字数或数字不够。"
