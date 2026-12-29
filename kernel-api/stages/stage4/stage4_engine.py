# -*- coding: utf-8 -*-
"""
阶段四 · 战略投资决策局 —— 推演引擎
与原控制台版的差别（都在注释里写清，便于答辩解释）：
1. 现金流不再写死为"12—18 万"这类随机区间，而是由基线（营收/固定成本/负债/服务分）+ 情景冲击推导；
2. 情景与权重确定后，抽样分位 u 也确定（同一情景全班同一抽签），结果可复现、可复核；
3. 反事实用与组合完全相同的 u，比较"我的组合"和"最优单一策略"，差距才归因于决策本身；
4. 组合风险按分散化折减（不是加权平均），体现对冲的真实作用。
"""
import hashlib

from .stage4_config import (
    BASE_BASELINE, STRATEGIES, STRATEGY_LIST, SCENARIO_CARDS,
    HORIZON_YEARS, DEBT_ANNUAL_RATE, EXPANSION_SERVICE_MIN,
    DIVERSIFY_FLOOR, SEED_DEFAULT, U_BASE,
)


# ============================================================
# 一、基线与情景
# ============================================================
def normalize_weights(weights: dict) -> dict:
    """权重归一：缺省 0，负数归零；合计不足 100 时按比例拉满（界面另有校验）。"""
    w = {k: max(0.0, float((weights or {}).get(k, 0.0) or 0.0)) for k in STRATEGY_LIST}
    s = sum(w.values())
    if s <= 0:
        return {k: 0.0 for k in STRATEGY_LIST}
    if abs(s - 100.0) > 0.01:
        w = {k: v / s * 100.0 for k, v in w.items()}
    return w


def baseline_3y(baseline: dict, scenario: str) -> dict:
    """基线 + 情景冲击 → 三年可分配现金（万元）。这是四套战略共同的底盘。"""
    b = dict(BASE_BASELINE)
    b.update({k: v for k, v in (baseline or {}).items() if v is not None})
    sc = SCENARIO_CARDS[scenario]
    rev = float(b["current_revenue"]) * sc["rev_mult"]
    cost = float(b["fixed_cost"]) * sc["cost_mult"]
    interest = float(b["debt"]) * DEBT_ANNUAL_RATE
    annual = rev - cost - interest
    three = annual * HORIZON_YEARS - float(b["debt"])
    return {
        "baseline": b, "scenario": scenario,
        "rev": rev, "cost": cost, "interest": interest,
        "annual": annual, "three": three,
        "rev_mult": sc["rev_mult"], "cost_mult": sc["cost_mult"],
    }


def _u_for(scenario: str, seed: int = SEED_DEFAULT) -> float:
    """同一情景 + 同一随机种子 → 同一个抽样分位（可复现、全班可比）。"""
    h = hashlib.md5(f"{scenario}|{seed}".encode("utf-8")).hexdigest()
    frac = int(h[:8], 16) / 0xFFFFFFFF          # 0—1
    return round(0.30 + 0.50 * frac, 4)          # 收在 30%—80% 分位，避免两端极端


def strategy_table(base3: dict, scenario: str) -> dict:
    """四套战略在当前情景下的期望与区间。"""
    sc = SCENARIO_CARDS[scenario]
    svc = float(base3["baseline"]["service_score"])
    out = {}
    for key in STRATEGY_LIST:
        stg = STRATEGIES[key]
        mult = stg["mult"]
        note = ""
        if key == "扩张" and svc < EXPANSION_SERVICE_MIN:
            mult = mult * 0.90
            note = (f"服务分 {svc:.0f} < {EXPANSION_SERVICE_MIN:.0f}，"
                    "复制的是不成熟的流程，扩张效果 ×0.90")
        expect = base3["three"] * mult - stg["invest"]
        half = max(abs(expect), 1.0) * stg["vol"]
        risk = min(0.90, stg["risk"] + sc["risk_premium"])
        out[key] = {
            "expect": round(expect, 2),
            "low": round(expect - half, 2),
            "high": round(expect + half, 2),
            "risk": round(risk, 2),
            "invest": stg["invest"],
            "mult": round(mult, 3),
            "vol": stg["vol"],
            "note": note,
        }
    return out


def cash_at(table: dict, key: str, u: float) -> float:
    """在给定分位 u 上取该战略的实现值（区间内线性插值）。"""
    row = table[key]
    return round(row["low"] + (row["high"] - row["low"]) * u, 2)


