# -*- coding: utf-8 -*-
"""角色反馈生成：员工、学生、快递商、竞品与 AI 教练的反馈语句。

与 Web 版 buildServiceRoles / buildMarketRoles 同口径，每条反馈都引用
具体指标或决策后果，方便学生在复盘中直接引用角色原话。
"""
from __future__ import annotations

from typing import Any, Dict, List, Mapping


def _fixed(value: float, digits: int = 1) -> str:
    return f"{float(value):.{digits}f}"


def _pct(value: float, digits: int = 1) -> str:
    return f"{float(value) * 100:.{digits}f}%"


def _signed(value: float, digits: int = 1) -> str:
    return f"{float(value):+.{digits}f}"


def build_service_roles(b: Mapping[str, Any], opts: Mapping[str, Mapping[str, Any]], r: Mapping[str, Any]) -> List[Dict[str, str]]:
    inc, stf, rem, foc = opts["incentive"], opts["staffing"], opts["remedy"], opts["serviceFocus"]

    if inc["key"] == "star":
        emp_line = "星级评定让我们知道往哪儿努力，培训也终于像“投资”而不是“检查”。"
        if stf["key"] == "flex":
            emp_line += "但弹性排班让兼职顶高峰，我们还是有点累。"
    elif inc["key"] == "piece":
        emp_line = "多劳多得看得见，可错件扣罚太重时，大家会挑件、不敢接难件。"
    else:
        emp_line = "还是老样子，干多干少一个样；错件一出就扣钱，谁还愿意多走两步？"

    if r["satisfaction"] >= 86 and r["pickupMin"] <= 2.5:
        student_line = "取件明显快了，错件也少了，这回愿意把驿站点推荐给室友。"
    elif r["satisfaction"] >= b["satisfaction"]:
        student_line = "比之前好一些，但高峰还是要排一会儿；最怕取件码对不上、白跑一趟。"
    else:
        student_line = "队伍没见短，错件还是发生在我身上；投诉一次要等很久才有回复。"

    carrier_line = (
        f"我们每件收 1.00 元、派送成本 0.30 元，付给你 {_fixed(b['payPerPiece'], 2)} 元派费后，"
        f"单件毛利只剩 {_fixed(0.7 - b['payPerPiece'], 2)} 元（u = 0.70 − p_m），"
        f"这就是我们留存 {_pct(b['carrierRetention'])} 的依据；派费再往上抬，我们就得把件分给别人。"
    )

    sat_gain = r["satisfaction"] - b["satisfaction"]
    cost_per_sat = round(r["serviceCost"] / sat_gain) if sat_gain > 0.05 else None
    coach_line = (
        f"本期错件率 {_pct(b['errorRate'])}→{_pct(r['errorRate'])}，"
        f"取件时长 {_fixed(b['pickupMin'])}→{_fixed(r['pickupMin'])} 分钟，"
        f"满意度 {_fixed(b['satisfaction'])}→{_fixed(r['satisfaction'])} 分，新增投诉 {r['newComplaints']} 起。"
    )
    if cost_per_sat is not None:
        coach_line += f"每提升 1 分满意度约花 {cost_per_sat} 元。"
    else:
        coach_line += "服务投入没有换来满意度提升，先检查是否只加钱没改流程。"
    if inc["key"] == "star":
        coach_line += f"培训与星级评定还带来 {_fixed(r['empSat'])} 分员工满意度，会在第 3-2 期继续起作用。"

    return [
        {"role": "员工代表", "tag": "一线员工", "text": emp_line, "mood": "good" if r["empSat"] >= 76 else ("warn" if r["empSat"] >= 70 else "bad")},
        {"role": "学生代表", "tag": "需求侧", "text": student_line, "mood": "good" if r["satisfaction"] >= b["satisfaction"] else "bad"},
        {"role": "快递商代表", "tag": "上游渠道", "text": carrier_line, "mood": "neutral"},
        {"role": "运营教练", "tag": "AI 教练", "text": coach_line, "mood": "good" if cost_per_sat is not None else "warn"},
    ]


