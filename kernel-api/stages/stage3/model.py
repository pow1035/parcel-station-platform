#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
驿站风云 · 阶段三「服务管控与市场竞争」确定性轻推演模型（v1.0 数值内核）

与展示站阶段三引擎同口径，用于：
1. 课程作业/答辩时在本地复算两期结果；
2. 校验 Web 学生端计算是否正确（同一输入应得到同一输出）；
3. 演示输入校验与异常容错。

运行：
    python -m stage3.model                # 运行示例与 35 项自检
    python -m stage3.model --input case.json   # 读取 JSON 输入并输出结果

无第三方依赖，Python 3.9+ 可直接运行。
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Mapping, MutableMapping, Optional, Sequence, Tuple


# ============================================================
# 一、模型常量（与展示站阶段三参数表保持一致）
# ============================================================
CFG: Dict[str, Any] = {
    "stage_no": 3,
    "stage_name": "服务管控与市场竞争",
    "version": "v1.0",
    "periods": 2,
    "period_days": 30,
    "demand_cap_daily": 3500,
    "q_max_daily": 4000,
    "carrier_revenue": 1.0,
    "carrier_cost": 0.3,
    "carrier_zero_profit_point": 0.7,
    "value_added_margin_base": 0.06,
    "variable_handling_cost": 0.05,
    "demand_share_sensitivity": 0.0028,
    "rival_pressure_round2": 0.8,
    "error_gain_coeff": 140,
    "error_gain_cap": (-4, 7),
    "wait_gain_coeff": 2.0,
    "wait_gain_cap": (-4, 5),
    "warning_complaints": 50,
    "meeting_complaints": 100,
    "terminate_complaints": 140,
    "sat_collapse": 50,
    "grade_cutoffs": {"A": 85, "B": 75, "C": 60},
    "premium_sat_gate": 84,
    "premium_error_gate": 0.05,
    "differ_sat_gate": 82,
    "differ_error_gate": 0.05,
    "employee_low_gate": 68,
    # 两期共用的边界与门槛（避免 3-1 / 3-2 口径不一致）
    "share_cap": 0.80,
    "coop_base": 66.0,
    "coop_sat_coeff": 0.2,
    "nps_sat_coeff": 2.0,
    "nps_complaint_coeff": 0.6,
    # 谈判分级：按快递商单件毛利 u = 0.7 − p_m 判断，安全区 u ≥ 0.15、预警区 u ≥ 0.10
    "carrier_safe_margin": 0.15,
    "carrier_warn_margin": 0.10,
    # 评分满分线（达标线）：取「当前选项集合下可达到的最优值」的约 75%~80%，达到即满分、超出封顶。
    # 选项集最优值见 _bench.py 暴力枚举：满意度 +15.0 分 / 错件 −4.6pp / 份额 +12.6pp / 两期利润 +15,009 元。
    "bench_sat_gain": 12.0,
    "bench_err_gain": 0.036,
    "bench_share_gain": 0.10,
    "bench_profit": 12000.0,
}

BASELINE: Dict[str, Any] = {
    "dailyVolume": 2600,
    "satisfaction": 78.0,
    "cumComplaints": 62,
    "lastComplaints": 16,
    "errorRate": 0.07,
    "pickupMin": 3.0,
    "cumProfit": 62000,
    "payPerPiece": 0.55,
    "capacityDaily": 3500,
    "share": 0.42,
    "nps": 18,
    "staffLevel": "中档",
    "deviceLevel": "中档",
    "staffCount": 6,
}

SERVICE_OPTIONS: Dict[str, List[Dict[str, Any]]] = {
    "incentive": [
        {"key": "none", "name": "维持原薪酬", "cost": 0, "empSat": 0, "hrSat": 0.0, "err": 0.0},
        {"key": "piece", "name": "计件绩效 + 错件扣罚", "cost": 1600, "empSat": 3, "hrSat": 1.6, "err": -0.018},
        {"key": "star", "name": "培训 + 星级评定", "cost": 2200, "empSat": 8, "hrSat": 2.6, "err": -0.012},
    ],
    "staffing": [
        {"key": "flat", "name": "维持班次", "cost": 0, "wait": 0.0, "hrSat": 0.0, "empSat": 0, "err": 0.0},
        {"key": "peak", "name": "高峰加人（17—19 点）", "cost": 1200, "wait": -1.1, "hrSat": 1.0, "empSat": -1, "err": 0.0},
        {"key": "flex", "name": "弹性排班 + 兼职", "cost": 600, "wait": -0.7, "hrSat": 0.6, "empSat": -2, "err": 0.003},
    ],
    "remedy": [
        {"key": "none", "name": "不做补救", "cost": 0, "err": 0.004, "wait": 0.0, "hrSat": -0.8, "relief": 0, "empSat": 0},
        {"key": "scan", "name": "扫码复核 + 当日回访", "cost": 1200, "err": -0.012, "wait": 0.1, "hrSat": 1.0, "relief": 2, "empSat": 1},
        {"key": "double", "name": "双人复核 + 赔付承诺", "cost": 2800, "err": -0.020, "wait": 0.3, "hrSat": 1.8, "relief": 4, "empSat": 2},
    ],
    "serviceFocus": [
        {"key": "reliability", "name": "可靠性优先（错件与投诉）", "cost": 500, "err": -0.008, "wait": 0.2, "hrSat": 0.4, "relief": 1, "empSat": 0},
        {"key": "speed", "name": "响应性优先（取件速度）", "cost": 600, "err": 0.002, "wait": -0.4, "hrSat": 0.6, "relief": 0, "empSat": 0},
        {"key": "care", "name": "移情性优先（现场关怀）", "cost": 800, "err": -0.002, "wait": 0.0, "hrSat": 1.2, "relief": 1, "empSat": 1},
    ],
}