# ============================================================
# 二、组合结算
# ============================================================
def settle(baseline: dict, scenario: str, weights: dict,
           seed: int = SEED_DEFAULT) -> dict:
    """组合结算：期望现金流、风险调整后现金流、组合风险与分散度。"""
    w = normalize_weights(weights)
    base3 = baseline_3y(baseline, scenario)
    table = strategy_table(base3, scenario)
    u = _u_for(scenario, seed)

    per = {k: cash_at(table, k, u) for k in STRATEGY_LIST}
    frac = {k: w[k] / 100.0 for k in STRATEGY_LIST}
    combo = round(sum(per[k] * frac[k] for k in STRATEGY_LIST), 2)
    combo_low = round(sum(table[k]["low"] * frac[k] for k in STRATEGY_LIST), 2)
    combo_high = round(sum(table[k]["high"] * frac[k] for k in STRATEGY_LIST), 2)

    risk_bar = sum(table[k]["risk"] * frac[k] for k in STRATEGY_LIST)
    hhi = sum(f ** 2 for f in frac.values())         # 1=全押一个，0.25=四等分
    diversify = DIVERSIFY_FLOOR + (1 - DIVERSIFY_FLOOR) * (hhi ** 0.5)
    combo_risk = round(risk_bar * diversify, 3)

    # 风险把结果往区间下沿拉：风险越高，拉得越多
    downward = max(0.0, combo - combo_low)
    combo_adj = round(combo - downward * combo_risk, 2)

    # 敏感性：营收 ±10% 时，同一组合的结果区间
    sens = {}
    for tag, mult in (("营收 −10%", 0.90), ("营收 +10%", 1.10)):
        b2 = dict(base3["baseline"])
        b2["current_revenue"] = float(b2["current_revenue"]) * mult
        t2 = strategy_table(baseline_3y(b2, scenario), scenario)
        v = round(sum(cash_at(t2, k, u) * frac[k] for k in STRATEGY_LIST), 2)
        sens[tag] = v

    return {
        "weights": w, "frac": frac, "u": u, "seed": seed,
        "base3": base3, "table": table, "per_cash": per,
        "combo": combo, "combo_low": combo_low, "combo_high": combo_high,
        "combo_risk": combo_risk, "risk_bar": round(risk_bar, 3),
        "hhi": round(hhi, 3), "diversify": round(diversify, 3),
        "combo_adj": combo_adj,
        "sens": sens,
    }


def counterfactual(settled: dict) -> dict:
    """同一 u 下的单一策略结果，找出最优单一方案，并算与本组的差距。"""
    table, u = settled["table"], settled["u"]
    single = {k: cash_at(table, k, u) for k in STRATEGY_LIST}
    best = max(single, key=lambda k: single[k])
    gap = round(single[best] - settled["combo"], 2)
    gap_adj = round(single[best] * (1 - table[best]["risk"] * 0.5)
                    - settled["combo_adj"], 2)
    return {"single": single, "best": best, "best_cash": single[best],
            "gap": gap, "gap_risk_adj": gap_adj}


# ============================================================
# 三、导出
# ============================================================
def export_record(team_name: str, settled: dict, cf: dict, review: dict,
                  score: dict = None) -> dict:
    """全量记录（教师端 CSV 与 JSON 都用这一份，保证口径一致）。"""
    b = settled["base3"]
    return {
        "team_name": team_name,
        "scenario": b["scenario"],
        "baseline": {k: b["baseline"][k] for k in
                     ("current_revenue", "fixed_cost", "debt", "service_score")},
        "baseline_annual_profit": round(b["annual"], 2),
        "baseline_3y_cash": round(b["three"], 2),
        "seed": settled["seed"], "u": settled["u"],
        "weights": settled["weights"],
        "strategy_expect": {k: settled["table"][k]["expect"] for k in STRATEGY_LIST},
        "strategy_low_high": {k: [settled["table"][k]["low"], settled["table"][k]["high"]]
                              for k in STRATEGY_LIST},
        "strategy_cash": settled["per_cash"],
        "combo_cash": settled["combo"],
        "combo_cash_risk_adj": settled["combo_adj"],
        "combo_risk": settled["combo_risk"],
        "diversify": settled["diversify"],
        "sens": settled["sens"],
        "best_single": cf["best"], "best_single_cash": cf["best_cash"],
        "gap_vs_best": cf["gap"],
        "review": review or {},
        "score": (score or {}).get("total"),
        "score_items": (score or {}).get("items"),
    }
