# -*- coding: utf-8 -*-
"""
驿站风云 · 课程知识点与终期复盘
1. COURSE_KNOWLEDGE：三门课程的知识点清单（评分前先展示）
2. build_final_review：把 7 期真实经营数据回填到课程理论里，生成详细复盘
"""

from .config import (
    F_PERIOD, WAGE_PER_PERIOD, STAFF_MAP, DEVICE_MAP, AD_MAP, STORAGE_MAP,
    AD_NUISANCE_PER_PIECE, TIME_VALUE_PER_MIN,
    SAT_RECOVERY_BAND_ADD, SAT_RECOVERY_FLOOR, SAT_RECOVERY_BASE,
    SAT_CRASH_THRESHOLD, DISSAT_WORST_WEIGHT, COMPLAINT_BASE,
    WARN_THRESHOLD, MEETING_THRESHOLD, TERMINATE_THRESHOLD, BANKRUPTCY_LOSS_PERIODS,
    SAT_EXIT_THRESHOLD, SAT_EXIT_STREAK,
    DEVICE_DEPRECIATION_YEARS, STORAGE_FEE_BILL_RATIO,
    SUBJ_SAT_WEIGHT, SUBJ_SURVIVE_WEIGHT, SUBJ_COMPLAINT_WEIGHT,
    SUBJ_STABLE_WEIGHT, SUBJ_COMPLAINT_REF, SUBJ_SAT_REF,
    SCORE_PROFIT_WEIGHT, SCORE_SUBJECTIVE_WEIGHT,
    SAT_GATE_FLOOR_SAT, SAT_GATE_FULL_SAT, PROFIT_GATE_MIN_FACTOR, sat_gate_factor, stable_score, SAT_INIT,
    PROFIT_BENCH_REF, EXIT_SCORE_FINAL,
    PROFIT_BENCH_BAND_LOW, PROFIT_BENCH_BAND_HIGH,
)

COURSE_KNOWLEDGE = {
        "微观经济学": [
        "完全垄断市场：校园内独家驿站没有同业竞争者，可以自主定价（结算单价 p_m），需求曲线向下倾斜。",
        "上游参与约束：快递商单件利润 = 1.0 − 0.3 − p_m，报价逼近 0.7 元时上端批量退出，件量塌陷。",
        "需求上限与供给约束：学生日需求封顶 3,500 件，驿站供给 = 4,000 × 快递商留存比例，实际件量取两者较小值。",
        "边际收益与边际成本：每升一档投入，要比较新增成本与它带来的件量、收入增量。",
        "跨期决策（滞后效应）：本期投入的成本当期支付，收益通过下一期口碑才体现。",
        "约束条件下的利润最大化：目标函数是 7 期累计利润，约束是投诉退出线、快递商留存与满意度区间。",
    ],
    "管理学": [
        "管理的四大职能：计划（定目标与预算）、组织（配人与配设备）、领导（对内外利益相关者施加影响）、控制（定标准、测偏差、纠偏）。",
        "决策与有限理性：信息不完全、结果有滞后，管理者只能在“利润—口碑—风险”之间做满意解，而不是最优解。",
        "计划与目标管理（MBO）：7 期目标与满分线就是“目标值”，达标即 100 分，是目标设定、绩效衡量与纠偏的闭环。",
        "组织设计与要素配置：员工档位相当于用工编制与培训，设备档位相当于技术装备；要素与任务不匹配，产出必然下滑，这不是“员工不努力”。",
        "领导与利益相关者管理：学生（服务对象）、快递商（上游合作方）、学校后勤（监管方）三方诉求不同，驿站要在冲突中维持合作。",
        "控制职能：投诉 50/100/140 三线是控制标准，预警—约谈—清退是逐级纠偏；满意度 50/20 分是口碑控制的阈值。",
        "前馈、同期与反馈控制：定价与投入是事前控制，投诉与满意度监测是同期控制，复盘整改是事后控制。",
        "危机管理：满意度跌破 50 进入口碑崩塌，投诉越线触发监管干预，此时止损优先于盈利。",
    ],
    "消费者行为学": [
        "感知风险与先验态度：新接手驿站、学生尚未体验，但受同类快递柜收费传闻影响，初始满意度为 80（偏正面但留有下行空间）。",
        "服务接触与感知质量：取件耗时、错件率、服务态度直接决定满意度的升降。",
        "满意度→行为意愿：满意度的滞后传导，体现为后续期学生的网购与取件意愿变化（需求乘数滞后一期）。",
        "短板（木桶）效应：主观不满由最差环节主导，其余环节只做打折叠加。",
        "不满意→投诉的行为转化：不满累积为投诉事件，触发后勤监管的预警、约谈、退出。",
        "峰终定律与损失厌恶：下跌全额计入，修复只认“改善动作”，且离 70 分基准越远修复越慢，"
        "50 分以下最难——坏体验的记忆权重高于好体验。",
        "参照点依赖与高位递减：满意度越接近 100，同等改善带来的边际提升越小。",
    ],
}


