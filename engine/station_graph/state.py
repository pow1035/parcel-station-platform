# -*- coding: utf-8 -*-
"""
驿站风云 · LangGraph 状态定义
所有节点读写的字段都集中在这里，保证状态图类型安全。
"""
from typing import Optional, TypedDict


class StationState(TypedDict):
    # ===== 学生（玩家）每期输入参数 =====
    merchant_price: float      # 快递商结算单价 p_m（0.3~0.9元）
    storage_level: int         # 保管费档（0=0元/件 / 1=0.2元/件 / 2=0.5元/件）
    station_ad: int            # 广告投放强度 A（0/1/2）
    cabinet_hardware: str      # 硬件投入等级（低/中/高）
    staff_budget: str          # 人员预算等级（低/中/高）

    # ===== 跨期全局变量（自动带入下一期）=====
    period: int                # 当前期数 t
    cum_complaint: float       # 累计投诉量 C_total
    student_satisfaction: float  # 学生满意度 Sat（0~100）

    total_profit: Optional[float]   # 累计利润（跨期累加）
    consec_loss: Optional[int]       # 连续亏损期数（连续 3 期亏损 → 破产出局）
    sat_low_streak: Optional[int]    # 满意度连续低位期数（连续 2 期 ≤20 → 学生弃用出局）
    sat_exit: Optional[bool]         # 是否因满意度连续低迷出局
    bankrupt: Optional[bool]        # 是否因连续亏损破产出局
    end_reason: Optional[str]        # 出局原因（投诉退出 / 满意度弃用 / 破产）
    # 上期决策档位（用于判定本期升/降档动作，触发满意度回升）
    prev_staff: Optional[str]
    prev_device: Optional[str]
    prev_ad: Optional[int]
    prev_storage: Optional[int]

    # ===== 需求乘数（满意度滞后一期 → 内生需求）=====
    demand_factor: Optional[float]      # 本期需求乘数（由上一期满意度决定）

    # ===== 本期计算结果（math_core 输出，1期=1个月）=====
    is_warning: bool  # 新增
    need_rectify: bool
    game_over: Optional[bool]
    Q_daily: Optional[float]           # 日均快件量（按天口径，3000件/日基准）
    Q_period: Optional[float]          # 每期（月）快件量 = 日 × 30
    profit_period: Optional[float]     # 每期（月）利润
    cs_period: Optional[float]         # 每期（月）消费者剩余
    income_period: Optional[float]     # 每期（月）收入
    cost_period: Optional[float]       # 每期（月）成本
    total_profit_new: Optional[float]
    service_quality: Optional[float]   # 员工服务质量（65/80/90）
    pickup_minutes: Optional[float]    # 平均取件耗时（5.0/3.0/1.0分钟）
    staff_cost_period: Optional[float]
    device_cost_period: Optional[float]
    ad_level: Optional[int]
    ad_income: Optional[float]
    storage_level: Optional[int]
    storage_rate: Optional[float]      # 保管费率（元/件）
    storage_fee_period: Optional[float]  # 兼容字段：本期保管费收入（元/期）
    storage_income: Optional[float]
    c_staff: Optional[float]
    c_device: Optional[float]
    c_ad: Optional[float]
    c_storage: Optional[float]
    d_staff: Optional[float]            # 员工环节不满率（短板口径四分量之一）
    d_device: Optional[float]           # 设备环节不满率
    d_ad: Optional[float]               # 广告环节不满率
    d_storage: Optional[float]          # 保管费环节不满率
    dissat_total: Optional[float]       # 本期不满意度（短板口径）
    dissat_worst: Optional[float]       # 最差单项不满率
    dissat_rest: Optional[float]        # 其余三项不满率之和
    crash: Optional[bool]               # 是否已进入口碑崩塌区（满意度 ≤50，或 Q=0 渠道塌陷）
    channel_crash: Optional[bool]       # Q=0 渠道塌陷：需求或供给归零（满意度45封顶/投诉40起底/客观分0）
    q_demand: Optional[float]           # 学生日需求（3500 件/日封顶）
    q_supply: Optional[float]           # 驿站日供给 = 4000 × 快递商留存
    student_cost_c: Optional[float]     # 学生每件成本 c = 0.15×取件耗时 + 0.20×保管费率 + 广告侵扰
    has_action: Optional[bool]          # 本期是否做出改善动作（升档/撤增收）
    crisis_tier: Optional[int]          # 不作为罚档：0 无 / 1 (<50) / 2 (<30)
    noaction_tier: Optional[int]        # 不作为罚档（-1 无 / 0 = 50–60 轻罚 / 1 / 2）
    reg_pressure_tier: Optional[int]    # 监管压力档：0 未越线 / 1 过预警线 / 2 过约谈线
    noaction_d_mult: Optional[float]    # 不满率放大倍数（含监管压力）
    noaction_c_mult: Optional[float]    # 档位投诉放大倍数（含监管压力）
    device_bonus: Optional[float]       # 设备档需求加成
    storage_bill_ratio: Optional[float] # 保管费按件量计收比例
    sat_exit_final: Optional[bool]      # 期末清算是否判满意度弃用
    # 兼容旧字段名
    profit_station_day: Optional[float]
    merchant_unit_profit: Optional[float]
    merchant_survive_ratio: Optional[float]
    Q_after: Optional[float]
    sat_new: Optional[float]
    sat_change: Optional[float]
    new_complaint: Optional[float]
    cum_complaint_new: Optional[float]
    cs_day: Optional[float]
    time_cost: Optional[float]
    error_rate: Optional[float]
    score_finance: Optional[float]
    score_cs: Optional[float]
    score_objective: Optional[float]
    table_text: Optional[str]
    unlock_status: Optional[str]   # 快递柜双轨模块解锁提示

    # ===== 三方 Agent 反馈（并行节点输出）=====
    feedback_courier: Optional[str]
    feedback_student: Optional[str]
    feedback_logistics: Optional[str]

    # ===== AI 教练 / AI 裁判输出 =====
    coach_report: Optional[str]
    coach_recommend: Optional[str]     # 弱模块补学建议（网课要点 / 关系图）
    coach_advice: Optional[str]        # 每期简短点评建议（2~3 条）
    judge_result: Optional[str]       # 裁判原始输出（JSON 字符串，定性点评）
    subjective_score: Optional[float]  # 已弃用：主观分改由满意度/留存/投诉/稳健四项规则化计算（app 终期算）
    judge_reason: Optional[str]       # 裁判定性点评（不计分）
#（注：内容由AI生成）

