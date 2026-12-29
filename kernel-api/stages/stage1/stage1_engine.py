# -*- coding: utf-8 -*-
"""
阶段一 · 创业测算引擎
核心变化（本轮）：件量不再由系统白给，而是由学生自己判断出的两个假设推出来
1. 有效件量潜力 = 在校人数（公开事实）× 人均月件量（假设）×（1 − 竞争分流（假设））
2. 实际件量 Q = min（有效件量潜力，人员数 × 15,000 × 设备系数）
3. 月收入   = Q × 派费 + Q × 3% × 4 元 + 广告招商
4. 月成本   = 租金 + 人员数 × 6,000 + 设备投入 ÷ 120 + Q × 0.15 + 宣传投入
5. 盈亏平衡 = 固定成本 ÷ 单件贡献（单件贡献 = 派费 − 0.15 + 0.12）
6. 初始投资 = 装修 + 设备 + 两个月押金 + 首批物料；回收期 = 初始投资 ÷ 月利润
7. 资金方案：自有 6 万，缺口按合伙人入股 / 加盟抽成 / 砍档自筹三条路处理
"""
from .stage1_config import (
    POINTS, POINT_GEO, DEVICE_TIERS, CONTRACT_YEARS, DEPRECIATION_MONTHS,
    STAFF_MONTHLY_WAGE, STAFF_CAPACITY, UNIT_OP_COST,
    MAIL_CONVERT_RATE, MAIL_MARGIN, COURIER_REVENUE,
    DECORATION_COST, MATERIAL_COST, DEPOSIT_MONTHS,
    EXCLUSIVE_DAILY_MIN, SELF_FUNDS, EQUITY_PREMIUM, FRANCHISE_SHARE,
    TRIM_DECORATION, TRIM_MATERIAL,
)


def effective_parcels(point_key: str, per_capita=None, diversion=None) -> float:
    """有效件量潜力 = 在校人数 × 人均月件量 ×（1 − 竞争分流）。"""
    p = POINTS[point_key]
    pc = p["per_capita"] if per_capita is None else per_capita
    dv = p["diversion"] if diversion is None else diversion
    return p["students"] * pc * (1.0 - dv)


def unit_contribution(fee: float) -> float:
    """单件贡献 = 派费 − 单件操作成本 + 寄件毛利折算（3% × 4 元）。"""
    return fee - UNIT_OP_COST + MAIL_CONVERT_RATE * MAIL_MARGIN


def courier_cost(point_key: str) -> float:
    """快递商单件配送成本 C（元/件），按区位分档。"""
    return POINT_GEO[point_key]["courier_cost"]


def critical_fee(point_key: str) -> float:
    """临界结算价 p_m* = R − C：超过此价快递商单件亏损、合作谈不下来。"""
    return round(COURIER_REVENUE - POINT_GEO[point_key]["courier_cost"], 2)


def simulate(point_key: str, device_tier: str, staff: int,
             promo: float, ad: float, fee: float,
             per_capita=None, diversion=None,
             decoration=None, material=None) -> dict:
    """创业测算：件量由学生填的两个假设推出，返回利润、盈亏平衡、投资、回收期等。"""
    p = POINTS[point_key]
    d = DEVICE_TIERS[device_tier]

    pc = p["per_capita"] if per_capita is None else per_capita
    dv = p["diversion"] if diversion is None else diversion
    potential = effective_parcels(point_key, pc, dv)

    capacity = staff * STAFF_CAPACITY * d["coef"]
    q = min(potential, capacity)
    bottleneck = "需求" if potential <= capacity else "人员"

    depreciation = d["cost"] / DEPRECIATION_MONTHS
    revenue = q * fee + q * MAIL_CONVERT_RATE * MAIL_MARGIN + ad
    cost = p["rent"] + staff * STAFF_MONTHLY_WAGE + depreciation + q * UNIT_OP_COST + promo
    profit = revenue - cost

    # 盈亏平衡件量：固定成本（不含操作成本，扣除广告收入）÷ 单件贡献
    fixed = p["rent"] + staff * STAFF_MONTHLY_WAGE + depreciation + promo - ad
    breakeven = max(0.0, fixed) / unit_contribution(fee)

    deco = DECORATION_COST if decoration is None else decoration
    matl = MATERIAL_COST if material is None else material
    investment = deco + d["cost"] + DEPOSIT_MONTHS * p["rent"] + matl
    payback_months = (investment / profit) if profit > 0 else None

    # 安全边际 = (实际件量 − 盈亏平衡件量) ÷ 实际件量
    safety_margin = (q - breakeven) / q if q > 0 else -1.0

    # 日均件量（独家合作门槛判断）
    daily_q = q / 30.0
    exclusive_ok = daily_q >= EXCLUSIVE_DAILY_MIN

    # 风险等级（中性提示，不给“好/不好”）
    if profit <= 0:
        risk = "高"
        hint = f"月利润为负，属于结构性亏损，{CONTRACT_YEARS} 年合同也摊薄不了。"
    elif payback_months is not None and payback_months > CONTRACT_YEARS * 12:
        risk = "高"
        hint = "回收期超出合同期，属于结构性风险。"
    elif safety_margin < 0.10:
        risk = "中"
        hint = "安全边际不足 10%，件量小幅波动就会击穿盈亏平衡。"
    elif payback_months is not None and payback_months > CONTRACT_YEARS * 12 * 0.5:
        risk = "中"
        hint = (f"回收期约 {payback_months:.0f} 个月，吃掉合同期一半以上；"
                f"第 3 年考核不过续不上，剩下的钱就白投了。")
    else:
        risk = "低"
        hint = "件量、租金与人员配置匹配，回收期在合同期内。"

    return {
        "point_key": point_key,
        "point": p["name"],
        "students": p["students"],
        "device_tier": device_tier,
        "staff": staff,
        "promo": promo,
        "ad": ad,
        "fee": fee,
        "per_capita": pc,
        "diversion": dv,
        "potential": potential,
        "capacity": capacity,
        "q": q,
        "daily_q": daily_q,
        "exclusive_ok": exclusive_ok,
        "bottleneck": bottleneck,
        "revenue": revenue,
        "cost": cost,
        "profit": profit,
        "breakeven": breakeven,
        "safety_margin": safety_margin,
        "investment": investment,
        "payback_months": payback_months,
        "risk": risk,
        "risk_hint": hint,
    }


