# -*- coding: utf-8 -*-
"""
驿站风云 · 数学计算核心（正式接入 LangGraph 的只有 run_period）

【口径说明】
1. 每一期 = 1 个月（DAYS_PER_PERIOD = 30 天）；
2. 需求函数 P = 2.0 - 0.0005Q 与"日均快件量 3000 件"都是按天定义，
   计算月经营结果时统一 ×30 折算（快件量、派费收入、保管费收入、固定成本、消费者剩余）；
3. 四个参数（员工、设备、广告、保管费）各自独立选档，互不绑定；每档对应标尺值：
   投诉量统一 0/2/5（每期固定起数，不随快件量折算）；
   不满率分两套：投入类（员工/设备）2%/7%/15%，增收类：广告 2%/4%/7%、保管费 2%/10%/14%；
   本期投诉 = 员工+设备+广告+保管四部分投诉加和；
   不满意度 = 短板口径（最差项全额 + 其余三项按 DISSAT_WORST_WEIGHT 打折）。
4. 学生取件时间成本 = 平均取件耗时(分钟) × 0.2 元/分钟；
   员工档：错件 12%/7%/3%、服务 65/80/90 分；设备档：取件 5.0/3.0/1.0 分钟；
   广告 0/200/280 元/期，保管费 0/0.2/0.5 元/件（按件量 20% 计收，与设备档脱钩）。
5. 需求与供给（日口径）：学生需求 q_D = min((2.0 - c) / 0.0005 × f, 3500)，
   其中 c = 0.15×取件耗时 + 0.20×保管费率 + 广告侵扰（时间系数固定 0.15），
   f 为需求乘数（上一期满意度折算）；驿站供给 q_s = 4000 × s（s 为快递商留存比例）；
   实际件量 q = min(q_D, q_s)，月件量 Q = 30q。
   需求只由 c、f、3500 上限和 q_s 决定（设备需求加成已删除）。
   需求乘数由上一期满意度决定（滞后一期），首期中立为 1.00。
"""

from station_graph.config import (
    DAYS_PER_PERIOD, Q0_DAILY, Q0_PERIOD, F_PERIOD, WAGE_PER_PERIOD, CS_STABLE_PERIOD,
    DEMAND_INTERCEPT, DEMAND_SLOPE, DEMAND_DAILY_CAP, SUPPLY_DAILY_BASE,
    TIME_VALUE_PER_MIN, FINANCE_LOSS_TOLERANCE,
    STAFF_MAP, DEVICE_MAP, AD_MAP, STORAGE_MAP, RULER, AD_RULER, STORAGE_RULER, DISSAT_CAP, DISSAT_WORST_WEIGHT,
    WARN_THRESHOLD, MEETING_THRESHOLD, TERMINATE_THRESHOLD,
    CABINET_UNLOCK_PERIOD, DEMAND_FACTOR_LOW, DEMAND_FACTOR_SLOPE, DEMAND_FACTOR_HIGH,
    SAT_CRASH_THRESHOLD, CRASH_DISSAT_MULT, CRASH_COMPLAINT_MULT, CRASH_DEMAND_FACTOR,
    AD_NUISANCE_PER_PIECE, SAT_RECOVERY_BASE, SAT_RECOVERY_SPAN, SAT_RECOVERY_FLOOR,
    COMPLAINT_BASE, STORAGE_FEE_BILL_RATIO, BANKRUPTCY_LOSS_PERIODS,
    SAT_DISSAT_NEUTRAL, SAT_RECOVERY_COEF, SAT_REVENUE_TIER,
    SAT_RECOVERY_BAND_ADD,
    SAT_EXIT_THRESHOLD, SAT_EXIT_STREAK, SAT_CRISIS_TIER2, SAT_EXIT_AT_FINAL,
    NOACTION_DISSAT_MULT_T1, NOACTION_DISSAT_MULT_T2,
    NOACTION_COMPLAINT_MULT_T1, NOACTION_COMPLAINT_MULT_T2,
    NOACTION_DISSAT_MULT_T0, NOACTION_COMPLAINT_MULT_T0,
    REG_PRESSURE_WARN_DISSAT, REG_PRESSURE_WARN_COMPLAINT,
    REG_PRESSURE_MEETING_DISSAT, REG_PRESSURE_MEETING_COMPLAINT,
    MONTHLY_TOTAL_PERIODS,
)

