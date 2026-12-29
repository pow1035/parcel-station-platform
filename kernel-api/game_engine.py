# -*- coding: utf-8 -*-
"""
kernel-api · 游戏会话引擎（跨期状态 + 终期评分内核）

语义逐行对照课程内核（只读副本位于 engine/station_graph/）：
- app.py L856-904   /action 的跨期变量更新与 history 追加
- app.py L823-859   设备档位约束（现改为 device_floor 棘轮：只能持平或升档）
- app.py L648-769   终期评分（利润 50% + 主观 50%）

平台化改动（2026-12 实训轮次改造）：
- 会话状态不再只活在内存：ENGINE 通过 journal 回调把每次跨期变更即时落盘到
  SQLite（school.student_states / submissions），刷新、换设备、重启都以数据库为准。
- 旧的全局排行榜（leaderboard.json）移除：成绩归属「轮次 + 学生」，由 school.scores
  表管理；终期评分数字 100% 仍由本模块 ScoreCalc 按课程公式算出。
- 自动出分入口（/finish、__final）移除：终期分只在教师「结束本轮实训并出分」的
  事务里统一计算并公布（评分公式不变，只是出分时机归教师控制）。

红线：分数 100% 来自 station_graph.math_core（经 GRAPH），LLM 输出只进 result 的
反馈字段；本模块不做任何改分逻辑，也不写 C 目录任何文件。
"""
import copy
import json
import math
import threading
from pathlib import Path

from station_graph.config import (
    SAT_INIT, MONTHLY_TOTAL_PERIODS,
    SUBJ_SAT_WEIGHT, SUBJ_SURVIVE_WEIGHT, SUBJ_COMPLAINT_WEIGHT, SUBJ_STABLE_WEIGHT,
    SUBJ_COMPLAINT_REF, SUBJ_SAT_REF,
    SCORE_PROFIT_WEIGHT, SCORE_SUBJECTIVE_WEIGHT,
    PROFIT_BENCH_REF, EXIT_SCORE_FINAL,
    PROFIT_BENCH_BAND_LOW, PROFIT_BENCH_BAND_HIGH,
    WARN_THRESHOLD, MEETING_THRESHOLD, TERMINATE_THRESHOLD,
    R, C_DELIVERY,
    sat_gate_factor, stable_score,
)

STAFF_LEVELS = ("低", "中", "高")
DEVICE_LEVELS = ("低", "中", "高")
DEVICE_RANK = {"低": 0, "中": 1, "高": 2}


class GameError(Exception):
    """业务校验错误：路由层转成 400 + {"detail": 中文原因}。"""


def fresh_state() -> dict:
    """跨期状态初值（对照 app.py L395-415 会话状态初始化）。"""
    return {
        "period": 1,
        "sat": SAT_INIT,
        "cum_complaint": 0.0,
        "total_profit": 0.0,
        "consec_loss": 0,
        "sat_low_streak": 0,
        "prev_staff": None,
        "prev_device": None,
        "prev_ad": 0,
        "prev_storage": 0,
        "history": [],
        "terminated": False,
        "device_floor": "低",     # 设备档棘轮：历史最高档（低/中/高），只能持平或升档
        "finished": False,
        "score_saved": False,
        "last_period": 0,
    }