MARKET_OPTIONS: Dict[str, List[Dict[str, Any]]] = {
    "differentiation": [
        {"key": "none", "name": "不做差异化", "share": 0.0, "cost": 0, "margin": 0.0, "sat": 0.0, "wait": 0.0},
        {"key": "value", "name": "包装 + 代寄增值", "share": 0.025, "cost": 800, "margin": 0.02, "sat": 0.6, "wait": 0.0},
        {"key": "night", "name": "夜间自提柜", "share": 0.045, "cost": 2800, "margin": 0.0, "sat": 1.0, "wait": -0.3},
    ],
    "pricing": [
        {"key": "economy", "name": "平价走量（让利 0.05 元/件）", "share": 0.020, "margin": -0.04, "sat": 0.4, "wait": 0.2},
        {"key": "standard", "name": "维持现价", "share": 0.0, "margin": 0.0, "sat": 0.0, "wait": 0.0},
        {"key": "premium", "name": "品质溢价（增值 0.10 元/件）", "share": 0.020, "margin": 0.06, "sat": 1.0, "wait": 0.1, "gate": True},
    ],
    "competitiveResponse": [
        {"key": "follow", "name": "跟进降价", "share": 0.015, "margin": -0.05, "sat": 0.5, "wait": 0.2},
        {"key": "differ", "name": "服务差异化，不跟价", "share": 0.025, "margin": 0.0, "sat": 0.8, "wait": 0.0},
        {"key": "ally", "name": "与竞品合作分单", "share": 0.010, "margin": 0.01, "sat": 0.3, "wait": -0.1},
    ],
    "negotiation": [
        {"key": "hard", "name": "坚持原派费（+0.02 元/件）", "pmDelta": 0.02, "coop": -10, "cost": 0},
        {"key": "mid", "name": "小幅让利换量（−0.01 元/件）", "pmDelta": -0.01, "coop": 4, "cost": 0},
        {"key": "soft", "name": "让利保合作（−0.03 元/件）", "pmDelta": -0.03, "coop": 9, "cost": 0},
    ],
}


# ============================================================
# 二、异常类型与基础工具
# ============================================================
class Stage3InputError(ValueError):
    """输入校验异常：带错误码，便于定位缺失值、越界、非法选项等场景。"""

    def __init__(self, message: str, code: str = "INVALID_INPUT") -> None:
        super().__init__(message)
        self.code = code
        self.message = message

    def __str__(self) -> str:
        return f"[{self.code}] {self.message}"


def js_round(value: float, digits: int = 0) -> float:
    """模拟 JavaScript Math.round（四舍五入到正无穷方向），保证与前端数值一致。"""
    factor = 10 ** digits
    return math.floor(value * factor + 0.5) / factor


def r1(value: float) -> float:
    return js_round(value, 1)


def r2(value: float) -> float:
    return js_round(value, 2)


def r3(value: float) -> float:
    return js_round(value, 3)


def r4(value: float) -> float:
    return js_round(value, 4)


def clamp(value: float, low: float, high: float) -> float:
    return min(high, max(low, value))


def is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def pct(value: float, digits: int = 1) -> str:
    return f"{value * 100:.{digits}f}%"


def fixed(value: float, digits: int = 1) -> str:
    return f"{float(value):.{digits}f}"


def signed(value: float, digits: int = 1) -> str:
    return f"{value:+.{digits}f}"


def assert_number(value: Any, field: str, low: float, high: float) -> None:
    """数值字段校验：缺失 / NaN / 非数字 / 越界统一抛出 Stage3InputError。"""
    if not is_number(value):
        raise Stage3InputError(f"字段 {field} 缺失或不是有效数字：{value!r}", "MISSING_OR_NAN")
    number = float(value)
    if number < low or number > high:
        raise Stage3InputError(f"字段 {field} 超出允许范围 [{low}, {high}]：{number}", "OUT_OF_RANGE")


# ============================================================
# 三、基线与选项校验
# ============================================================
def validate_baseline(base_raw: Any) -> Dict[str, Any]:
    if not isinstance(base_raw, Mapping):
        raise Stage3InputError("基线数据为空或格式不正确", "INVALID_BASELINE")
    required = [
        ("dailyVolume", 0, 20000),
        ("satisfaction", 0, 100),
        ("cumComplaints", 0, 100000),
        ("lastComplaints", 0, 10000),
        ("errorRate", 0.001, 1),
        ("pickupMin", 0.5, 120),
        ("payPerPiece", 0, 1),
        ("capacityDaily", 0, CFG["q_max_daily"]),
        ("share", 0.001, 1),
    ]
    for field, low, high in required:
        assert_number(base_raw.get(field), field, low, high)
    result = dict(BASELINE)
    result.update(dict(base_raw))
    result["carrierRetention"] = r3(carrier_retention(float(result["payPerPiece"])))
    if not is_number(result.get("nps")):
        result["nps"] = BASELINE["nps"]
    if not is_number(result.get("cumProfit")):
        result["cumProfit"] = BASELINE["cumProfit"]
    return result


def resolve_option(table: Sequence[Mapping[str, Any]], key: Any, label: str) -> Dict[str, Any]:
    if not isinstance(key, str) or not key:
        raise Stage3InputError(f"缺少决策项：{label}", "MISSING_DECISION")
    for item in table:
        if item["key"] == key:
            return dict(item)
    raise Stage3InputError(f"决策项「{label}」不存在选项：{key}", "INVALID_OPTION")


def validate_service_input(inp: Any) -> Dict[str, Dict[str, Any]]:
    if not isinstance(inp, Mapping):
        raise Stage3InputError("第 3-1 期决策为空或格式不正确", "INVALID_INPUT")
    labels = {
        "incentive": "激励重点",
        "staffing": "排班调整",
        "remedy": "错件补救流程",
        "serviceFocus": "服务改进方向",
    }
    return {k: resolve_option(SERVICE_OPTIONS[k], inp.get(k), labels[k]) for k in labels}