STAFF_RANK = {"低": 0, "中": 1, "高": 2}
DEVICE_RANK = {"低": 0, "中": 1, "高": 2}

# =====================================================================
# 旧版草稿（YiZhanSim，按"天"为周期的早期版本，未接入 graph.py，仅留档）
# 正式计算以本文件最后的 run_period 为准。
# =====================================================================
class YiZhanSim:
    def __init__(self):
        self.satisfaction = 80.0
        self.total_complaint = 0.0
        self.total_profit = 0.0
        self.error_rate = 0.12
        self.time_cost = 0.5
        self.base_cost = 340
        self.week = 1
        self.game_over = False
        self.end_reason = ""
        self.warn_complaint = 50
        self.rectify_complaint = 150
        self.rectify_terminate = 300
        self.need_rectify = False
        self.is_warning = False
        self._last_cost = 0.0
        self._last_profit = 0.0

    def calc_service(self, staff_level, device_level):
        """员工投入/设备投入：0低档 1中档 2高档"""
        error_table = [0.28, 0.12, 0.04]
        time_table = [1.4, 0.7, 0.3]
        self.error_rate = error_table[staff_level]
        self.time_cost = time_table[device_level]
        return self.error_rate, self.time_cost

    def calc_cost(self, staff_level, device_level):
        staff_cost = [60, 140, 260][staff_level]
        device_cost = [40, 110, 210][device_level]
        return self.base_cost + staff_cost + device_cost

    def _snapshot(self):
        return {
            "week": self.week,
            "satisfaction": round(self.satisfaction, 2),
            "total_complaint": round(self.total_complaint, 2),
            "error_rate": round(self.error_rate, 3),
            "time_cost": round(self.time_cost, 2),
            "run_cost": self._last_cost,
            "profit": round(self._last_profit, 2),
            "total_profit": round(self.total_profit, 2),
            "is_warning": self.is_warning,
            "need_rectify": self.need_rectify,
            "game_over": self.game_over,
            "end_reason": self.end_reason,
        }

    def step(self, staff_level, device_level, ad_level=0, storage_fee=0):
        if self.game_over:
            return self._snapshot()
        self.calc_service(staff_level, device_level)
        self._last_cost = self.calc_cost(staff_level, device_level)
        sat_change = 0
        sat_change -= self.error_rate * 22
        sat_change -= self.time_cost * 4
        sat_change += (staff_level + device_level) * 1.2
        sat_change -= ad_level * 2.5
        self.satisfaction = max(0.0, min(100.0, self.satisfaction + sat_change))
        new_complaint = max(0, (80 - self.satisfaction) * 0.35)
        self.total_complaint += new_complaint
        self.is_warning = self.total_complaint >= self.warn_complaint
        self.need_rectify = self.total_complaint >= self.rectify_complaint
        ad_income = [0, 120, 240][ad_level]
        income = 420 + ad_income + storage_fee
        self._last_profit = income - self._last_cost
        self.total_profit += self._last_profit
        if self.satisfaction <= 18 and self.total_complaint >= self.rectify_terminate:
            self.game_over = True
            self.end_reason = "满意度持续低迷，长期拒不整改，驿站退出校园市场"
        self.week += 1
        return self._snapshot()


# =====================================================================
# 正式计算：run_period（LangGraph 的 math_node）
# =====================================================================
def _survive_ratio(unit_profit: float) -> float:
    """快递商留存比例：单件利润越高越愿意留在驿站，0.7 元结算价是退出临界点。"""
    if unit_profit > 0.2:
        return 1.0
    if unit_profit > 0:
        return 0.5 + unit_profit / 0.4
    return max(0.0, unit_profit / 0.25)


