/* 速查手册 mock 数据 · test-only
   仅在 ?mock=1 或内核 API 不可达时使用；结构照契约 GET /api/station/manual。
   文案与数值取自 C 的 config.py + knowledge.py（出局线表、档位速查表、硬规则五条、关键参数）。 */
window.__STATION_MOCK_MANUAL = {
  exit_lines: [
    { line: "投诉清退", condition: "累计投诉达到 140 起（预警 50 / 约谈 100）" },
    { line: "学生弃用", condition: "满意度连续 2 期不高于 20 分，或第 7 期不高于 20 分" },
    { line: "现金流断裂", condition: "连续 3 期亏损" }
  ],
  tier_table: {
    head: ["档", "员工", "设备", "广告", "保管费"],
    rows: [
      ["低/0", "0 元 · 错件 12% · 服务 65", "0 元 · 取件 5 分钟 · 需求 1.000", "0 元 · 不满 2%", "0.00 元/件 · 不满 2%"],
      ["中/1", "1,200 元 · 错件 7% · 服务 80", "1,600 元 · 取件 3 分钟 · 需求 1.015", "200 元 · 不满 4%", "0.20 元/件 · 不满 10%"],
      ["高/2", "3,600 元 · 错件 3% · 服务 90", "3,000 元 · 取件 1 分钟 · 需求 1.030", "280 元 · 不满 7%", "0.50 元/件 · 不满 14%"]
    ]
  },
  hard_rules: [
    "快递商单件利润 = 0.70 减去结算单价：0.70 元是生死线，越过渠道归零；0.50 元附近是甜点价。",
    "先算保本：月固定成本约 30,400 元（场地水电 400 元 + 固定工资 30,000 元）叠加各档投入，保本件量 = 月成本 除以 单件收入。",
    "满意度低于 50 分当期口碑崩塌：不满率放大 1.3 倍、投诉量放大 1.5 倍、需求乘数再打折至 0.95。",
    "低迷期不作为加罚：50 到 60 分轻罚，低于 50 分加档，低于 30 分再加档；投诉越线仍不处置再各乘 1.10 或 1.20。",
    "设备档只能持平或升档，不能降档（历史最高档下限，新一局重置）；保管费按件量 20% 计收；学生时间成本 0.2 元每分钟。"
  ],
  key_params: [
    { group: "需求函数", items: ["按天定义：P = 2.0 - 0.0005Q，日均基础快件量 3,000 件", "月件量 = 日口径 30 天折算，满量约 90,000 件/月"] },
    { group: "生死线约束", items: ["快递商参与约束：结算单价逼近 0.70 元时上游批量退出", "违约成本：单件利润 = 1.00 - 0.30 - 结算单价"] },
    { group: "评分权重", items: ["利润 50% + 主观评价 50%", "主观四项：学生满意度 20 分、快递商留存 10 分、投诉控制 10 分、经营稳健 5 分（原始 45 分折算百分制）"] },
    { group: "周期与口径", items: ["1 期 = 1 个月 = 30 天", "前 6 期练习不评分，第 7 期出综合分", "期初满意度 80 分；满分线口径：达到基准利润即 100 分，超过不加分"] }
  ]
};