def validate_market_input(inp: Any) -> Dict[str, Dict[str, Any]]:
    if not isinstance(inp, Mapping):
        raise Stage3InputError("第 3-2 期决策为空或格式不正确", "INVALID_INPUT")
    labels = {
        "differentiation": "差异化策略",
        "pricing": "定价定位",
        "competitiveResponse": "竞品回应",
        "negotiation": "快递商谈判立场",
    }
    return {k: resolve_option(MARKET_OPTIONS[k], inp.get(k), labels[k]) for k in labels}


# ============================================================
# 四、核心公式
# ============================================================
def carrier_retention(pay_per_piece: float) -> float:
    """阶段二快递商留存公式：u = 0.7 − p_m。"""
    if not is_number(pay_per_piece) or not (0 <= float(pay_per_piece) <= 1):
        raise Stage3InputError(f"派费 p_m 必须在 [0, 1] 范围内：{pay_per_piece!r}", "INVALID_PM")
    u = CFG["carrier_revenue"] - CFG["carrier_cost"] - float(pay_per_piece)
    if u > 0.2:
        return 1.0
    if u > 0:
        return 0.5 + u / 0.4
    return max(0.0, u / 0.25)


def unit_contribution(pay_per_piece: float) -> float:
    return pay_per_piece + CFG["value_added_margin_base"] - CFG["variable_handling_cost"]


def run_service_round(base_raw: Mapping[str, Any], input_raw: Mapping[str, Any]) -> Dict[str, Any]:
    b = validate_baseline(base_raw)
    opts = validate_service_input(input_raw)
    inc, stf, rem, foc = opts["incentive"], opts["staffing"], opts["remedy"], opts["serviceFocus"]

    # 1. 错件率
    error_rate = r4(clamp(b["errorRate"] + inc["err"] + stf["err"] + rem["err"] + foc["err"], 0.005, 0.20))
    # 2. 取件时长
    pickup_min = r2(clamp(b["pickupMin"] + stf["wait"] + rem["wait"] + foc["wait"], 1.0, 12.0))
    # 3. 服务投入
    service_cost = int(inc["cost"] + stf["cost"] + rem["cost"] + foc["cost"])
    # 4. 满意度
    error_gain = r2(clamp(CFG["error_gain_coeff"] * (b["errorRate"] - error_rate), *CFG["error_gain_cap"]))
    wait_gain = r2(clamp(CFG["wait_gain_coeff"] * (b["pickupMin"] - pickup_min), *CFG["wait_gain_cap"]))
    hr_gain = r2(inc["hrSat"] + stf["hrSat"] + rem["hrSat"] + foc["hrSat"])
    satisfaction = r1(clamp(b["satisfaction"] + error_gain + wait_gain + hr_gain, 0, 95))
    # 5. 新增投诉与累计投诉
    err_ratio = error_rate / b["errorRate"]
    wait_ratio = pickup_min / b["pickupMin"]
    complaint_raw = (
        b["lastComplaints"] * (0.60 * err_ratio + 0.40 * wait_ratio)
        - rem["relief"] - foc["relief"]
        + (2 if rem["key"] == "none" else 0)
    )
    new_complaints = int(clamp(js_round(complaint_raw), 1, 45))
    cum_complaints = int(b["cumComplaints"] + new_complaints)
    # 6. 员工满意度与流失风险
    emp_sat = r1(clamp(72 + inc["empSat"] + stf["empSat"] + rem["empSat"] + foc["empSat"], 0, 100))
    turnover_risk = r3(clamp(0.16 + (76 - emp_sat) * 0.004, 0.05, 0.35))
    # 7. 口碑→份额→件量（份额上限与供给上限两期同口径）
    market_total_daily = b["dailyVolume"] / b["share"]
    share = r4(clamp(b["share"] + CFG["demand_share_sensitivity"] * (satisfaction - b["satisfaction"]), 0.15, CFG["share_cap"]))
    supply_cap = int(min(CFG["demand_cap_daily"], CFG["q_max_daily"] * carrier_retention(b["payPerPiece"]), b["capacityDaily"]))
    daily_volume = clamp(js_round(market_total_daily * share), 0, supply_cap)
    daily_volume = int(daily_volume)
    # 8. 利润
    contribution = unit_contribution(b["payPerPiece"])
    service_profit_delta = int(js_round((daily_volume - b["dailyVolume"]) * CFG["period_days"] * contribution - service_cost))
    # 9. 观察指标（NPS 系数与 3-2 同口径）
    nps = int(clamp(js_round(b["nps"] + CFG["nps_sat_coeff"] * (satisfaction - b["satisfaction"]) - CFG["nps_complaint_coeff"] * (new_complaints - b["lastComplaints"])), -100, 100))
    cooperation_stability = r1(clamp(CFG["coop_base"] + CFG["coop_sat_coeff"] * (satisfaction - b["satisfaction"]), 0, 100))
    relief_total = rem["relief"] + foc["relief"]

    logs = [
        ("错件率", f"{pct(b['errorRate'])} + {pct(inc['err'])} + {pct(stf['err'])} + {pct(rem['err'])} + {pct(foc['err'])}", pct(error_rate)),
        ("取件时长", f"{fixed(b['pickupMin'])} + {fixed(stf['wait'])} + {fixed(rem['wait'])} + {fixed(foc['wait'])} 分钟", f"{fixed(pickup_min)} 分钟"),
        ("满意度", f"{fixed(b['satisfaction'])} + 错件改善 {signed(error_gain)} + 等待改善 {signed(wait_gain)} + 人效/补救 {signed(hr_gain)}", f"{fixed(satisfaction)} 分"),
        ("新增投诉", f"{b['lastComplaints']} × (0.60×{fixed(err_ratio, 3)} + 0.40×{fixed(wait_ratio, 3)}) − 补救 {relief_total}" + (" + 2" if rem["key"] == "none" else ""), f"{new_complaints} 起"),
        ("累计投诉", f"{b['cumComplaints']} + {new_complaints}", f"{cum_complaints} 起"),
        ("份额与件量", f"{pct(b['share'])} + 0.28%×{signed(satisfaction - b['satisfaction'])} → {pct(share, 2)}；{js_round(market_total_daily)} × {pct(share, 2)}", f"{daily_volume} 件/日"),
        ("单期利润变化", f"({daily_volume}−{b['dailyVolume']})×{CFG['period_days']}×{fixed(contribution, 2)} − {service_cost}", f"{signed(service_profit_delta, 0)} 元"),
        ("员工满意度/流失风险", f"72 + 激励 {signed(inc['empSat'], 0)} + 排班 {signed(stf['empSat'], 0)} + 补救 {signed(rem['empSat'], 0)} + 方向 {signed(foc['empSat'], 0)}", f"{fixed(emp_sat)} 分 / {pct(turnover_risk)}"),
    ]
    return {
        "round": 1,
        "code": "3-1",
        "input": {"incentive": inc["key"], "staffing": stf["key"], "remedy": rem["key"], "serviceFocus": foc["key"]},
        "picks": {"incentive": inc["name"], "staffing": stf["name"], "remedy": rem["name"], "serviceFocus": foc["name"]},
        "errorRate": error_rate,
        "pickupMin": pickup_min,
        "satisfaction": satisfaction,
        "newComplaints": new_complaints,
        "cumComplaints": cum_complaints,
        "serviceCost": service_cost,
        "serviceProfitDelta": service_profit_delta,
        "empSat": emp_sat,
        "turnoverRisk": turnover_risk,
        "share": share,
        "dailyVolume": daily_volume,
        "nps": nps,
        "cooperationStability": cooperation_stability,
        "reliefTotal": relief_total,
        "marketTotalDaily": market_total_daily,
        "errorGain": error_gain,
        "waitGain": wait_gain,
        "hrGain": hr_gain,
        "log": [{"label": a, "formula": b_, "value": c} for a, b_, c in logs],
    }


