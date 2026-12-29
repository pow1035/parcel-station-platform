def __init__(self):
    # 基础全局存量变量（累积，跨期保留）
    self.satisfaction = 80.0  # 学生满意度(0~100，累积)，越高越好
    self.total_complaint = 0  # 累计投诉量
    self.total_profit = 0.0  # 驿站累计利润

    # 当期状态
    self.error_rate = 0.12  # 错件率 默认中档
    self.time_cost = 0.5  # 取件时间成本
    self.base_cost = 340  # 驿站基础固定成本
    self.week = 1
    self.game_over = False
    self.end_reason = ""

    # 监管阈值：累计投诉 ≥200 触发整改通知
    self.warn_complaint = 50  # 预警线（提前提醒）
    self.rectify_complaint = 150  # 整改触发线
    self.rectify_terminate = 400  # 终局兜底投诉阈值
    self.need_rectify = False  # 是否收到整改通知

    self._last_cost = 0.0  # 当期成本缓存（step 中更新）
    self._last_profit = 0.0  # 当期利润缓存（step 中更新）