def build_market_roles(b: Mapping[str, Any], s1: Mapping[str, Any], opts: Mapping[str, Mapping[str, Any]], r: Mapping[str, Any]) -> List[Dict[str, str]]:
    dif, pr, comp, neg = opts["differentiation"], opts["pricing"], opts["competitiveResponse"], opts["negotiation"]

    if comp["key"] == "follow":
        rival_line = "你敢降我就敢跟，这条街最后一起没利润；我已经在联系你的快递商谈分流了。"
    elif comp["key"] == "differ":
        if r["differWeakened"]:
            rival_line = "你的服务还不稳，就敢说不跟价？我会用时段优惠把价格敏感的学生先拉走。"
        else:
            rival_line = "你不跟价，我也不会硬拼服务；我会守住价格敏感客群，看谁能把体验做成口碑。"
    else:
        rival_line = "错峰分单可以，但高峰期别把压力推给我们；合作规则要写清楚，不然下期就难谈。"
    if r["gateFailed"]:
        rival_line += " 品质溢价？先把错件率压下来再说。"

    carrier_line = (
        f"谈完派费 {_fixed(r['payPerPiece'], 2)} 元/件（{_signed(neg['pmDelta'], 2)}），"
        f"我们单件毛利 {_fixed(0.7 - r['payPerPiece'], 2)} 元，留存比例 {_pct(r['retention'])}，"
        f"日供给上限约 {r['capacityDaily']} 件。"
    )
    if r["supplyCapped"]:
        carrier_line += " 你们的意愿件量已经超过我们的上限，超出的部分只能分流。"
    else:
        carrier_line += " 目前供给还能覆盖你们的件量。"

    if r["gateFailed"]:
        student_line = "服务和价格对不上：错件还没修好，就先收“品质溢价”，不太值。"
    elif r["satisfaction"] >= 85:
        conv = "夜间自提柜确实方便" if dif["key"] == "night" else ("代寄和包装这些增值服务确实方便" if dif["key"] == "value" else "服务还算稳定")
        student_line = conv + "，价格贵一点也能接受；希望别为了抢量把服务做糙。"
    elif r["satisfaction"] >= b["satisfaction"]:
        student_line = "选择多了，取件体验还可以；但价格和会员规则别太绕。"
    else:
        student_line = "竞争是你们的事，别把成本和排队留给我们；服务没变好，价格也没便宜多少。"

    coach_line = (
        f"第 3-2 期份额 {_pct(s1['share'])}→{_pct(r['share'])}，"
        f"单期利润变化 {_signed(r['marketProfitDelta'], 0)} 元；"
        f"累计投诉 {r['cumComplaints']} 起，合作稳定性 {_fixed(r['cooperationStability'])} 分。"
    )
    if comp["key"] == "follow":
        coach_line += "跟进降价属于用利润换份额，要算清楚每抢 1 个百分点花多少钱。"
    if r["gateFailed"]:
        coach_line += " 品质溢价必须建立在质量底盘上，否则就是 STP 定位失配。"
    if r["supplyCapped"]:
        coach_line += " 派费抬高吃的是快递商的单件毛利（u = 0.70 − p_m），留存一降，供给上限就把件量锁死——这是谈判 BATNA 的代价。"

    return [
        {"role": "竞品负责人", "tag": "竞争对手", "text": rival_line, "mood": "good" if (r["gateFailed"] or r["differWeakened"]) else "warn"},
        {"role": "快递商代表", "tag": "上游渠道", "text": carrier_line, "mood": "good" if r["retention"] >= 0.9 else "warn"},
        {"role": "学生代表", "tag": "需求侧", "text": student_line, "mood": "good" if r["satisfaction"] >= b["satisfaction"] else "bad"},
        {"role": "市场教练", "tag": "AI 教练", "text": coach_line, "mood": "good" if r["marketProfitDelta"] >= 0 else "warn"},
    ]