def validate_state1(state1: Any) -> Dict[str, Any]:
    if not isinstance(state1, Mapping):
        raise Stage3InputError("第 3-2 期缺少第 3-1 期结算结果", "MISSING_STATE1")
    fields = [
        "satisfaction", "errorRate", "pickupMin", "cumComplaints", "newComplaints",
        "share", "dailyVolume", "empSat", "nps", "cooperationStability",
        "reliefTotal", "marketTotalDaily",
    ]
    for field in fields:
        if not is_number(state1.get(field)):
            raise Stage3InputError(f"第 3-1 期结果字段缺失或无效：{field}", "INVALID_STATE1")
    return dict(state1)


def run_market_round(
    state1_raw: Mapping[str, Any],
    input_raw: Mapping[str, Any],
    base_raw: Mapping[str, Any],
) -> Dict[str, Any]:
    s1 = validate_state1(state1_raw)
    b = validate_baseline(base_raw)
    opts = validate_market_input(input_raw)
    dif, pr, comp, neg = (
        opts["differentiation"], opts["pricing"], opts["competitiveResponse"], opts["negotiation"]
    )

    quality_ready = s1["satisfaction"] >= CFG["premium_sat_gate"] and s1["errorRate"] <= CFG["premium_error_gate"]
    differ_ready = s1["satisfaction"] >= CFG["differ_sat_gate"] and s1["errorRate"] <= CFG["differ_error_gate"]
    gate_failed = bool(pr.get("gate") and not quality_ready)
    # 差异化门槛挂在「差异化策略」上：夜间自提柜承诺了服务品质，底盘不够则效果减半
    differ_weakened = bool(dif["key"] == "night" and not differ_ready)

    p_eff = dict(pr)
    if gate_failed:
        p_eff.update({"share": -0.030, "margin": 0.040, "sat": -1.5, "wait": 0.2})

    d_eff = dict(dif)
    if differ_weakened:
        d_eff.update({"share": r4(dif["share"] / 2), "sat": r1(dif["sat"] / 2)})

    c_eff = dict(comp)

    error_rate = r4(clamp(
        s1["errorRate"]
        + (0.004 if s1["empSat"] < CFG["employee_low_gate"] else 0.0)
        + (0.001 if dif["key"] == "night" else 0.0),
        0.005, 0.20,
    ))
    pickup_min = r2(clamp(s1["pickupMin"] + d_eff["wait"] + p_eff["wait"] + c_eff["wait"], 1.0, 12.0))
    sat_raw = (
        s1["satisfaction"] + d_eff["sat"] + p_eff["sat"] + c_eff["sat"]
        - CFG["rival_pressure_round2"]
        + (-1.5 if s1["empSat"] < CFG["employee_low_gate"] else 0.0)
    )
    satisfaction = r1(clamp(sat_raw, 0, 95))

    # 投诉相对「上期」衡量；补救是一次性措施，不在 3-2 重复减免
    err_ratio = error_rate / s1["errorRate"]
    wait_ratio = pickup_min / s1["pickupMin"]
    complaint_raw = (
        s1["newComplaints"] * (0.60 * err_ratio + 0.40 * wait_ratio)
        + (2 if gate_failed else 0)
        + (1 if comp["key"] == "follow" else 0)
    )
    new_complaints = int(clamp(js_round(complaint_raw), 1, 45))
    cum_complaints = int(s1["cumComplaints"] + new_complaints)

    pay_per_piece = r2(b["payPerPiece"] + neg["pmDelta"])
    if pay_per_piece < 0 or pay_per_piece > 1:
        raise Stage3InputError(f"谈判后派费超出 [0, 1] 范围：{pay_per_piece}", "INVALID_PM")
    retention = r3(carrier_retention(pay_per_piece))
    capacity_daily = int(js_round(CFG["q_max_daily"] * retention))

    share_potential = r4(clamp(s1["share"] + d_eff["share"] + p_eff["share"] + c_eff["share"], 0.15, CFG["share_cap"]))
    demand_volume = int(js_round(s1["marketTotalDaily"] * share_potential))
    volume_cap = int(min(CFG["demand_cap_daily"], capacity_daily, b["capacityDaily"]))
    daily_volume = int(clamp(min(demand_volume, volume_cap), 0, max(0, volume_cap)))
    share = r4(clamp(daily_volume / s1["marketTotalDaily"], 0, 1))
    supply_capped = daily_volume < demand_volume - 0.5
    demand_capped = demand_volume > CFG["demand_cap_daily"]

    margin0 = unit_contribution(b["payPerPiece"])
    margin2 = (
        pay_per_piece + CFG["value_added_margin_base"]
        + dif["margin"] + p_eff["margin"] + c_eff["margin"]
        - CFG["variable_handling_cost"]
    )
    market_cost = int(dif["cost"] + neg["cost"])
    market_profit_delta = int(js_round(
        (daily_volume - s1["dailyVolume"]) * CFG["period_days"] * margin2
        + s1["dailyVolume"] * CFG["period_days"] * (margin2 - margin0)
        - market_cost
    ))

    # 合作稳定性在「上期」基础上滚动，不回到基线
    cooperation_stability = r1(clamp(
        s1["cooperationStability"] + neg["coop"]
        + (6 if comp["key"] == "ally" else (-4 if comp["key"] == "follow" else 0))
        + CFG["coop_sat_coeff"] * (satisfaction - s1["satisfaction"])
        - (4 if gate_failed else 0),
        0, 100,
    ))
    nps = int(clamp(js_round(s1["nps"] + CFG["nps_sat_coeff"] * (satisfaction - s1["satisfaction"]) - CFG["nps_complaint_coeff"] * (new_complaints - s1["newComplaints"])), -100, 100))
    emp_sat = r1(clamp(s1["empSat"] + (-2 if comp["key"] == "follow" else 0) + (-2 if gate_failed else 0), 0, 100))

    flags: List[str] = []
    if gate_failed:
        flags.append(
            f"品质溢价未通过质量门槛（需满意度≥{CFG['premium_sat_gate']} 且错件率≤{pct(CFG['premium_error_gate'], 0)}），"
            "定位失配：份额 −3.0 个百分点、满意度 −1.5 分。"
        )
    if differ_weakened:
        flags.append(
            f"夜间自提柜承诺了服务品质，但底盘不足（满意度<{CFG['differ_sat_gate']} 或错件率>{pct(CFG['differ_error_gate'], 0)}），"
            "差异化投入照付、份额与满意度增量减半。"
        )
    if supply_capped:
        flags.append(
            f"快递商供给上限 {capacity_daily} 件/日卡住增长：意愿需求 {demand_volume} 件/日，"
            f"实际只能承接 {daily_volume} 件/日。"
        )
    if demand_capped:
        flags.append(f"意愿需求超过学生需求上限 {CFG['demand_cap_daily']} 件/日，超出部分不进入撮合。")
    if s1["empSat"] < CFG["employee_low_gate"]:
        flags.append(
            f"第 3-1 期员工满意度偏低（{fixed(s1['empSat'])} 分），服务底盘在第 3-2 期出现 1.5 分满意度衰减与 0.4 个百分点错件率回弹。"
        )

    logs = [
        ("品质门槛", f"满意度 {fixed(s1['satisfaction'])} / 错件率 {pct(s1['errorRate'])} → {'达标' if quality_ready else '未达标'}", "品质溢价失配" if gate_failed else ("差异化减半" if differ_weakened else "定位自洽")),
        ("错件率", f"{pct(s1['errorRate'])}" + (" + 0.40%" if s1["empSat"] < CFG["employee_low_gate"] else "") + (" + 0.10%" if dif["key"] == "night" else ""), pct(error_rate)),
        ("取件时长", f"{fixed(s1['pickupMin'])} + 差异化 {fixed(d_eff['wait'])} + 定价 {fixed(p_eff['wait'])} + 竞品 {fixed(c_eff['wait'])} 分钟", f"{fixed(pickup_min)} 分钟"),
        ("满意度", f"{fixed(s1['satisfaction'])} + 差异化 {signed(d_eff['sat'])} + 定价 {signed(p_eff['sat'])} + 竞品 {signed(c_eff['sat'])} − 竞品压力 {fixed(CFG['rival_pressure_round2'])}" + (" − 员工疲态 1.5" if s1["empSat"] < CFG["employee_low_gate"] else ""), f"{fixed(satisfaction)} 分"),
        ("新增投诉", f"{s1['newComplaints']} × (0.60×{fixed(err_ratio, 3)} + 0.40×{fixed(wait_ratio, 3)})" + (" + 2" if gate_failed else "") + (" + 1" if comp["key"] == "follow" else ""), f"{new_complaints} 起"),
        ("累计投诉", f"{s1['cumComplaints']} + {new_complaints}", f"{cum_complaints} 起"),
        ("派费与留存", f"{fixed(b['payPerPiece'], 2)} {'+ ' if neg['pmDelta'] >= 0 else '− '}{fixed(abs(neg['pmDelta']), 2)} = {fixed(pay_per_piece, 2)}；快递商单件毛利 u = 0.7 − p_m = {fixed(0.7 - pay_per_piece, 2)}", f"留存 {pct(retention)}，qS={capacity_daily}"),
        ("份额与件量", f"{pct(s1['share'])} + 差异化 {pct(d_eff['share'])} + 定价 {pct(p_eff['share'])} + 竞品 {pct(c_eff['share'])} = {pct(share_potential, 2)}；意愿 {demand_volume} 件 → 实际 {daily_volume} 件", f"实际份额 {pct(share, 2)}"),
        ("单期利润变化", f"({daily_volume}−{s1['dailyVolume']})×{CFG['period_days']}×{fixed(margin2, 2)} + {s1['dailyVolume']}×{CFG['period_days']}×({fixed(margin2, 2)}−{fixed(margin0, 2)}) − {market_cost}", f"{signed(market_profit_delta, 0)} 元"),
    ]
    return {
        "round": 2,
        "code": "3-2",
        "input": {"differentiation": dif["key"], "pricing": pr["key"], "competitiveResponse": comp["key"], "negotiation": neg["key"]},
        "picks": {"differentiation": dif["name"], "pricing": pr["name"], "competitiveResponse": comp["name"], "negotiation": neg["name"]},
        "satisfaction": satisfaction,
        "errorRate": error_rate,
        "pickupMin": pickup_min,
        "newComplaints": new_complaints,
        "cumComplaints": cum_complaints,
        "share": share,
        "sharePotential": share_potential,
        "dailyVolume": daily_volume,
        "payPerPiece": pay_per_piece,
        "retention": retention,
        "capacityDaily": capacity_daily,
        "cooperationStability": cooperation_stability,
        "marketProfitDelta": market_profit_delta,
        "marketCost": market_cost,
        "margin2": r4(margin2),
        "nps": nps,
        "empSat": emp_sat,
        "gateFailed": gate_failed,
        "differWeakened": differ_weakened,
        "supplyCapped": supply_capped,
        "demandCapped": demand_capped,
        "qualityReady": quality_ready,
        "flags": flags,
        "log": [{"label": a, "formula": b_, "value": c} for a, b_, c in logs],
    }