# ---------------------------------------------------------------- 工具函数

def _fmt(v, n=0):
    try:
        return f"{float(v):,.{n}f}"
    except (TypeError, ValueError):
        return "-"


def _recovery_rules_text():
    """按现行 config 生成满意度分段修复口径（维持 / 升一档 / 跨两档）。"""
    adds = {lo: add for lo, _hi, add in SAT_RECOVERY_BAND_ADD}
    low = adds.get(0.0, 0.0)
    mid = adds.get(50.0, 0.0)
    high = adds.get(60.0, 0.0)

    def _seg(a):
        return f"维持中/高档 {0.2 + a:.1f} / 升一档 {0.4 + a:.1f} / 跨两档 {0.6 + a:.1f}（维持低档仍为 0）"

    return (
        f"50 分以下 {_seg(low)}；50–60 分 {_seg(mid)}；60–80 分 {_seg(high)}；"
        f"80 分以上沿这套系数再按 1.0→{SAT_RECOVERY_FLOOR:.1f} 线性递减"
    )


def _band_of(sat):
    """满意度 → 分段标签（与 config 的区间口径一致：50 / 60 / 80 三条分界）。"""
    if sat >= 80.0:
        return "80 以上"
    if sat >= 60.0:
        return "60–80"
    if sat >= 50.0:
        return "50–60"
    return "50 以下"


def _level_counts(seq):
    """档位序列 → “高 × 3、中 × 4”这样的计数短句。"""
    order = ["高", "中", "低"]
    cnt = {k: 0 for k in order}
    for x in seq:
        if x in cnt:
            cnt[x] += 1
    parts = [f"{k} × {v}" for k, v in cnt.items() if v]
    return "、".join(parts) if parts else "-"


def _rev_counts(seq):
    """增收档号序列（0=好/2=差）→ “0档 × 5、2档 × 2”这样的计数短句。"""
    labels = {0: "0档", 1: "1档", 2: "2档"}
    cnt = {0: 0, 1: 0, 2: 0}
    for x in seq:
        if int(x) in cnt:
            cnt[int(x)] += 1
    parts = [f"{labels[k]} × {v}" for k, v in cnt.items() if v]
    return "、".join(parts) if parts else "-"


# ---------------------------------------------------------------- 终期复盘

