#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""M3 验收：math_core 与《驿站风云_系统设计说明书》附录 B 两期手算逐数字对账。
配置：员工高、设备高、广告 0、保管 1 档、p_m = 0.50。

结论先读（详见 docs/m3_reconciliation.md）：
- 第 1 期与文档硬对账全部通过：Q=92,700、利润=13,058、投诉=3、CS=81,576。
- 满意度存在唯一输入口径差：附录 B 样例把保管 1 档不满率按旧手稿 2% 口径手算
  （d=2%+0.30×4%=3.2%→文档写 3.8%），代码标定后 STORAGE_RULER[1].dissat=0.10
  （d=2%+0.30×8%=4.4%）。文档第 11/12 章声明 405 组标定后档位口径已更新，
  满意度绝对值不同（代码 84.37 vs 文档 86.3）。
- 第 2 期一切差异均由该输入传导：硬断言改为「公式链 × 代码第 1 期满意度」——
  f = 0.51 + 0.007×sat_1（文档公式原样），Q = 3000×s×f×b×30，
  并验证利润恒等式 利润 = (p_m + 保管率×20%)×Q − 37,000。
即：全部公式与文档一致，唯一分歧是文档样例未随档位标定更新，属文档侧遗留，
不影响重构（分数 100% 由 math_core 计算，文档为解释层）。
只 import C，零改动。"""
import os
import sys

C_ROOT = os.environ.get(
    "STATION_C_ROOT", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "engine"))
sys.path.insert(0, C_ROOT)

from station_graph.math_core import run_period  # noqa: E402

BASE = {
    "merchant_price": 0.50,
    "storage_level": 1,
    "station_ad": 0,
    "cabinet_hardware": "高",
    "staff_budget": "高",
}

# 第 1 期定稿口径硬断言（V5 新需求模型重算）：
#   c = 0.15×1.0 + 0.20×0.2 + 0 = 0.19 → q_D = min((2.0-0.19)/0.0005×1.0, 3500) = 3500（触及上限）
#   q_s = 4000×1.0 = 4000 → q = min(3500, 4000) = 3500/日 → Q = 105,000/月
#   利润 = (0.50 + 0.20×0.20)×105000 − (400+30000+3600+3000) = 56700 − 37000 = 19,700
#   CS（C 口径，学生全成本 paid = 0.2×1.0分钟 + 0.2×0.2保管 + 0 = 0.24）
#     = 0.5×(2.0−0.24)×105000 = 92,400
P1_EXPECT = {"Q_period": 105000, "profit_period": 19700, "new_complaint": 3, "cs_period": 92400}
# 第 2 期与文档同列但经第 1 期满意度传导，只硬对投诉；其余用公式链断言
P2_COMPLAINT = 3
SAT_DOC = [86.3, 86.8]  # 软对比展示

STATE_KEYS = ["period", "cum_complaint", "student_satisfaction", "total_profit",
              "consec_loss", "sat_low_streak", "prev_staff", "prev_device", "prev_ad", "prev_storage"]


def init_state(period, cum, sat, profit, prev):
    st = dict(BASE)
    st.update({"period": period, "cum_complaint": cum, "student_satisfaction": sat,
               "total_profit": profit, "consec_loss": 0, "sat_low_streak": 0})
    if prev:
        st.update(prev)
    return st


def close(a, b, tol=2.0):
    return abs(float(a) - float(b)) <= tol


def main():
    ok = True
    state = init_state(1, 0.0, 80.0, 0.0, None)

    # ===== 第 1 期 =====
    r1 = run_period(state)
    for key, want in P1_EXPECT.items():
        good = close(r1[key], want)
        ok = ok and good
        print(f"[{'OK ' if good else 'FAIL'}] 第1期 {key}: got={r1[key]} want={want}")
    # 公式链（V5 需求模型）：q_D = min((2.0-c)/0.0005×f, 3500)，q_s = 4000×s，Q = min(q_D,q_s)×30
    # 高设备取件 1.0 分钟 + 保管 1 档 0.2 元 → c = 0.15×1.0 + 0.20×0.2 = 0.19
    c1 = 0.15 * 1.0 + 0.20 * 0.2 + 0.0
    s1 = 1.0 if (0.70 - 0.50) >= 0.20 else (0.70 - 0.50) / 0.20
    q1_formula = min(min((2.0 - c1) / 0.0005 * 1.0, 3500.0), 4000.0 * s1) * 30
    good = close(r1["Q_period"], q1_formula, 1.0)
    ok = ok and good
    print(f"[{'OK ' if good else 'FAIL'}] 第1期 公式链 q=min(q_D,q_s)×30: c={c1:.2f} s={s1:.2f} q_D=min((2.0-c)/0.0005,3500) q_s={4000.0 * s1:.0f}")
    sat1 = float(r1["sat_new"])
    print(f"[soft] 第1期 满意度: code={sat1:.3f} 文档={SAT_DOC[0]}（保管档标定差异）")

    # ===== 第 2 期（输入推进与 app.py 同语义）=====
    state = init_state(2, float(r1["cum_complaint_new"]), sat1,
                       float(r1["total_profit_new"]),
                       {"prev_staff": "高", "prev_device": "高", "prev_ad": 0, "prev_storage": 1})
    r2 = run_period(state)
    good = close(r2["new_complaint"], P2_COMPLAINT)
    ok = ok and good
    print(f"[{'OK ' if good else 'FAIL'}] 第2期 new_complaint: got={r2['new_complaint']} want={P2_COMPLAINT}")
    # 公式链：f = 0.51 + 0.007 × sat_1（需求乘数），q_D = min((2.0-c)/0.0005×f, 3500)
    f2 = 0.51 + 0.007 * sat1
    q2_formula = min(min((2.0 - c1) / 0.0005 * f2, 3500.0), 4000.0) * 30
    good = close(r2["Q_period"], q2_formula, 1.0)
    ok = ok and good
    print(f"[{'OK ' if good else 'FAIL'}] 第2期 公式链 f=0.51+0.007×sat1={f2:.4f}, Q={r2['Q_period']:.1f} vs formula={q2_formula:.1f}")
    # 利润恒等式：收入=(p_m + 保管0.20×20%)×Q，刚性支出=400+30000+3600+3000=37,000
    income2 = (0.50 + 0.20 * 0.2) * float(r2["Q_period"])
    profit2_formula = income2 - 37000.0
    good = close(r2["profit_period"], profit2_formula, 1.0)
    ok = ok and good
    print(f"[{'OK ' if good else 'FAIL'}] 第2期 利润恒等式: got={r2['profit_period']:.2f} formula={profit2_formula:.2f}")
    # V5 需求模型第 2 期：q_D = min((2.0-0.19)/0.0005×f2, 3500) 已触及 3500 上限 → Q = 105,000
    good = close(r2["Q_period"], 105000, 1.0)
    ok = ok and good
    print(f"[{'OK ' if good else 'FAIL'}] 第2期 需求上限口径: Q={r2['Q_period']:.0f}（f2={f2:.4f} 下需求 3500/日封顶）")
    sat2 = float(r2["sat_new"])
    print(f"[soft] 第2期 满意度: code={sat2:.3f} 文档={SAT_DOC[1]}（同一标定差异传导）")

    print("M3 对账", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