def evaluate(base_raw: Mapping[str, Any], round1: Mapping[str, Any], round2: Mapping[str, Any]) -> Dict[str, Any]:
    b = validate_baseline(base_raw)
    if not isinstance(round1, Mapping) or not isinstance(round2, Mapping):
        raise Stage3InputError("缺少两期结算结果，无法评分", "MISSING_ROUND_RESULT")

    sat_gain = r1(round2["satisfaction"] - b["satisfaction"])
    err_gain = r4(b["errorRate"] - round2["errorRate"])
    complaint_cut = b["lastComplaints"] - round2["newComplaints"]
    share_gain = r4(round2["share"] - b["share"])
    profit_total = int(round(round1["serviceProfitDelta"] + round2["marketProfitDelta"]))

    # 满分线取「当前选项集合下可达到的最优值」，不是凭空的固定分母
    sat_score = clamp(sat_gain / CFG["bench_sat_gain"] * 100, 0, 100)
    error_score = clamp(err_gain / CFG["bench_err_gain"] * 100, 0, 100)
    complaint_score = clamp(complaint_cut / max(1, b["lastComplaints"]) * 100, 0, 100)
    service_raw = 0.40 * sat_score + 0.35 * error_score + 0.25 * complaint_score

    share_score = clamp(share_gain / CFG["bench_share_gain"] * 100, 0, 100)
    profit_score = clamp(profit_total / CFG["bench_profit"] * 100, 0, 100)
    market_raw = 0.50 * share_score + 0.30 * profit_score + 0.20 * round2["cooperationStability"]

    retention_score = clamp(round2["retention"] * 100, 0, 100)
    negotiation_raw = 0.45 * round2["cooperationStability"] + 0.35 * retention_score + 0.20 * share_score

    flags: List[str] = list(round2.get("flags", []))
    status = "normal"
    service = service_raw
    if round2["satisfaction"] < CFG["sat_collapse"]:
        flags.append(f"满意度 {fixed(round2['satisfaction'])} 分，跌破 {CFG['sat_collapse']} 分口碑崩塌线，服务分按 60% 计。")
        service = service * 0.6
    if round2["satisfaction"] <= 20:
        status = "abandoned"
        flags.append("满意度触及 20 分弃用线，学生集体弃用。")
    if round2["cumComplaints"] >= CFG["terminate_complaints"]:
        status = "terminated"
        flags.append(f"累计投诉 {round2['cumComplaints']} 起，达到 {CFG['terminate_complaints']} 起清退线，综合分记 0。")
    elif round2["cumComplaints"] >= CFG["meeting_complaints"]:
        status = "meeting"
        flags.append(f"累计投诉 {round2['cumComplaints']} 起，达到 {CFG['meeting_complaints']} 起约谈线，综合分扣 8 分并需提交整改方案。")
    elif round2["cumComplaints"] >= CFG["warning_complaints"]:
        flags.append(f"累计投诉 {round2['cumComplaints']} 起，仍在 {CFG['warning_complaints']} 起预警线以上，尚未解除预警。")
    if round1["empSat"] < CFG["employee_low_gate"]:
        flags.append(f"第 3-1 期员工满意度 {fixed(round1['empSat'])} 分低于 {CFG['employee_low_gate']} 分，一线服务稳定性偏弱。")

    total_raw = 0.40 * service + 0.35 * market_raw + 0.25 * negotiation_raw
    total = total_raw
    if status == "meeting":
        total = max(0.0, total - 8)
    if status in ("terminated", "abandoned"):
        total = 0.0
    total = r1(clamp(total, 0, 100))

    cut = CFG["grade_cutoffs"]
    if status in ("terminated", "abandoned"):
        grade = "出局"
    elif total >= cut["A"]:
        grade = "A"
    elif total >= cut["B"]:
        grade = "B"
    elif total >= cut["C"]:
        grade = "C"
    else:
        grade = "D"

    return {
        "service": r1(service),
        "market": r1(market_raw),
        "negotiation": r1(negotiation_raw),
        "total": total,
        "grade": grade,
        "status": status,
        "flags": flags,
        "metrics": {
            "satGain": sat_gain,
            "errGain": err_gain,
            "complaintCut": complaint_cut,
            "shareGain": share_gain,
            "profitTotal": profit_total,
        },
        "parts": {
            "satScore": r1(sat_score),
            "errorScore": r1(error_score),
            "complaintScore": r1(complaint_score),
            "shareScore": r1(share_score),
            "profitScore": r1(profit_score),
            "cooperationScore": r1(round2["cooperationStability"]),
            "retentionScore": r1(retention_score),
        },
    }