def build_final_review(state: dict) -> str:
    """基于真实 history 生成课程结合的详细复盘（Markdown 文本）。"""
    history = state.get("history") or []
    if not history:
        return "（暂无经营数据，无法生成复盘）"

    n = len(history)
    total_profit = float(state.get("total_profit", 0.0))
    cum = float(state.get("cum_complaint", 0.0))
    sat_end = float(state.get("sat", 0.0))
    sat_start = SAT_INIT
    terminated = bool(state.get("terminated"))

    # ---------- 明细表 ----------
    rows = []
    for item in history:
        p = item["period"]
        r = item["result"]
        pr = item["params"]
        rows.append(
            f"| {p} | {pr['p_m']:.2f} | {pr['S']} | {pr['H']} | {pr['A']} | {pr['storage']} | "
            f"{_fmt(r.get('Q_period'))} | {_fmt(r.get('profit_period'))} | "
            f"{_fmt(r.get('sat_new'), 1)} | {_fmt(r.get('cum_complaint_new'))} |"
        )
    table = (
        "| 期 | p_m | 员工 | 设备 | 广告 | 保管费 | 月件量 | 月利润 | 满意度 | 累计投诉 |\n"
        "|---|---|---|---|---|---|---|---|---|---|\n" + "\n".join(rows)
    )

    # ---------- 聚合指标 ----------
    profits = [float(i["result"].get("profit_period", 0.0)) for i in history]
    costs = [float(i["result"].get("cost_period", 0.0)) for i in history]
    incomes = [float(i["result"].get("income_period", 0.0)) for i in history]
    qs = [float(i["result"].get("Q_period", 0.0)) for i in history]
    sats = [float(i["result"].get("sat_new", 0.0)) for i in history]
    sat_changes = [float(i["result"].get("sat_change", 0.0)) for i in history]
    assertive = [float(i["result"].get("merchant_survive_ratio", 1.0)) for i in history]
    demand = [float(i["result"].get("demand_factor", 1.0)) for i in history]

    staff_seq = [i["params"]["S"] for i in history]
    device_seq = [i["params"]["H"] for i in history]
    ad_seq = [int(i["params"]["A"]) for i in history]
    stor_seq = [int(i["params"]["storage"]) for i in history]

    staff_cost_total = sum(float(i["result"].get("staff_cost_period", 0.0)) for i in history)
    device_cost_total = sum(float(i["result"].get("device_cost_period", 0.0)) for i in history)
    ad_income_total = sum(float(i["result"].get("ad_income", 0.0)) for i in history)
    storage_income_total = sum(float(i["result"].get("storage_fee_period", 0.0)) for i in history)

    worst_gap = max((sats[i - 1] - sats[i] for i in range(1, len(sats))), default=0.0)
    best_gain = max((sats[i] - sats[i - 1] for i in range(1, len(sats))), default=0.0)
    loss_periods = [i + 1 for i, x in enumerate(profits) if x < 0]
    last_result = history[-1]["result"]
    bankrupt = bool(last_result.get("bankrupt"))
    sat_exit = bool(last_result.get("sat_exit"))
    terminated = bool(last_result.get("game_over")) and not bankrupt and not sat_exit
    avg_cost = sum(costs) / len(costs) if costs else 0.0
    avg_income = sum(incomes) / len(incomes) if incomes else 0.0
    avg_q = sum(qs) / len(qs) if qs else 0.0
    avg_pm = sum(float(i["params"]["p_m"]) for i in history) / len(history)
    avg_survive = sum(assertive) / len(assertive) if assertive else 1.0
    avg_demand = sum(demand) / len(demand) if demand else 1.0

    # 资源结构：刚性盘子（场地+固定工资） vs 计划期内可自主配置的要素投入
    rigid_total = (F_PERIOD + WAGE_PER_PERIOD) * n
    flex_total = staff_cost_total + device_cost_total
    cost_total_all = rigid_total + flex_total
    rigid_share = rigid_total / cost_total_all if cost_total_all else 0.0

    unit_revenue = avg_income / avg_q if avg_q else avg_pm
    unit_cost = avg_cost / avg_q if avg_q else 0.0
    be_q = avg_cost / unit_revenue if unit_revenue else 0.0
    margin_rate = (avg_q - be_q) / avg_q if avg_q else 0.0

    # 满意度分段统计
    band_stat = {}
    for idx, s in enumerate(sats):
        b = _band_of(s)
        band_stat.setdefault(b, {"count": 0, "delta": 0.0})
        band_stat[b]["count"] += 1
        band_stat[b]["delta"] += sat_changes[idx]

    # 木桶：各期最短板环节
    worst_dim = {"员工": 0, "设备": 0, "广告": 0, "保管费": 0}
    for item in history:
        r = item["result"]
        dims = {
            "员工": float(r.get("d_staff", 0.0)),
            "设备": float(r.get("d_device", 0.0)),
            "广告": float(r.get("d_ad", 0.0)),
            "保管费": float(r.get("d_storage", 0.0)),
        }
        worst_dim[max(dims, key=dims.get)] += 1
    worst_name = max(worst_dim, key=worst_dim.get)

    crashed_periods = [i + 1 for i, h in enumerate(history) if h["result"].get("crash")]
    complain_base_total = COMPLAINT_BASE * n
    complain_tier_total = max(0.0, cum - complain_base_total)

    parts = []

    # ---------- 一、总览 ----------
    parts.append("#### 一、经营结果总览")
    parts.append(
        f"- 共经营 **{n} 期**，累计利润 **{_fmt(total_profit)} 元**，亏损期 {len(loss_periods)} 期"
        + (f"（第 {'、'.join(str(x) for x in loss_periods)} 期）" if loss_periods else "") + "；"
        f"期末满意度 **{sat_end:.1f}**（期初 {sat_start:.1f}，累计 {sat_end - sat_start:+.1f}）；"
        f"累计投诉 **{_fmt(cum)} 起**，"
        + ("连续亏损、现金流断裂出局。" if bankrupt else (
            (f"满意度连续 {SAT_EXIT_STREAK} 期 ≤{SAT_EXIT_THRESHOLD:.0f} 分，学生集体弃用、中途出局。"
             if int(last_result.get("sat_low_streak", 0) or 0) >= SAT_EXIT_STREAK else
             f"期末清算：第 {n} 期满意度仅 {sat_end:.1f} 分（≤{SAT_EXIT_THRESHOLD:.0f}），学生集体弃用。") if sat_exit else (
            "已触及投诉退出线、中途出局。" if terminated else "未触及出局线，完整走完。")))
    )
    parts.append(
        f"- 平均单期收入 **{_fmt(avg_income)} 元**、平均单期成本 **{_fmt(avg_cost)} 元**、"
        f"平均单期利润 **{_fmt(total_profit / n)} 元**；平均结算单价 p_m = **{avg_pm:.2f} 元**，"
        f"平均月件量 **{_fmt(avg_q)} 件**，快递商平均留存 **{avg_survive:.0%}**。"
    )
    parts.append("\n" + table + "\n")

    # ---------- 二、参数与课程对照 ----------
    parts.append("#### 二、你的参数设定 ↔ 课程原理对照")
    staff_mode = max(set(staff_seq), key=staff_seq.count) if staff_seq else "中"
    device_mode = max(set(device_seq), key=device_seq.count) if device_seq else "中"
    staff_note = STAFF_MAP.get(staff_mode, STAFF_MAP["中"])
    device_note = DEVICE_MAP.get(device_mode, DEVICE_MAP["中"])
    ad_mode = max(set(ad_seq), key=ad_seq.count) if ad_seq else 0
    stor_mode = max(set(stor_seq), key=stor_seq.count) if stor_seq else 0

    parts.append(
        f"| 参数 | 你 {n} 期的设定 | 对应课程原理 | 它在本局造成了什么 |\n"
        "|---|---|---|---|\n"
        f"| 结算单价 p_m | 均值 {avg_pm:.2f} 元 | 微观：垄断定价权 + 快递商参与约束 | "
        f"留存 {avg_survive:.0%}、月件量 {_fmt(avg_q)} 件 |\n"
        f"| 员工投入 | {_level_counts(staff_seq)} | 管理学：组织设计 / 人员配置与培训 | "
        f"错件率 {staff_note[1]:.0%}、服务 {staff_note[2]:.0f} 分 |\n"
        f"| 设备投入 | {_level_counts(device_seq)} | 管理学：技术装备配置 / 资源分期摊销 | "
        f"取件 {device_note[1]:.1f} 分钟（决定学生时间成本与需求成本 c）|\n"
        f"| 广告 | {_rev_counts(ad_seq)} | "
        f"消费者行为：信息侵入的注意力成本 | 每件 {AD_NUISANCE_PER_PIECE[ad_mode]:.2f} 元感知成本、广告收入合计 {_fmt(ad_income_total)} 元 |\n"
        f"| 保管费 | {_rev_counts(stor_seq)} | "
        f"消费者行为：额外收费的程序不公平感 | 保管收入合计 {_fmt(storage_income_total)} 元"
        f"（按件量 {STORAGE_FEE_BILL_RATIO:.0%} 固定计收，与设备档脱钩）|\n"
    )
    parts.append(
        "- 四个参数是**相互独立**的：这相当于给你做“单变量对照实验”的机会——只改一项、看下一期件量与满意度的变化，"
        "才能把边际分析落地；同时改多项，就无法判断利润变化到底来自哪一项。"
    )

    # ---------- 三、微观经济学 ----------
    parts.append("#### 三、微观经济学视角：定价权、参与约束与跨期需求")
    parts.append(
        f"- 你平均定价 **{avg_pm:.2f} 元**，对应快递商单件利润 1.0 − 0.3 − {avg_pm:.2f} = **{0.7 - avg_pm:.3f} 元**，"
        f"平均留存 **{avg_survive:.0%}**。这就是垄断定价权的边界：价格由你定，但上游会用“投不投放”投票。"
    )
    if avg_pm >= 0.6:
        parts.append("- 定价偏高，已进入快递商部分留存区间：每涨 0.05 元，件量就掉一截，属于“高价低量”，"
                     "必须靠单件毛利覆盖总量损失。")
    elif avg_pm <= 0.5:
        parts.append("- 定价处在满量投放区间：属于“低价走量”，利润靠件量规模摊薄 3 万元的刚性工资。")
    else:
        parts.append("- 定价处在中间地带：在“单件毛利”与“总件量”之间做权衡，属于典型的垄断者折中定价。")
    parts.append(
        f"- 需求乘数平均 **{avg_demand:.2f}**，它只由**上一期**满意度决定（滞后一期）。"
        "这对应非价格因素移动需求曲线：本期服务改善不会立刻改变件量，而是先改变态度、下一期才变成网购意愿。"
        "所以每次降档，代价都延后一期出现——这正是跨期决策最容易踩的坑。"
    )
    parts.append(
        f"- 单件收入 {unit_revenue:.2f} 元 vs 单件成本 {unit_cost:.2f} 元："
        + ("单件是赚的，问题在总量不够摊薄固定成本。" if unit_revenue > unit_cost else
           "单件已经不赚钱，属于结构性亏损，靠冲量也救不回来。")
    )

    # ---------- 四、管理学 ----------
    parts.append("#### 四、管理学视角：计划、组织、控制与目标管理")
    parts.append(
        f"- 计划与预算：场地水电 {F_PERIOD:.0f} 元 + 固定工资 {WAGE_PER_PERIOD:,.0f} 元是期初就锁定的刚性盘子，"
        f"{n} 期合计 **{_fmt(rigid_total)} 元**，占全部成本 **{rigid_share:.0%}**；"
        f"计划期内你能自主调整的只有员工 {_fmt(staff_cost_total)} 元 + 设备摊销 {_fmt(device_cost_total)} 元 = "
        f"**{_fmt(flex_total)} 元**。刚性占比越高，计划对“件量目标”的依赖越强——靠省小钱改不了结果。"
    )
    parts.append(
        f"- 控制标准与偏差：按单件收入 {unit_revenue:.2f} 元测算，覆盖平均单期成本 {_fmt(avg_cost)} 元需要约 "
        f"**{_fmt(be_q)} 件/期**，这是你的控制基准；实际平均 **{_fmt(avg_q)} 件/期**，"
        f"件量高出基准 **{margin_rate:.0%}**（正向偏差）。"
        + ("余量极薄甚至为负：控制已经失效，一次降档就会跌破基准。" if margin_rate < 0.15 else
           ("余量尚可，但仍不宜同时降档又抬价。" if margin_rate < 0.35 else
            "余量较厚，还有试错空间，可以把余量用在口碑修复上。"))
    )
    parts.append(
        f"- 组织配置：员工档位相当于用工编制与培训强度（本局多数期用「{staff_mode}」档，错件率 {staff_note[1]:.0%}、服务 {staff_note[2]:.0f} 分），"
        f"设备档位相当于技术装备水平（多数期用「{device_mode}」档，取件 {device_note[1]:.1f} 分钟）。"
        "要素配置与任务量不匹配，产出必然下滑——这是组织设计问题，不是“员工不努力”。"
    )
    parts.append(
        f"- 目标管理（MBO）：本局满分线按班级相对基准带 B = min({PROFIT_BENCH_BAND_HIGH:,.0f}, "
        f"max({PROFIT_BENCH_BAND_LOW:,.0f}, 全班最高存活利润)) 定线，全班统一结算时取同一基准，"
        "不能拿本组自己的利润当基准。它对应“定目标—衡量达成—纠偏”的闭环：考核看达成度，不看谁把数字堆得更高。"
    )
    parts.append(
        f"- 资源分期摊销：设备按 {DEVICE_DEPRECIATION_YEARS} 年直线摊销，本局 {n} 期只承担 {n}/{DEVICE_DEPRECIATION_YEARS * 12}，"
        f"共 **{_fmt(device_cost_total)} 元**（平均每期 {_fmt(device_cost_total / n)} 元）。"
        "决策看的是“每期占用多少资源、换来多少件量与口碑”，而不是设备总价；七期摊不完是正常的，回报期本来就在七期之外。"
    )
    if loss_periods:
        parts.append(
            f"- 亏损期共 {len(loss_periods)} 期，合计亏 {_fmt(sum(x for x in profits if x < 0))} 元。"
            f"从控制职能看，这是“计划目标未达成”的信号——件量没到 {_fmt(be_q)} 件的基准，属产能利用不足，不是单位成本失控。"
            "纠偏顺序应是先调价换量、再撤无效增收（广告/保管），最后才动员工与设备——后两者一动，服务会反噬。"
        )

    # ---------- 五、消费者行为学 ----------
    parts.append("#### 五、消费者行为学视角：满意度轨迹、修复强度与投诉转化")
    parts.append(
        f"- 满意度从 {sat_start:.1f} 走到 {sat_end:.1f}（{sat_end - sat_start:+.1f}），最大单期跌幅 **{worst_gap:.1f} 分**、"
        + (f"最大单期回升 **{best_gain:.1f} 分**，跌幅与回升明显不对称。" if best_gain > 0 else
           "全期没有出现过任何一期回升（每次改善动作的回升都被更大的下行压力吃掉），跌幅与回升的不对称在这里是极端形态。")
    )
    parts.append(
        f"- 本局的修复口径是“离 70 越远越难修复”：{_recovery_rules_text()}。"
        "这不是固定打几折，而是按与基准的距离分段落：60–80 分最接近基准，改善动作给得最足；"
        "50–60 分降一档；50 分以下（口碑崩塌区）最难修复。这对应峰终定律与损失厌恶——"
        "坏体验的记忆权重高于好体验，越深的坑越难爬。"
    )
    band_line = []
    for b in ["80 以上", "60–80", "50–60", "50 以下"]:
        st = band_stat.get(b)
        if st:
            band_line.append(f"{b} 停留 {st['count']} 期、期内平均 {st['delta'] / st['count']:+.1f} 分/期")
    if band_line:
        parts.append("- 你的实际落区：" + "；".join(band_line) + "。")
    parts.append(
        f"- 不满意度用短板（木桶）口径：最差项全额计、其余三项打 {DISSAT_WORST_WEIGHT:.0%} 折。"
        f"本局最常拖后腿的是「**{worst_name}**」（{worst_dim[worst_name]} 期）。"
        "这解释了为什么“补最差那一项”的边际收益永远高于“在已经不错的项上继续加码”——"
        "消费者对整体体验的评价由最弱环节锚定。"
    )
    if crashed_periods:
        parts.append(
            f"- 第 {'、'.join(str(x) for x in crashed_periods)} 期满意度跌破 {SAT_CRASH_THRESHOLD:.0f} 分进入崩溃区："
            "不满率 ×1.3、档位投诉 ×1.5、需求乘数再 ×0.95 三重叠加（判定当期生效，不留滞后）。"
            "这就是“口碑的临界点效应”：越过阈值后，修复成本远高于前期维护成本。"
        )
    if terminated:
        _cum_tail = "已触发投诉退出线，投诉风险直接归零。"
    elif sat_exit:
        if int(last_result.get("sat_low_streak", 0) or 0) >= SAT_EXIT_STREAK:
            _cum_tail = f"满意度连续低位，已触发「连续 {SAT_EXIT_STREAK} 期 ≤{SAT_EXIT_THRESHOLD:.0f} 分」的弃用出局线。"
        else:
            _cum_tail = f"期末清算：末期满意度仅 {sat_end:.1f} 分（≤{SAT_EXIT_THRESHOLD:.0f}），直接判学生弃用。"
    elif cum >= MEETING_THRESHOLD:
        _cum_tail = "已进入约谈整改区，说明不满已经转化为外部监管压力。"
    elif cum >= WARN_THRESHOLD:
        _cum_tail = "已越过预警线，属于需要立即处置的高风险区。"
    else:
        _cum_tail = "全程未触线，投诉管理基本可控。"
    parts.append(
        f"- 累计投诉 {_fmt(cum)} 起 ≈ 基础底噪 {_fmt(complain_base_total)} 起（{COMPLAINT_BASE:.0f} 起/期，最优档也躲不掉）"
        f" + 档位贡献 {_fmt(complain_tier_total)} 起。对照 {WARN_THRESHOLD:.0f}/{MEETING_THRESHOLD:.0f}/{TERMINATE_THRESHOLD:.0f} 三档监管线："
        + _cum_tail
    )
    tier1_periods = [i + 1 for i, h in enumerate(history) if int(h["result"].get("crisis_tier", 0) or 0) == 1]
    tier2_periods = [i + 1 for i, h in enumerate(history) if int(h["result"].get("crisis_tier", 0) or 0) == 2]
    tier0_periods = [i + 1 for i, h in enumerate(history) if int(h["result"].get("noaction_tier", -1) or -1) == 0]
    reg1_periods = [i + 1 for i, h in enumerate(history) if int(h["result"].get("reg_pressure_tier", 0) or 0) == 1]
    reg2_periods = [i + 1 for i, h in enumerate(history) if int(h["result"].get("reg_pressure_tier", 0) or 0) == 2]
    if tier0_periods or tier1_periods or tier2_periods:
        txt = []
        if tier0_periods:
            txt.append(f"处于 {SAT_CRASH_THRESHOLD:.0f}–60 分区间却未做任何改善动作的第 "
                       f"{'、'.join(str(x) for x in tier0_periods)} 期（不满率 ×1.08、档位投诉 ×1.10，力度小于崩塌区）")
        if tier1_periods:
            txt.append(f"满意度已低于 {SAT_CRASH_THRESHOLD:.0f} 分却未做任何改善动作的第 "
                       f"{'、'.join(str(x) for x in tier1_periods)} 期（不满率 ×1.15、档位投诉 ×1.20）")
        if tier2_periods:
            txt.append(f"低于 30 分仍不作为的第 {'、'.join(str(x) for x in tier2_periods)} 期（不满率 ×1.30、档位投诉 ×1.50）")
        parts.append(
            "- " + "；".join(txt) + "。这就是“服务补救悖论”的反面："
            "顾客在低谷期对补救动作的敏感度最高，此时不动，负面评价会自我加速（沉默流失 + 投诉暴增），"
            "本期省下的投入远不足以弥补需求与口碑的塌陷。"
        )
    if reg1_periods or reg2_periods:
        txt = []
        if reg1_periods:
            txt.append(f"累计投诉已过预警线仍未采取措施的第 {'、'.join(str(x) for x in reg1_periods)} 期（不满率再 ×1.10、档位投诉再 ×1.10）")
        if reg2_periods:
            txt.append(f"累计投诉已过约谈线仍未采取措施的第 {'、'.join(str(x) for x in reg2_periods)} 期（不满率再 ×1.20、档位投诉再 ×1.20）")
        parts.append(
            "- " + "；".join(txt) + "。监管压力不是“提醒过一次就结束”：越线后仍不处置，"
            "外部问责与内部执行会同时加码，口碑下滑比自然衰减更快（叠加在上面的满意度档位上，不是替代）。"
        )
    parts.append(
        f"- 广告与保管费是“增收换不满”：广告按 {AD_NUISANCE_PER_PIECE[0]:.3f}/{AD_NUISANCE_PER_PIECE[1]:.3f}/{AD_NUISANCE_PER_PIECE[2]:.3f} 元/件"
        "计入学生感知成本（信息侵入），保管费则是直接从学生口袋掏钱、程序不公平感更强"
        "（不满 2%/10%/14%，仍显著高于广告的 2%/4%/7%）。两者都抬高收入，也同时抬高投诉。"
        f"保管费按件量 {STORAGE_FEE_BILL_RATIO:.0%} 固定计收（行业平均寄存率口径），与设备档脱钩；"
        "设备的好坏只体现在取件耗时、学生成本 c 与需求上。"
    )
    parts.append(
        f"- 学生每件取件时间成本 = 时长 × {TIME_VALUE_PER_MIN:.1f} 元/分钟，"
        "这部分和保管费、广告侵扰一起进消费者剩余公式；它不花你的钱，但真实消耗学生福利，"
        "所以“设备投入”既是成本决策，也是需求侧福利决策。"
    )

    # ---------- 六、评价与整改 ----------
    parts.append("#### 六、决策路径评价与整改清单")
    if total_profit > 0 and not terminated and not bankrupt and not sat_exit:
        parts.append("- 结果评价：**盈利且存活**，属于合格以上方案。")
    elif total_profit > 0 and (terminated or bankrupt or sat_exit):
        parts.append(
            "- 结果评价：**赚到了钱但被清退**——"
            + ("满意度长期躺平触发学生弃用，" if sat_exit else "")
            + "把口碑与监管约束当软提示是致命错误，出局线是硬约束。")
    elif total_profit <= 0 and not (terminated or bankrupt or sat_exit):
        parts.append("- 结果评价：**存活但未盈利**，产能利用不足，固定成本没摊薄开。")
    else:
        parts.append("- 结果评价：**亏损且出局**，属于最差路径。")

    fixes = []
    fixes.append(f"先补短板「{worst_name}」：它 {n} 期里有 {worst_dim[worst_name]} 期是最差分项，"
                 "同样一笔钱投在这里的边际收益最高。")
    if avg_q < be_q:
        fixes.append(f"件量未达控制基准（{_fmt(avg_q)} < {_fmt(be_q)} 件/期）：优先用定价换量，"
                     f"把 p_m 压到 0.50 元附近恢复满量投放，而不是继续加投入。")
    elif margin_rate < 0.15:
        fixes.append(f"余量只有 {margin_rate:.0%}：至少留 1 期缓冲，别在同一期同时降档 + 抬价。")
    if cum >= WARN_THRESHOLD:
        fixes.append(f"投诉已到 {_fmt(cum)} 起：先砍广告/保管费这类“增收换不满”的档位，再谈利润。")
    if crashed_periods:
        fixes.append("已在崩溃区待过：往后每一期都要把满意度拉回 50 以上，否则修复系数长期锁在最慢档。")
    if not fixes:
        fixes.append("保持单变量试错节奏：每期只动一个参数，用下一期件量与满意度验证判断。")
    for i, f in enumerate(fixes, 1):
        parts.append(f"{i}. {f}")

    parts.append(
        "- 复盘方法：把每期当成一次“单变量对照实验”——只改一个参数，对比下一期的件量、利润、满意度与投诉，"
        "这样微观的边际分析、管理学的计划—组织—控制、消费者行为学的满意度机制，才会真正落在你自己的数字上。"
    )

    # ---------- 七、终期评分构成 ----------
    sat_seq = [float(it["result"].get("sat_new", 0.0) or 0.0) for it in history]
    sat_avg = sum(sat_seq) / len(sat_seq) if sat_seq else sat_end
    survive_end = float(history[-1]["result"].get("merchant_survive_ratio", 0.0) or 0.0)
    subj_sat = SUBJ_SAT_WEIGHT * max(0.0, min(1.0, sat_avg / SUBJ_SAT_REF))
    subj_survive = SUBJ_SURVIVE_WEIGHT * max(0.0, min(1.0, survive_end))
    subj_complaint = SUBJ_COMPLAINT_WEIGHT * max(0.0, min(1.0, 1.0 - cum / SUBJ_COMPLAINT_REF))
    # 经营稳健（课程文档口径）：亏损期数与最大连亏递减计分
    _profits = [float(i["result"].get("profit_period", 0) or 0) for i in history]
    _loss_periods = sum(1 for p in _profits if p < 0)
    _max_consec = _cur = 0
    for p in _profits:
        _cur = _cur + 1 if p < 0 else 0
        _max_consec = max(_max_consec, _cur)
    subj_stable = stable_score(_loss_periods, _max_consec)
    subj_total = subj_sat + subj_survive + subj_complaint + subj_stable
    subj_full = SUBJ_SAT_WEIGHT + SUBJ_SURVIVE_WEIGHT + SUBJ_COMPLAINT_WEIGHT + SUBJ_STABLE_WEIGHT
    gate_factor = sat_gate_factor(sat_avg)
    bench = float(state.get("bench_profit") or PROFIT_BENCH_REF)
    parts.append(
        f"#### 七、终期综合评分构成（{SCORE_PROFIT_WEIGHT:.0%} + {SCORE_SUBJECTIVE_WEIGHT:.0%}）\n"
        f"- 累积利润 **{SCORE_PROFIT_WEIGHT:.0%}**：利润分 = min(100, 7 期累计利润 ÷ B × 100)，"
        f"基准 B = min({PROFIT_BENCH_BAND_HIGH:,.0f}, max({PROFIT_BENCH_BAND_LOW:,.0f}, 全班最高存活利润))，"
        "统一结算时先算全班最高存活利润，再给每组算分（不能每组拿自己的利润当基准）；"
        "达到 B 即 100 分、超过按满分计，是管理学“目标管理（MBO）”的达标制；"
        f"本局即时基准 **{bench:,.0f} 元**（正式分以全班统一结算为准）；"
        f"全程平均满意度 ≥ {SAT_GATE_FULL_SAT:.0f} 分不打折，"
        f"{SAT_GATE_FLOOR_SAT:.0f}–{SAT_GATE_FULL_SAT:.0f} 分之间线性从 {PROFIT_GATE_MIN_FACTOR:.0%} 升到 100%，"
        f"低于 {SAT_GATE_FLOOR_SAT:.0f} 分按 {PROFIT_GATE_MIN_FACTOR:.0%}（本局实际折扣 {gate_factor:.0%}）。"
        "满意度因此是二次作用：既进 20 分项，又直接扣利润分。\n"
        f"- 主观分 **{SCORE_SUBJECTIVE_WEIGHT:.0%}** = 学生满意度 {SUBJ_SAT_WEIGHT:.0f} + 快递商留存 {SUBJ_SURVIVE_WEIGHT:.0f}"
        f" + 投诉控制 {SUBJ_COMPLAINT_WEIGHT:.0f} + 经营稳健 {SUBJ_STABLE_WEIGHT:.0f}，四项相加后折算百分制：\n"
        f"  - 学生满意度 {subj_sat:.1f}/{SUBJ_SAT_WEIGHT:.0f}：{n} 期平均满意度 **{sat_avg:.1f}/100**，按 {SUBJ_SAT_REF:.0f} 分封顶折算。\n"
        f"  - 快递商留存 {subj_survive:.1f}/{SUBJ_SURVIVE_WEIGHT:.0f}：期末留存 **{survive_end:.0%}**（微观：p_m 逼近 0.7 元参与约束，上端退出）。\n"
        f"  - 投诉控制 {subj_complaint:.1f}/{SUBJ_COMPLAINT_WEIGHT:.0f}：累计 **{_fmt(cum)} 起**，以约谈线 {SUBJ_COMPLAINT_REF:.0f} 起为参照（零投诉满分）。\n"
        f"  - 经营稳健 {subj_stable:.1f}/{SUBJ_STABLE_WEIGHT:.0f}：亏损期与连亏递减计分（风险底线维度）。\n"
        + f"  - 主观分合计 **{subj_total:.1f}/{subj_full:.0f}**（折算 {subj_total / subj_full * 100:.1f}/100）。\n"
        + (f"- **出局计分**：本局已出局，综合分记 {EXIT_SCORE_FINAL:.0f} 分、不参与综合排名——"
           "经营资格是前置门槛，被清退或现金流断裂就不参加绩效排名；上方利润分与主观三项仍照常算出，"
           "只用来复盘是哪一环崩掉的。\n" if terminated else "")
        + "- 三项全部由本局真实数据算出、逐项可复核，不存在“印象分”：这正是把消费者行为学的满意度测量、"
        "微观经济学的参与约束、管理学的控制标准同时纳入评价体系。"
    )
    return "\n\n".join(parts)