def run_period(state: dict) -> dict:
    """计算"一期（一个月）"的经营结果。输入/输出字段见 state.py。"""
    staff_level = str(state.get("staff_budget", "中"))
    device_level = str(state.get("cabinet_hardware", "低"))
    if staff_level not in STAFF_MAP:
        staff_level = "中"
    if device_level not in DEVICE_MAP:
        device_level = "低"

    ad_level = int(state.get("station_ad", 0))
    ad_level = min(max(ad_level, 0), 2)
    storage_level = int(state.get("storage_level", 0))
    storage_level = min(max(storage_level, 0), 2)

    period = int(state.get("period", 1))
    cum_complaint = float(state.get("cum_complaint", 0.0))
    student_satisfaction = float(state.get("student_satisfaction", 80.0))
    merchant_price = float(state.get("merchant_price", 0.5))

    # ---------- 1. 解包四个控件 ----------
    staff_cost_month, error_rate, service_quality, staff_idx = STAFF_MAP[staff_level]
    device_cost_month, pickup_minutes, device_idx = DEVICE_MAP[device_level]
    ad_income, ad_idx = AD_MAP[ad_level]
    storage_rate, storage_idx = STORAGE_MAP[storage_level]   # 保管费：元/件
    time_cost = pickup_minutes * TIME_VALUE_PER_MIN          # 元/件（学生时间成本）

    # ---------- 1b. 本期是否采取了“积极措施”（任一维度升档 / 撤掉增收）----------
    # 门槛：基础矩阵系数 ≥0.4 才算改善动作；维持中/高档 0.2 视为“守成”，不抵消低迷期加罚。
    prev_staff = state.get("prev_staff")
    prev_device = state.get("prev_device")
    prev_ad = state.get("prev_ad", ad_level)
    prev_storage = state.get("prev_storage", storage_level)
    has_action = False
    if period > 1 and prev_staff is not None:
        has_action = (
            SAT_RECOVERY_COEF[(prev_staff, staff_level)] >= 0.4
            or SAT_RECOVERY_COEF[(prev_device, device_level)] >= 0.4
            or SAT_RECOVERY_COEF[(SAT_REVENUE_TIER[prev_ad], SAT_REVENUE_TIER[ad_level])] >= 0.4
            or SAT_RECOVERY_COEF[(SAT_REVENUE_TIER[prev_storage], SAT_REVENUE_TIER[storage_level])] >= 0.4
        )

    # 无改善空间豁免：四项已全部处于最优配置（员工高/设备高/广告0/保管0）时，无法再“升档”，不加罚
    no_room_to_improve = (staff_level == "高" and device_level == "高"
                          and ad_level == 0 and storage_level == 0)

    # 低迷期不作为 → 阶梯加罚（按上期满意度落档）；监管越线后不作为 → 再叠一层
    noaction_d_mult, noaction_c_mult, crisis_tier = 1.0, 1.0, 0
    noaction_tier = -1          # -1=无罚；0=50–60 轻罚；1=<50；2=<30
    reg_pressure_tier = 0       # 0=未越线；1=已过预警线；2=已过约谈线
    if period > 1 and prev_staff is not None and not has_action and not no_room_to_improve:
        if student_satisfaction < SAT_CRISIS_TIER2:
            noaction_d_mult, noaction_c_mult, crisis_tier = (
                NOACTION_DISSAT_MULT_T2, NOACTION_COMPLAINT_MULT_T2, 2)
            noaction_tier = 2
        elif student_satisfaction < SAT_CRASH_THRESHOLD:
            noaction_d_mult, noaction_c_mult, crisis_tier = (
                NOACTION_DISSAT_MULT_T1, NOACTION_COMPLAINT_MULT_T1, 1)
            noaction_tier = 1
        elif student_satisfaction < 60.0:
            # 50–60 分：口碑已在下滑但尚未进崩塌区，轻罚（力度必须小于 50 分以下的 T1）
            noaction_d_mult, noaction_c_mult = (
                NOACTION_DISSAT_MULT_T0, NOACTION_COMPLAINT_MULT_T0)
            noaction_tier = 0
        # 监管压力独立叠加：投诉已过预警线/约谈线还不动手，满意度与投诉再放大
        reg_d, reg_c = 1.0, 1.0
        if cum_complaint >= MEETING_THRESHOLD:
            reg_d, reg_c, reg_pressure_tier = (
                REG_PRESSURE_MEETING_DISSAT, REG_PRESSURE_MEETING_COMPLAINT, 2)
        elif cum_complaint >= WARN_THRESHOLD:
            reg_d, reg_c, reg_pressure_tier = (
                REG_PRESSURE_WARN_DISSAT, REG_PRESSURE_WARN_COMPLAINT, 1)
        if reg_pressure_tier:
            noaction_d_mult *= reg_d
            noaction_c_mult *= reg_c

    # ---------- 1c. 四个参数独立贡献投诉与不满（不绑定、各部分加和）----------
    cc_staff = RULER[staff_idx]["complaint"]
    cc_device = RULER[device_idx]["complaint"]
    cc_ad = AD_RULER[ad_idx]["complaint"]
    cc_storage = STORAGE_RULER[storage_idx]["complaint"]

    d_staff = RULER[staff_idx]["dissat"]
    d_device = RULER[device_idx]["dissat"]        # 设备档（取件时长）→ 设备不满率
    d_ad = AD_RULER[ad_idx]["dissat"]
    d_storage = STORAGE_RULER[storage_idx]["dissat"]
    # 不满意度：短板（木桶）口径——最差环节全额计，其余项按 DISSAT_WORST_WEIGHT 打折
    _parts = [d_staff, d_device, d_ad, d_storage]
    dissat_worst = max(_parts)
    dissat_rest = sum(_parts) - dissat_worst
    dissat_base = dissat_worst + DISSAT_WORST_WEIGHT * dissat_rest
    dissat_pre = min(DISSAT_CAP, dissat_base * noaction_d_mult)   # 低迷期不作为：不满先放大

    # ---------- 1d. 满意度：先算本期结果，再按“本期”判定崩塌（不留滞后）----------
    # 回升系数：四维分别按(上期档→本期档)查矩阵，再按上期满意度区间加价，最后取平均；
    # 增收档号映射为 低/中/高；加价只作用于正系数（降档/维持低档仍为 0）
    band_add = 0.60 if student_satisfaction >= 80.0 else 0.0
    for _lo, _hi, _add in SAT_RECOVERY_BAND_ADD:
        if _lo <= student_satisfaction < _hi:
            band_add = _add
            break

    def _boost(c):
        return c + band_add if c > 0 else 0.0

    def _calc_sat(dissat):
        if period <= 1 or prev_staff is None:
            # 首期：按当前配置一次性建立满意度基线
            sat_raw = (service_quality - 75.0) * 0.8 - dissat * 40.0
            ch = sat_raw * 0.6 if sat_raw > 0 else sat_raw
        else:
            # 恶化压力：不满率高于中性线的部分向下漂移（降档/加增收已反映在新档位不满率里）
            neg_pressure = max(0.0, dissat - SAT_DISSAT_NEUTRAL) * 40.0
            coef_avg = (
                _boost(SAT_RECOVERY_COEF[(prev_staff, staff_level)])
                + _boost(SAT_RECOVERY_COEF[(prev_device, device_level)])
                + _boost(SAT_RECOVERY_COEF[(SAT_REVENUE_TIER[prev_ad], SAT_REVENUE_TIER[ad_level])])
                + _boost(SAT_RECOVERY_COEF[(SAT_REVENUE_TIER[prev_storage], SAT_REVENUE_TIER[storage_level])])
            ) / 4.0
            if coef_avg > 0:
                high = max(0.0, student_satisfaction - SAT_RECOVERY_BASE)
                recover_factor = 1.0 - (1.0 - SAT_RECOVERY_FLOOR) * min(1.0, high / SAT_RECOVERY_SPAN)
                recovery = coef_avg * recover_factor
            else:
                recovery = 0.0
            ch = recovery - neg_pressure
        return max(0.0, min(100.0, student_satisfaction + ch)), ch

    sat_probe, change_probe = _calc_sat(dissat_pre)
    # 崩塌判定用本期结果：本期满意度一跌破 50，本期的不满、投诉、需求立刻放大（不再延后一期）
    crash = bool(sat_probe <= SAT_CRASH_THRESHOLD)

    if crash:
        dissat_total = min(DISSAT_CAP, dissat_pre * CRASH_DISSAT_MULT)   # 崩塌区负面口碑扩散，不满放大
        sat_new, sat_change = _calc_sat(dissat_total)
    else:
        dissat_total = dissat_pre
        sat_new, sat_change = sat_probe, change_probe

    # ---------- 1e. 本期投诉（基础底噪＋四部分档位投诉；崩塌/不作为放大）----------
    raw_complaint = float(cc_staff + cc_device + cc_ad + cc_storage)
    scaled = raw_complaint * CRASH_COMPLAINT_MULT if crash else raw_complaint
    scaled *= noaction_c_mult                                  # 低迷期不作为：档位投诉再放大
    new_complaint = COMPLAINT_BASE + scaled

    # ---------- 2. 需求与供给（日口径）→ 月件量 ----------
    # 学生成本 c = 0.15×取件耗时 + 0.20×保管费率 + 广告侵扰（时间系数固定 0.15）
    student_cost_c = 0.15 * pickup_minutes + 0.20 * storage_rate + AD_NUISANCE_PER_PIECE[ad_idx]
    # 需求乘数：第 1 期按中性 1.0 起步；此后由上一期满意度连续折算；崩塌再打折
    if period <= 1:
        demand_factor = 1.0
    else:
        demand_factor = DEMAND_FACTOR_LOW + student_satisfaction * DEMAND_FACTOR_SLOPE
        demand_factor = max(DEMAND_FACTOR_LOW, min(DEMAND_FACTOR_HIGH, demand_factor))
        if crash:
            demand_factor *= CRASH_DEMAND_FACTOR   # 崩塌区需求再打折

    merchant_unit_profit = 1.0 - 0.3 - merchant_price        # 元/件
    survive_ratio = _survive_ratio(merchant_unit_profit)
    q_demand = min((DEMAND_INTERCEPT - student_cost_c) / DEMAND_SLOPE * demand_factor,
                   DEMAND_DAILY_CAP)                          # 学生日需求（3500 封顶）
    q_supply = SUPPLY_DAILY_BASE * survive_ratio              # 驿站日供给 = 4000 × s
    Q_daily = max(0.0, min(q_demand, q_supply))               # 成交量 = min(需求, 供给)
    Q_period = Q_daily * DAYS_PER_PERIOD                 # 件/期（月）
    channel_crash = Q_daily <= 0.0        # Q=0 渠道塌陷：需求或供给任一归零

    # ---------- Q=0 渠道塌陷（重点口径）----------
    # 满意度：45 封顶。上期高于 45 压到 45，低于 45 不抬回；
    # 投诉：40 起底 + 档位投诉，不再置 0，也不乘件量比例；
    # 派费收入、保管费收入为 0；广告收入保留；利润 = 广告收入 − 固定成本；
    # 当期客观分 0、CS 0；crash = True。
    if channel_crash:
        # 满意度 45 封顶（压回，不抬回）
        sat_new = min(sat_new, 45.0)
        # 投诉：40 起底 + 档位投诉（基础投诉不再额外加，40 已包含基础投诉）
        new_complaint = 40.0 + float(cc_staff + cc_device + cc_ad + cc_storage)
        # 满意度变化量按封顶后的结果回算，保证文案自洽
        sat_change = sat_new - student_satisfaction

    # ---------- 5. 投诉累积（逐期加和，无自动抵消修复）----------
    cum_complaint_new = cum_complaint + new_complaint
    is_warning = cum_complaint_new >= WARN_THRESHOLD
    need_rectify = cum_complaint_new >= MEETING_THRESHOLD
    game_over = cum_complaint_new >= TERMINATE_THRESHOLD

    # ---------- 6. 收入 / 成本 / 利润（全部按月口径）----------
    fee_income = merchant_price * Q_period                        # 派费收入
    storage_income = storage_rate * Q_period * STORAGE_FEE_BILL_RATIO   # 保管费（按件量固定比例计收，与设备档脱钩）
    if channel_crash:
        fee_income = 0.0
        storage_income = 0.0
    income_period = fee_income + storage_income + ad_income

    run_cost_period = F_PERIOD + WAGE_PER_PERIOD + staff_cost_month + device_cost_month

    profit_period = income_period - run_cost_period
    total_profit_new = float(state.get("total_profit", 0.0)) + profit_period

    # ---------- 5b. 出局判定：投诉超限 / 满意度连续低迷 / 连续亏损破产 ----------
    prev_consec_loss = int(state.get("consec_loss", 0) or 0)
    consec_loss_new = prev_consec_loss + 1 if profit_period < 0 else 0
    bankrupt = consec_loss_new >= BANKRUPTCY_LOSS_PERIODS
    complaint_exit = cum_complaint_new >= TERMINATE_THRESHOLD

    # 满意度硬出局：连续 SAT_EXIT_STREAK 期 ≤ SAT_EXIT_THRESHOLD，或末期期末值 ≤ 阈值（清算口径）
    prev_sat_low = int(state.get("sat_low_streak", 0) or 0)
    sat_low_streak = prev_sat_low + 1 if sat_new <= SAT_EXIT_THRESHOLD else 0
    final_period = period >= MONTHLY_TOTAL_PERIODS
    sat_exit_final = bool(SAT_EXIT_AT_FINAL and final_period and sat_new <= SAT_EXIT_THRESHOLD)
    sat_exit = sat_low_streak >= SAT_EXIT_STREAK or sat_exit_final

    game_over = complaint_exit or sat_exit or bankrupt
    if complaint_exit:
        end_reason = ("投诉超限被清退出校园市场"
                      + ("（满意度同时跌破弃用线）" if sat_exit else ""))
    elif sat_exit:
        if sat_low_streak >= SAT_EXIT_STREAK:
            end_reason = (f"满意度连续 {SAT_EXIT_STREAK} 期不高于 {SAT_EXIT_THRESHOLD:.0f} 分，"
                          "学生集体弃用，驿站失去经营资格")
        else:
            end_reason = (f"期末清算：第 {period} 期满意度仅 {sat_new:.1f} 分（≤{SAT_EXIT_THRESHOLD:.0f}），"
                          "学生集体弃用，未获续约资格")
    elif bankrupt:
        end_reason = (f"连续 {BANKRUPTCY_LOSS_PERIODS} 期亏损、现金流断裂，无法垫付刚性固定成本，被迫停业退出"
                      + ("（资不抵债）" if total_profit_new < 0 else ""))
    else:
        end_reason = ""

    # ---------- 7. 消费者剩余（按月折算）----------
    unit_storage = storage_rate * STORAGE_FEE_BILL_RATIO          # 保管费期望每件成本（与学生同口径计收）
    unit_ad = AD_NUISANCE_PER_PIECE[ad_idx]                                # 广告侵扰每件感知成本
    student_paid = time_cost + unit_storage + unit_ad       # 学生实际承担的每件成本
    unit_cs = max(0.0, DEMAND_INTERCEPT - student_paid) / 2.0   # 0.5×(2.0-支付) 的每件剩余
    cs_period = unit_cs * Q_period

    # ---------- 8. 客观分（财务30 + 消费者剩余20，梯度制）----------
    # 财务决策 30 分：按盈利水平与快递商留存分档，保本/亏损不再直接给高档分
    if channel_crash:
        score_finance = 0                     # Q=0 渠道塌陷：当期客观分 0
        score_cs = 0
    elif survive_ratio < 0.5:
        score_finance = 10                    # 快递商批量退出，渠道坍塌
    elif profit_period >= 0:
        score_finance = 30                    # 盈利且渠道稳定
    elif profit_period >= -FINANCE_LOSS_TOLERANCE:
        score_finance = 20                    # 小幅亏损 / 保本边缘
    else:
        score_finance = 10                    # 严重亏损

    if not channel_crash:
        cs_ratio = cs_period / CS_STABLE_PERIOD
        if cs_ratio >= 0.8:
            score_cs = 20
        elif cs_ratio >= 0.5:
            score_cs = 12
        elif cs_ratio >= 0.2:
            score_cs = 6
        else:
            score_cs = 2
    score_objective = score_finance + score_cs

    # ---------- 9. 快递柜双轨模块解锁 ----------
    unlock_status = None
    if period >= CABINET_UNLOCK_PERIOD and device_level == "高":
        unlock_status = "✅ 快递柜双轨模块已解锁：高投入设备支撑全流程自动化"

    # ---------- 10. 经营数据明细表 ----------
    monitor_status = "⚠️预警" if is_warning else ""
    monitor_status += "🔴约谈整改" if need_rectify else ""
    monitor_status = monitor_status or "正常"
    _crash_c_txt = f"，崩塌×{CRASH_COMPLAINT_MULT:.1f}" if crash else ""
    _crash_d_txt = f"；已进入口碑崩塌区，不满×{CRASH_DISSAT_MULT:.1f}" if crash else ""
    _noact_c_txt = f"，低迷未改善×{noaction_c_mult:.1f}" if noaction_c_mult > 1 else ""
    _noact_d_txt = f"；低迷期未做改善动作，不满再×{noaction_d_mult:.1f}" if noaction_d_mult > 1 else ""
    _chan_txt = ""
    if channel_crash:
        _chan_txt = "\n【渠道塌陷】Q=0：满意度按 45 封顶，投诉按 40 起底加档位投诉，派费与保管费收入为 0，当期客观分与消费者剩余记 0"
    if channel_crash:
        _complaint_line = f"本期投诉：{new_complaint:.0f} 起（渠道塌陷 40 起底＋员工{cc_staff:.0f}＋设备{cc_device:.0f}＋广告{cc_ad:.0f}＋保管{cc_storage:.0f}）"
    else:
        _complaint_line = f"本期投诉：{new_complaint:.0f} 起（基础{COMPLAINT_BASE:.0f}＋员工{cc_staff:.0f}＋设备{cc_device:.0f}＋广告{cc_ad:.0f}＋保管{cc_storage:.0f}{_crash_c_txt}{_noact_c_txt}）"
    table_text = f"""==== 第{period}期（第{period}个月）经营数据 ====
【周期口径】1期 = 1个月 = {DAYS_PER_PERIOD}天｜学生需求 q_D = min((2.0-c)/0.0005×f, 3500)，驿站供给 q_s = 4000×s，成交 q = min(q_D, q_s)
日均件量 {Q_daily:.0f} 件 → 月快件 {Q_period:.0f} 件（学生成本 c={student_cost_c:.3f} 元/件，需求乘数 f={demand_factor:.2f} 由上一期满意度 {student_satisfaction:.1f} 折算，首期中立为1.00；日需求上限 3500 件）
投入等级：员工{staff_level}（{staff_cost_month:.0f}元/期）、设备{device_level}（{device_cost_month:.0f}元/期，取件 {pickup_minutes:.1f} 分钟）
增收等级：保管费{storage_level}档（{storage_rate:.2f}元/件，按件量{STORAGE_FEE_BILL_RATIO:.0%}固定计收，与设备档脱钩）、广告{ad_level}档（{ad_income:.0f}元/期）
错件率：{error_rate:.0%}｜服务质量：{service_quality:.0f}分｜平均取件耗时：{pickup_minutes:.1f}分钟
不满意度：{dissat_total:.0%}（短板口径：最差项{dissat_worst:.0%}全额＋其余{dissat_rest:.0%}打{DISSAT_WORST_WEIGHT:.0%}折{_crash_d_txt}{_noact_d_txt}）
{_complaint_line}
学生取件时间成本：{time_cost:.2f}元/件（{pickup_minutes:.1f}分钟×{TIME_VALUE_PER_MIN:.1f}元/分钟）
—— 收入 ——
派费收入：{fee_income:.0f}元｜保管费收入：{storage_income:.0f}元｜广告收入：{ad_income:.0f}元
合计月收入：{income_period:.0f}元
—— 成本 ——
基础固定成本（场地/水电/值守）：{F_PERIOD:.0f}元｜固定工资：{WAGE_PER_PERIOD:.0f}元/期
员工投入：{staff_cost_month:.0f}元｜设备投入：{device_cost_month:.0f}元
合计月成本：{run_cost_period:.0f}元
—— 结果 ——
驿站本期（月）利润：{profit_period:.0f}元（连续亏损 {consec_loss_new} 期）
学生满意度：{sat_new:.1f}（上期{student_satisfaction:.1f}，变化{sat_change:+.1f}；连续低位 {sat_low_streak}/{SAT_EXIT_STREAK} 期）
累计投诉：{cum_complaint_new:.0f} 起
消费者剩余：{cs_period:.0f}元/月
监管状态：{monitor_status}{_chan_txt}"""

    return {
        "merchant_price": merchant_price,
        # 新版字段（按月口径）
        "Q_daily": Q_daily,
        "Q_period": Q_period,
        "profit_period": profit_period,
        "cs_period": cs_period,
        "income_period": income_period,
        "cost_period": run_cost_period,
        "service_quality": service_quality,
        "pickup_minutes": pickup_minutes,
        "total_profit_new": total_profit_new,
        # 兼容旧字段名（app/agents 早期版本引用）
        "Q_after": Q_period,
        "profit_station_day": profit_period,
        "cs_day": cs_period,
        # 通用指标
        "merchant_unit_profit": merchant_unit_profit,
        "merchant_survive_ratio": survive_ratio,
        "sat_new": sat_new,
        "sat_change": sat_change,
        "new_complaint": new_complaint,
        "cum_complaint_new": cum_complaint_new,
        "time_cost": time_cost,
        "error_rate": error_rate,
        "staff_level": staff_level,
        "device_level": device_level,
        "staff_cost_period": staff_cost_month,
        "device_cost_period": device_cost_month,
        "ad_level": ad_level,
        "ad_income": ad_income,
        "storage_level": storage_level,
        "storage_rate": storage_rate,
        "storage_bill_ratio": STORAGE_FEE_BILL_RATIO,
        "storage_fee_period": storage_income,
        "storage_income": storage_income,
        "student_cost_c": student_cost_c,
        "q_demand": q_demand,
        "q_supply": q_supply,
        "c_staff": cc_staff, "c_device": cc_device, "c_ad": cc_ad, "c_storage": cc_storage,
        "d_staff": d_staff, "d_device": d_device, "d_ad": d_ad, "d_storage": d_storage,
        "dissat_total": dissat_total,
        "dissat_worst": dissat_worst,
        "dissat_rest": dissat_rest,
        "crash": bool(crash or channel_crash),   # Q=0 渠道塌陷期也按崩塌口径输出
        "channel_crash": channel_crash,
        "score_finance": score_finance,
        "score_cs": score_cs,
        "score_objective": score_objective,
        "table_text": table_text,
        "unlock_status": unlock_status,
        "demand_factor": demand_factor,
        "is_warning": is_warning,
        "need_rectify": need_rectify,
        "game_over": game_over,
        "consec_loss": consec_loss_new,
        "bankrupt": bankrupt,
        "sat_low_streak": sat_low_streak,
        "sat_exit": sat_exit,
        "sat_exit_final": sat_exit_final,
        "has_action": has_action,
        "crisis_tier": crisis_tier,
        "noaction_tier": noaction_tier,
        "reg_pressure_tier": reg_pressure_tier,
        "noaction_d_mult": noaction_d_mult,
        "noaction_c_mult": noaction_c_mult,
        "end_reason": end_reason,
        "period": period,
    }
#（注：内容由AI生成）