def finance_plan(result: dict, mode: str) -> dict:
    """三条融资路：算清缺口、出让的股权或每月的抽成、以及自己最终落多少。"""
    inv = result["investment"]
    profit = result["profit"]
    gap = max(0.0, inv - SELF_FUNDS)

    if mode == "partner":
        equity = gap / (inv * EQUITY_PREMIUM) if gap > 0 else 0.0
        equity = min(0.90, equity)
        take = profit * equity
        return {
            "mode": mode, "name": "合伙人入股", "gap": gap,
            "equity": equity, "monthly_cost": take,
            "take_home": profit - take,
            "note": (f"缺口 {gap:,.0f} 元由合伙人补，按投前估值溢价 "
                     f"{EQUITY_PREMIUM - 1:.0%} 折股，出让 {equity * 100:.0f}% 股权；"
                     f"每月按股权分走 {take:,.0f} 元，自己留 {profit - take:,.0f} 元。"),
        }
    if mode == "franchise":
        cut = result["revenue"] * FRANCHISE_SHARE
        return {
            "mode": mode, "name": "加盟方出资", "gap": gap,
            "equity": 0.0, "monthly_cost": cut,
            "take_home": profit - cut,
            "note": (f"缺口 {gap:,.0f} 元由总部出设备款换走经营权，每月按营业额抽成 "
                     f"{FRANCHISE_SHARE:.0%}（{cut:,.0f} 元），自己留 {profit - cut:,.0f} 元；"
                     "股权不稀释，但抽成会随营业额一起涨。"),
        }
    # 砍档自筹：设备降到基础档、装修与物料压缩（投资重算见 UI 端调用 simulate）
    return {
        "mode": "trim", "name": "砍档自筹", "gap": gap,
        "equity": 0.0, "monthly_cost": 0.0,
        "take_home": profit,
        "note": (f"设备降档、装修压到 {TRIM_DECORATION / 10000:.1f} 万，自有 6 万就够；"
                 "代价是处理能力系数下降，需求接不满，利润反而少。"),
    }


def export_profile(result: dict, canvas: dict,
                   finance: dict = None, growth: dict = None) -> dict:
    """生成创业档案 JSON（记录假设、资金结构与成长判断）。"""
    return {
        "stage": "阶段一 · 创业管理",
        "point": result["point"],
        "assumptions": {
            "per_capita": round(result["per_capita"], 2),
            "diversion": round(result["diversion"], 3),
        },
        "device_tier": result["device_tier"],
        "staff": result["staff"],
        "fee": result["fee"],
        "monthly_profit": round(result["profit"], 2),
        "breakeven": round(result["breakeven"], 0),
        "investment": round(result["investment"], 2),
        "payback_months": (round(result["payback_months"], 1)
                           if result["payback_months"] is not None else None),
        "finance": finance or None,
        "growth": growth or None,
        "risk": result["risk"],
        "canvas": canvas,
    }