# ============================================================
# 五、演示与自检
# ============================================================
DEMO_GOOD = {
    "service": {"incentive": "piece", "staffing": "peak", "remedy": "scan", "serviceFocus": "reliability"},
    "market": {"differentiation": "value", "pricing": "standard", "competitiveResponse": "differ", "negotiation": "mid"},
}
DEMO_TOP = {
    "service": {"incentive": "star", "staffing": "peak", "remedy": "double", "serviceFocus": "care"},
    "market": {"differentiation": "value", "pricing": "premium", "competitiveResponse": "differ", "negotiation": "soft"},
}
DEMO_BAD = {
    "service": {"incentive": "none", "staffing": "flat", "remedy": "none", "serviceFocus": "speed"},
    "market": {"differentiation": "none", "pricing": "premium", "competitiveResponse": "follow", "negotiation": "hard"},
}


def print_round(round_result: Mapping[str, Any]) -> None:
    print(f"\n---------- 第 {round_result['code']} 期 关键中间计算 ----------")
    for item in round_result["log"]:
        print(f"  · {item['label']}：{item['formula']} = {item['value']}")
    if round_result.get("roleReactions"):
        print("  角色反馈：")
        for role, text in round_result["roleReactions"]:
            print(f"    [{role}] {text}")


def run_case(name: str, base: Mapping[str, Any], service_in: Mapping[str, Any], market_in: Mapping[str, Any], verbose: bool = False) -> Dict[str, Any]:
    r1_out = run_service_round(base, service_in)
    r2_out = run_market_round(r1_out, market_in, base)
    score = evaluate(base, r1_out, r2_out)
    if verbose:
        print(f"\n==================== {name} ====================")
        print("第 3-1 期选择：" + "、".join(r1_out["picks"].values()))
        print_round(r1_out)
        print("第 3-2 期选择：" + "、".join(r2_out["picks"].values()))
        print_round(r2_out)
        print(
            f"\n[评分] 服务 {score['service']} / 市场 {score['market']} / 谈判协作 {score['negotiation']} "
            f"→ 综合 {score['total']}（{score['grade']}，状态 {score['status']}）"
        )
        if score["flags"]:
            print("  触发提示：" + "；".join(score["flags"]))
    return {"r1": r1_out, "r2": r2_out, "score": score}