def sanitize(obj):
    """保证 JSON 可序列化：非有限浮点转 None（默认 json.dumps 会把 NaN 写成非法 JSON）。"""
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: sanitize(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [sanitize(v) for v in obj]
    return obj


def game_context(st: dict) -> dict:
    """只读经营快照（聊天上下文用），口径对照 app.py _game_ctx（L207-256）。
    数值已格式化为展示串；白名单过滤在 chat_bot.game_snapshot。
    只读：不修改 st，也不回写任何游戏状态。"""
    hist = st.get("history", [])
    params = hist[-1]["params"] if hist else {}
    r = hist[-1]["result"] if hist else {}
    p = int(st.get("last_period", 0) or 0)
    d_parts = {"员工": r.get("d_staff"), "设备": r.get("d_device"),
               "广告": r.get("d_ad"), "保管费": r.get("d_storage")}
    worst = max(d_parts, key=lambda k: float(d_parts.get(k) or 0)) if r else "—"
    traj_lines = []
    for item in hist[-3:]:
        rr = item["result"]
        traj_lines.append(
            f"第{item['period']}期: p_m={item['params']['p_m']:.2f} 保管{item['params']['storage']} "
            f"广告{item['params']['A']} 设备{item['params']['H']} 员工{item['params']['S']} → "
            f"利润{rr['profit_period']:,.0f}元 满意度{rr['sat_new']:.1f} "
            f"留存{rr['merchant_survive_ratio']:.0%} 投诉{rr['new_complaint']:.0f}起")
    return {
        "period": f"第 {p} 期（已结算），当前正在决策第 {st.get('period', 1)} 期" if p else "尚未开始经营",
        "p_m": f"{params.get('p_m', 0.5):.2f} 元/件" if params else "未定",
        "storage": f"{params.get('storage', 0)} 档" if params else "未定",
        "ad": f"{params.get('A', 0)} 档" if params else "未定",
        "device": params.get("H", "—"), "staff": params.get("S", "—"),
        "unit_profit": f"{r.get('merchant_unit_profit', R - C_DELIVERY - params.get('p_m', 0.5)):.3f} 元",
        "retention": f"{r.get('merchant_survive_ratio', 1.0):.0%}",
        "q_m": f"{r.get('Q_period', 0):,.0f} 件",
        "sat": f"{st.get('sat', SAT_INIT):.1f} 分",
        "new_complaint": f"{r.get('new_complaint', 0):,.0f} 起",
        "cum_complaint": f"{st.get('cum_complaint', 0.0):,.0f} 起",
        "dissat": f"{r.get('dissat_total', 0):.0%}",
        "d_worst": worst,
        "warn_line": f"{WARN_THRESHOLD:.0f} 起", "meet_line": f"{MEETING_THRESHOLD:.0f} 起",
        "exit_line": f"{TERMINATE_THRESHOLD:.0f} 起",
        "sat_low_streak": f"{int(st.get('sat_low_streak', 0) or 0)} 期",
        "total_profit": f"{st.get('total_profit', 0.0):,.0f} 元",
        "trajectory": "\n".join(traj_lines) if traj_lines else "",
    }


class ScoreCalc:
    """终期评分内核（对照 app.py L648-769，逐公式一致）。

    只做纯计算，不落盘：教师统一结算在 school.close_run 的事务里调用，
    单个学生的分数同样出自这里，保证「出分口径全站只有一份」。
    """

    @staticmethod
    def bench_from_profits(profits) -> float:
        """班级相对基准带：B = min(18万, max(16万, 全班最高存活利润))。"""
        best = max([float(p) for p in profits] or [0.0])
        return min(PROFIT_BENCH_BAND_HIGH, max(PROFIT_BENCH_BAND_LOW, best))

    @staticmethod
    def total_profit_of(st: dict) -> float:
        return float((st or {}).get("total_profit", 0.0) or 0.0)

    @staticmethod
    def is_done(st: dict) -> bool:
        st = st or {}
        return bool(st.get("finished")) or bool(st.get("terminated")) or \
            int(st.get("period", 1)) > MONTHLY_TOTAL_PERIODS

    @staticmethod
    def finish_from_state(st: dict, bench: float = 0.0) -> dict:
        """按终期口径算一个学生：返回成绩明细 dict（不落盘、不排名）。

        bench 传 0 时回落到基准带下限（本地单人调试口径）；教师统一结算
        必须先算全班基准再逐个传入，与课程文档「全班统一结算同一基准」一致。
        """
        st = st or {}
        if not st.get("history"):
            raise GameError("还没有任何经营记录，先完成至少一期行动再生成终期成绩")
        final_round = int(st.get("period", 1)) > MONTHLY_TOTAL_PERIODS
        if not (final_round or st.get("terminated")):
            raise GameError(f"经营尚未结束：完成全部 {MONTHLY_TOTAL_PERIODS} 期或出局后才能生成终期成绩")

        profit_total = float(st.get("total_profit", 0.0) or 0.0)
        if float(bench or 0) > 0:
            base = float(bench)
            base = min(PROFIT_BENCH_BAND_HIGH, max(PROFIT_BENCH_BAND_LOW, base))
        else:
            base = PROFIT_BENCH_REF                     # 暂定 = 基准带下限 16 万
        denom = max(base, 1.0)

        results = [h.get("result", {}) for h in st["history"]]
        sat_avg = (sum(float(r.get("sat_new", 0.0)) for r in results) / len(results)
                   if results else float(st.get("sat", SAT_INIT)))
        last = results[-1] if results else {}
        survive = float(last.get("merchant_survive_ratio", 0.0) or 0.0)
        cum = float(st.get("cum_complaint", 0.0) or 0.0)
        exited = bool(st.get("terminated"))

        # ---- 主观分（app.py L664-677）----
        subj_sat = SUBJ_SAT_WEIGHT * max(0.0, min(1.0, sat_avg / SUBJ_SAT_REF))
        subj_survive = SUBJ_SURVIVE_WEIGHT * max(0.0, min(1.0, survive))
        subj_complaint = SUBJ_COMPLAINT_WEIGHT * max(0.0, min(1.0, 1.0 - cum / SUBJ_COMPLAINT_REF))
        # 经营稳健（课程文档口径）：无亏损 5；1 次亏损且连亏≤1 → 4；亏损≤2 且连亏≤2 → 3；更差递减
        _profits = [float(r.get("profit_period", 0) or 0) for r in results]
        _loss_periods = sum(1 for p in _profits if p < 0)
        _max_consec = _cur = 0
        for p in _profits:
            _cur = _cur + 1 if p < 0 else 0
            _max_consec = max(_max_consec, _cur)
        subj_stable = 0.0 if exited else stable_score(_loss_periods, _max_consec)
        subj_raw = subj_sat + subj_survive + subj_complaint + subj_stable
        subj_full = SUBJ_SAT_WEIGHT + SUBJ_SURVIVE_WEIGHT + SUBJ_COMPLAINT_WEIGHT + SUBJ_STABLE_WEIGHT
        subj_score = subj_raw / subj_full * 100.0

        # ---- 利润分：相对基准 + 满意度折扣（app.py L679-685）----
        profit_score_raw = max(0.0, min(100.0, profit_total / denom * 100.0))
        gate_factor_v = sat_gate_factor(sat_avg)
        profit_score = profit_score_raw * gate_factor_v
        final_raw = profit_score * SCORE_PROFIT_WEIGHT + subj_score * SCORE_SUBJECTIVE_WEIGHT
        final_score = EXIT_SCORE_FINAL if exited else final_raw

        return {
            "periods": len(results),
            "final_score": round(final_score, 1),
            "profit_score": round(profit_score, 1),
            "profit_score_raw": round(profit_score_raw, 1),
            "subj_score": round(subj_score, 1),
            "sat_gate_factor": gate_factor_v,
            "sat_avg": round(sat_avg, 2),
            "survive": round(survive, 4),
            "cum": round(cum, 2),
            "bench": round(denom, 2),
            "terminated": exited,
            "total_profit": round(profit_total, 2),
            "loss_periods": _loss_periods,
            "max_consec_loss": _max_consec,
        }


class GameEngine:
    """按 uid 隔离的内存态游戏会话；每次跨期变更经 journal 回调落盘。"""

    def __init__(self, data_dir: Path, journal=None):
        self._lock = threading.RLock()
        self._states: dict[str, dict] = {}
        # 本期结算前的状态快照：模型调用失败时整期回滚，不留半期脏数据
        self._snapshots: dict[str, dict] = {}
        # journal(uid, state, executed_period|None, params|None, result|None)
        # 路由层注入：把状态与提交写进 SQLite（school.student_states / submissions）
        self._journal = journal

    # ---------- 会话状态 ----------
    def raw_state(self, uid: str):
        with self._lock:
            return self._states.get(uid)

    def adopt(self, uid: str, st: dict) -> None:
        """从持久层恢复会话：仅当内存缺失时收养（重启/换设备同一口径）。
        不触发 journal（磁盘上本来就是这份状态）。"""
        if not isinstance(st, dict) or "history" not in st:
            return
        with self._lock:
            if self._states.get(uid) is None:
                self._states[uid] = st

    def reset(self, uid: str) -> None:
        """清空会话游戏状态。生产路径学生被禁止调用（进度归平台管理）；
        本地开发（头直连）仍可用，落盘同步走 journal。"""
        with self._lock:
            st = fresh_state()
            self._states[uid] = st
            self._snapshots.pop(uid, None)
            self._commit(uid, st, None, None, None)

    def state_view(self, uid: str) -> dict:
        with self._lock:
            st = self._states.get(uid)
        if st is None:
            # 空会话给全套初值占位（前端首屏渲染需要确定字段）；不落盘
            base = fresh_state()
            base["started"] = False
            base.pop("history", None)
            return base
        return self.public_state(st)

    def public_state(self, st: dict) -> dict:
        return {
            "started": bool(st["history"]),
            "period": st["period"],
            "sat": st["sat"],
            "cum_complaint": st["cum_complaint"],
            "total_profit": st["total_profit"],
            "consec_loss": st["consec_loss"],
            "sat_low_streak": st["sat_low_streak"],
            # 设备档棘轮（历史最高档下限）：前端据此禁用低于历史最高档的选项
            "device_floor": st["device_floor"],
            "terminated": st["terminated"],
            "final_round": st["period"] > MONTHLY_TOTAL_PERIODS,
            "last_period": st["last_period"],
            "finished": st["finished"],
            "score_saved": st["score_saved"],
            # 上期档位（供前端判定升/降档提示；更新语义对照 app.py L886-890）
            "prev_staff": st["prev_staff"],
            "prev_device": st["prev_device"],
            "prev_ad": st["prev_ad"],
            "prev_storage": st["prev_storage"],
            "history": st["history"],
        }

    def rollback_last(self, uid: str) -> dict:
        """撤销上一次 action 的全部写入（模型调用失败时用，保证不留半期脏数据）。"""
        with self._lock:
            snap = self._snapshots.get(uid)
            if snap is None:
                return self.state_view(uid)
            self._states[uid] = snap
            self._snapshots.pop(uid, None)
            self._commit(uid, snap, None, None, None)
            return self.public_state(snap)

    def history(self, uid: str) -> list:
        with self._lock:
            st = self._states.get(uid)
            return list(st["history"]) if st else []

    def _commit(self, uid: str, st: dict, executed_period, params, result) -> None:
        """跨期变更的统一出口：内存与 SQLite 必须同笔生效（journal 注入）。"""
        if self._journal is not None:
            try:
                self._journal(uid, st, executed_period, params, result)
            except Exception as e:                  # 落盘失败不得中断结算本身
                print(f"[journal] 落盘失败：{type(e).__name__}: {e}")

    # ---------- /action（对照 app.py L856-904） ----------
    def action(self, uid: str, params: dict):
        """同步执行一期：GRAPH.invoke + 跨期更新 + journal 落盘。
        调用方应放线程池执行。返回 (result, public_state)。校验失败抛 GameError。"""
        with self._lock:
            st = self._states.get(uid)
            if st is None:
                st = fresh_state()
                self._states[uid] = st
            self._snapshots[uid] = copy.deepcopy(st)

            if st["finished"]:
                raise GameError("本局成绩已生成，请先重置会话再开启新一局")
            if st["terminated"]:
                raise GameError("本局已出局结束，无法继续行动；请先生成终期成绩或重置会话开启新一局")
            if st["period"] > MONTHLY_TOTAL_PERIODS:
                raise GameError(f"全部 {MONTHLY_TOTAL_PERIODS} 期已结算完毕，无法继续行动；"
                                f"请先生成终期成绩或重置会话开启新一局")

            # ---- 参数校验（对应 C 表单控件取值域）----
            staff_budget = str(params.get("staff_budget", ""))
            cabinet_hardware = str(params.get("cabinet_hardware", ""))
            if staff_budget not in STAFF_LEVELS:
                raise GameError("staff_budget 必须是 低、中、高 之一")
            if cabinet_hardware not in DEVICE_LEVELS:
                raise GameError("cabinet_hardware 必须是 低、中、高 之一")
            try:
                station_ad = int(params.get("station_ad"))
            except (TypeError, ValueError):
                raise GameError("station_ad 必须是 0、1 或 2")
            try:
                storage_level = int(params.get("storage_level"))
            except (TypeError, ValueError):
                raise GameError("storage_level 必须是 0、1 或 2")
            if station_ad not in (0, 1, 2):
                raise GameError("station_ad 必须是 0、1 或 2")
            if storage_level not in (0, 1, 2):
                raise GameError("storage_level 必须是 0、1 或 2")
            try:
                merchant_price = float(params.get("merchant_price"))
            except (TypeError, ValueError):
                raise GameError("merchant_price 必须是 0.3 到 0.9 之间的数字")
            if not (0.3 <= merchant_price <= 0.9):
                raise GameError("merchant_price 需在 0.3 到 0.9 元之间（快递商结算单价）")

            # ---- 设备档棘轮（历史最高档下限）：只能持平或升档，不能降档 ----
            # （替代旧 device_lock_low 布尔锁：布尔锁只锁单期，跨期回退拦不住）
            floor = str(st.get("device_floor", "低"))
            if DEVICE_RANK[cabinet_hardware] < DEVICE_RANK[floor]:
                raise GameError(
                    f"设备投入只能持平或升档：历史最高档为「{floor}」，不能再回"
                    f"{'低' if cabinet_hardware == '低' else cabinet_hardware}档；开始新一局才会重置")
            executed_period = int(st["period"])
            if DEVICE_RANK[cabinet_hardware] > DEVICE_RANK[floor]:
                st["device_floor"] = cabinet_hardware   # 选更高档即抬高下限

            # ---- initial_state 组装（app.py L860-876 逐字段一致）----
            initial_state = {
                "merchant_price": float(merchant_price),
                "storage_level": int(storage_level),
                "station_ad": int(station_ad),
                "cabinet_hardware": str(cabinet_hardware),
                "staff_budget": str(staff_budget),
                "period": executed_period,
                "cum_complaint": float(st["cum_complaint"]),
                "student_satisfaction": float(st["sat"]),
                "total_profit": float(st["total_profit"]),
                "consec_loss": int(st.get("consec_loss", 0)),
                "sat_low_streak": int(st.get("sat_low_streak", 0)),
                "prev_staff": st.get("prev_staff"),
                "prev_device": st.get("prev_device"),
                "prev_ad": st.get("prev_ad"),
                "prev_storage": st.get("prev_storage"),
            }

            from station_graph.graph import GRAPH   # 延迟导入，锁内同步执行
            result = GRAPH.invoke(initial_state)

            # ---- 跨期变量更新（app.py L880-903 逐行一致）----
            st["sat"] = float(result.get("sat_new", st["sat"]))
            st["cum_complaint"] = float(result.get("cum_complaint_new", st["cum_complaint"]))
            st["total_profit"] = float(result.get("total_profit_new", st["total_profit"]))
            st["consec_loss"] = int(result.get("consec_loss", 0))
            st["sat_low_streak"] = int(result.get("sat_low_streak", 0))
            # 记录本期档位，供下一期判定升/降档动作
            st["prev_staff"] = str(staff_budget)
            st["prev_device"] = str(cabinet_hardware)
            st["prev_ad"] = int(station_ad)
            st["prev_storage"] = int(storage_level)
            if result.get("game_over"):
                st["terminated"] = True
            st["last_period"] = executed_period
            st["history"].append({
                "period": executed_period,
                "params": {
                    "p_m": float(merchant_price), "storage": int(storage_level),
                    "A": int(station_ad), "H": str(cabinet_hardware), "S": str(staff_budget),
                },
                "result": result,
            })
            st["period"] = executed_period + 1
            # 内存与 SQLite 同笔落盘（状态 + 本期提交记录）
            self._commit(uid, st, executed_period,
                         {"p_m": float(merchant_price), "storage": int(storage_level),
                          "A": int(station_ad), "H": str(cabinet_hardware),
                          "S": str(staff_budget)},
                         sanitize(result))
            return result, self.public_state(st)