/* 剧情流程 mock · test-only：state 与两期 action 结果，数字取真实量级（月件量 9 万件、月利润 1 万到 3 万）。 */
window.__STATION_MOCK = {
  stateFresh: { started: false },
  stateStarted: {
    started: true, period: 1, sat: 80, cum_complaint: 0, total_profit: 0,
    consec_loss: 0, sat_low_streak: 0, device_floor: "低",
    terminated: false, final_round: false, history: []
  },
  llmStatus: { available: false, configured: true },
  actions: [
    {
      result: {
        Q_daily: 2955.0, Q_period: 88650, income_period: 40779.0, cost_period: 35200.0,
        profit_period: 5579.0, sat_new: 81.2, sat_change: 1.2, new_complaint: 2.0,
        cum_complaint_new: 2.0, total_profit_new: 5579.0,
        merchant_survive_ratio: 1.0, merchant_unit_profit: 0.2,
        demand_factor: 1.07, cs_period: 67100.0, error_rate: 0.07, pickup_minutes: 3.0,
        dissat_total: 0.09, staff_cost_period: 1200.0, device_cost_period: 1600.0,
        ad_income: 200.0, storage_income: 3546.0, service_quality: 80.0,
        is_warning: false, need_rectify: false, crash: false, game_over: false,
        consec_loss: 0, sat_low_streak: 0,
        feedback_courier: "结算单价留在甜点区，本期全量投放没有截流，渠道合作可以照常走。",
        feedback_student: "保管费每件收两毛，取件三分钟还算顺畅，意见集中在高峰期排队。",
        feedback_logistics: "本期新增投诉 2 起，累计远离监管线，继续按规经营即可。",
        coach_report: "#### 第 1 期复盘\n- **件量与利润**：月件量落在 9 万件量级，利润结构健康。\n- **满意度**：初始 80 分基础上小幅上行，口碑处于安全区。\n- **下一步**：保持单件收入覆盖月固定成本，先熟悉各档位的代价再调结构。",
        coach_recommend: "", coach_advice: "",
        judge_result: "", judge_reason: "开局稳健，定价与档位匹配，未见风险信号。",
        table_text: "", unlock_status: "", demand_factor: 1.07
      },
      state: { period: 2, sat: 81.2, cum_complaint: 2, total_profit: 5579, consec_loss: 0, sat_low_streak: 0, device_floor: "高", terminated: false, final_round: false }
    },
    {
      result: {
        Q_daily: 2880.0, Q_period: 86400, income_period: 46700.0, cost_period: 28600.0,
        profit_period: 18100.0, sat_new: 77.4, sat_change: -3.8, new_complaint: 5.0,
        cum_complaint_new: 7.0, total_profit_new: 23679.0,
        merchant_survive_ratio: 0.92, merchant_unit_profit: 0.1,
        demand_factor: 1.081, cs_period: 63400.0, error_rate: 0.12, pickup_minutes: 5.0,
        dissat_total: 0.14, staff_cost_period: 0.0, device_cost_period: 0.0,
        ad_income: 280.0, storage_income: 8640.0, service_quality: 65.0,
        is_warning: false, need_rectify: false, crash: false, game_over: false,
        consec_loss: 0, sat_low_streak: 0,
        feedback_courier: "结算单价逼近参与约束，部分网点开始分流，留存降到九成上下。",
        feedback_student: "保管费涨到五毛，取件排队变长，低档员工错件偏多，抱怨集中在取件体验。",
        feedback_logistics: "本期新增投诉 5 起，累计 7 起，仍在预警线以下，暂不介入。",
        coach_report: "#### 第 2 期复盘\n- **利润上行、口碑下行**：单期利润冲高，但满意度回落 3.8 分，属于典型的增收换不满。\n- **短板**：员工与设备双低档，错件率与取件耗时拖累体验。\n- **提醒**：投诉斜率抬头，增收档位不宜再叠。",
        coach_recommend: "", coach_advice: "",
        judge_result: "", judge_reason: "利润优先于口碑，短期有效，但投诉与不满在累积。",
        table_text: "", unlock_status: "", demand_factor: 1.081
      },
      state: { period: 3, sat: 77.4, cum_complaint: 7, total_profit: 23679, consec_loss: 0, sat_low_streak: 0, device_floor: "高", terminated: false, final_round: false }
    }
  ],
  finalScore: {
    final_score: 62.4, profit_score: 41.9, subj_score: 82.9,
    total_profit: 23679, sat_avg: 79.3, survive: 0.92, cum: 7,
    bench: 160000, terminated: false,
    breakdown: [
      { label: "累积利润得分", weight: "50%", value: "41.9 / 100", detail: "累计利润 23,679 元，基准 160,000 元，满意度折扣未触发" },
      { label: "主观评价得分", weight: "50%", value: "82.9 / 100", detail: "满意度 79.3 · 留存 92% · 投诉 7 起" }
    ]
  }
};

/* 课堂轮次 mock（?mock=1 的 2 秒轮询返回值）：默认 active；置 window.__mockRunStatus="closed"
   并提供 window.__mockResult 可模拟教师公布后的学生视图。 */