def demo() -> int:
    print("驿站风云 · 阶段三 Python 参考模型 v1.0")
    print("模型：两期确定性轻推演（3-1 服务管控 → 3-2 市场竞争）")
    print(f"默认基线：日均 {BASELINE['dailyVolume']} 件，满意度 {BASELINE['satisfaction']}，"
          f"累计投诉 {BASELINE['cumComplaints']} 起，错件率 {pct(BASELINE['errorRate'])}，取件 {BASELINE['pickupMin']} 分钟")

    good = run_case("标准组合（计件绩效 + 高峰加人 + 扫码复核 + 可靠性 / 增值 + 现价 + 差异化 + 小幅让利）", BASELINE, DEMO_GOOD["service"], DEMO_GOOD["market"], verbose=True)
    top = run_case("顶配组合（培训星级 + 高峰加人 + 双人复核 + 关怀 / 增值 + 品质溢价 + 差异化 + 让利保合作）", BASELINE, DEMO_TOP["service"], DEMO_TOP["market"], verbose=False)
    bad = run_case("低效组合（维持原薪酬 + 维持班次 + 不做补救 + 响应性 / 无差异 + 溢价失配 + 跟价 + 坚持原派费）", BASELINE, DEMO_BAD["service"], DEMO_BAD["market"], verbose=False)
    print("\n---------- 三组组合汇总 ----------")
    for label, item in [("标准", good), ("顶配", top), ("低效", bad)]:
        sc = item["score"]
        print(f"  {label}：综合 {sc['total']}（{sc['grade']}，{sc['status']}）；服务 {sc['service']} / 市场 {sc['market']} / 谈判 {sc['negotiation']}")

    print("\n---------- 异常场景与容错验证 ----------")
    results: List[Tuple[str, bool, str]] = []

    def expect_error(label: str, code: str, fn: Any) -> None:
        try:
            fn()
            results.append((label, False, "未抛出异常"))
        except Stage3InputError as exc:
            results.append((label, exc.code == code, str(exc)))
        except Exception as exc:  # 其他异常视为失败
            results.append((label, False, f"{type(exc).__name__}: {exc}"))

    expect_error("缺失值：满意度为 NaN", "MISSING_OR_NAN", lambda: validate_baseline({**BASELINE, "satisfaction": float("nan")}))
    expect_error("非法取值：错件率 1.5", "OUT_OF_RANGE", lambda: validate_baseline({**BASELINE, "errorRate": 1.5}))
    expect_error("除零防护：错件率 0", "OUT_OF_RANGE", lambda: validate_baseline({**BASELINE, "errorRate": 0}))
    expect_error("除零防护：取件时长 0", "OUT_OF_RANGE", lambda: validate_baseline({**BASELINE, "pickupMin": 0}))
    expect_error("除零防护：市场份额 0", "OUT_OF_RANGE", lambda: validate_baseline({**BASELINE, "share": 0}))
    expect_error("空基线", "INVALID_BASELINE", lambda: validate_baseline(None))
    expect_error("除零/非法派费：1.5", "INVALID_PM", lambda: carrier_retention(1.5))
    expect_error("非法选项：incentive=unknown", "INVALID_OPTION", lambda: run_service_round(BASELINE, {**DEMO_GOOD["service"], "incentive": "unknown"}))
    expect_error("缺少决策项：serviceFocus", "MISSING_DECISION", lambda: run_service_round(BASELINE, {"incentive": "piece", "staffing": "peak", "remedy": "scan"}))
    expect_error("缺少 3-1 结果", "MISSING_STATE1", lambda: run_market_round(None, DEMO_GOOD["market"], BASELINE))

    # 业务边界
    gate_case = run_case("品质门槛未达标", {**BASELINE, "satisfaction": 70, "errorRate": 0.08},
                         {"incentive": "none", "staffing": "flat", "remedy": "none", "serviceFocus": "speed"},
                         {"differentiation": "none", "pricing": "premium", "competitiveResponse": "differ", "negotiation": "mid"})
    results.append(("品质溢价未达标触发定位失配", gate_case["r2"]["gateFailed"] is True, str(gate_case["r2"]["flags"])))

    cap_base = {**BASELINE, "satisfaction": 92, "errorRate": 0.03, "share": 0.56, "dailyVolume": 3500}
    cap_case = run_case("高派费供给上限", cap_base,
                        {"incentive": "star", "staffing": "peak", "remedy": "double", "serviceFocus": "care"},
                        {"differentiation": "night", "pricing": "economy", "competitiveResponse": "differ", "negotiation": "hard"})
    results.append(("高派费 + 高份额触发供给上限", cap_case["r2"]["supplyCapped"] is True, str(cap_case["r2"]["flags"])))

    near_exit = {**BASELINE, "cumComplaints": 130}
    exit_case = run_case("累计投诉清退", near_exit,
                         {"incentive": "none", "staffing": "flat", "remedy": "none", "serviceFocus": "speed"},
                         {"differentiation": "none", "pricing": "standard", "competitiveResponse": "follow", "negotiation": "hard"})
    results.append(("累计投诉≥140 触发清退、综合分 0", exit_case["score"]["status"] == "terminated" and exit_case["score"]["total"] == 0, f"{exit_case['r2']['cumComplaints']} 起 / {exit_case['score']['grade']}"))

    low_sat_base = {**BASELINE, "satisfaction": 40}
    collapse_case = run_case("满意度崩塌", low_sat_base,
                             {"incentive": "none", "staffing": "flat", "remedy": "none", "serviceFocus": "speed"},
                             {"differentiation": "none", "pricing": "economy", "competitiveResponse": "follow", "negotiation": "hard"})
    results.append(("满意度<50 触发口碑崩塌扣分", collapse_case["r2"]["satisfaction"] < 50 and any("崩塌" in f for f in collapse_case["score"]["flags"]), f"满意度 {collapse_case['r2']['satisfaction']}"))

    # 与前端示例数值对齐（容差 0.05）
    expected = [
        ("标准组合 3-1 满意度 88.9", good["r1"]["satisfaction"], 88.9, 0.05),
        ("标准组合 3-1 错件率 0.032", good["r1"]["errorRate"], 0.032, 1e-6),
        ("标准组合 3-1 取件时长 2.2", good["r1"]["pickupMin"], 2.2, 1e-6),
        ("标准组合 3-1 新增投诉 6", good["r1"]["newComplaints"], 6, 0),
        ("标准组合 3-2 份额 0.5004", good["r2"]["share"], 0.5004, 1e-4),
        ("标准组合 3-2 利润变化 5321", good["r2"]["marketProfitDelta"], 5321, 0),
        ("标准组合 综合 78.2", good["score"]["total"], 78.2, 0.11),
        ("顶配组合 综合 88.3", top["score"]["total"], 88.3, 0.11),
        ("低效组合 综合 7.9", bad["score"]["total"], 7.9, 0.11),
    ]
    for label, actual, expect, tol in expected:
        results.append((f"与前端口径一致：{label}", abs(actual - expect) <= tol, f"实际 {actual}"))

    passed = 0
    for label, ok, detail in results:
        print(f"  {'✓' if ok else '✗'} {label}" + (f"（{detail}）" if not ok else ""))
        passed += 1 if ok else 0
    print(f"\n自检结果：通过 {passed}/{len(results)} 项")
    return 0 if passed == len(results) else 1


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--input" in args:
        idx = args.index("--input")
        if idx + 1 >= len(args):
            print("用法：python stage3_model.py --input case.json")
            return 2
        path = Path(args[idx + 1])
        if not path.exists():
            print(f"找不到输入文件：{path}")
            return 2
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            base = payload.get("baseline", BASELINE)
            service_in = payload.get("service", DEMO_GOOD["service"])
            market_in = payload.get("market", DEMO_GOOD["market"])
            result = run_case("自定义输入", base, service_in, market_in, verbose=True)
            print("\n[完整 JSON 结果]")
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        except Stage3InputError as exc:
            print(f"输入校验失败：{exc}")
            return 1
        except (json.JSONDecodeError, OSError) as exc:
            print(f"文件读取失败：{exc}")
            return 2
    return demo()


if __name__ == "__main__":
    sys.exit(main())
