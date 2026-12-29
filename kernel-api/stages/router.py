# -*- coding: utf-8 -*-
"""
stages/router.py · 阶段一、阶段三、阶段四 FastAPI 路由

与现有阶段二（/state, /action, /story/*, /run/*）完全解耦，不触碰只读的 engine/station_graph。
用户状态保存在 school.db 的 stage_states 表中，按 (email, stage_key) 隔离。
所有计算与评分 100% 在后端完成。
"""
from __future__ import annotations

import copy
from typing import Any, Callable, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request

from stages.stage1 import (
    stage1_agents as s1a,
    stage1_config as s1c,
    stage1_engine as s1e,
    stage1_knowledge as s1k,
    stage1_scoring as s1s,
)
from stages.stage3 import (
    data as s3d,
    engine as s3e,
    knowledge_data as s3k,
    model as s3m,
)
from stages.stage4 import (
    stage4_config as s4c,
    stage4_engine as s4e,
    stage4_knowledge as s4k,
    stage4_scoring as s4s,
)

S4_REVIEW_CAUSES = [
    "组合配置失衡（筹码放错比例）",
    "执行能力不足（服务分或资金支撑不够）",
    "情景判断偏差（外部变化超出预期）",
    "纯粹运气不好（抽签不利）",
]


def _default_s1_state() -> Dict[str, Any]:
    return {
        "step": 1,
        "point": "D",
        "viewed_intel": [],
        "judge": {},
        "per_capita": 5.5,
        "diversion": 20.0,
        "probe": {
            "pc_source": "问卷",
            "dv_source": "走访",
            "error_band": s1c.ERROR_BAND_DEFAULT,
        },
        "device_tier": "标准",
        "staff": 5,
        "promo": 0.0,
        "ad": 0.0,
        "fee": 0.55,
        "finance_mode": "partner",
        "growth": {
            "choice": "自营复制",
            "reason": "",
            "multiple": s1c.ACQUIRE_DEFAULT_MULTIPLE,
        },
        "canvas": {m: "" for m in s1c.CANVAS_MODULES},
        "plan": "",
        "my_breakeven": None,
        "risks": ["", "", ""],
        "review": {"direction": "", "cause": "", "note": ""},
        "sim_count": 0,
        "result": None,
        "finance": None,
        "effective_result": None,
        "agents": None,
        "nego": {"rounds": 0, "history": []},
        "score": None,
        "debrief": None,
        "truth_result": None,
        "profile": None,
    }


def _default_s3_state() -> Dict[str, Any]:
    base = copy.deepcopy(s3d.BASELINE)
    return {
        "baseline": base,
        "diagnose": s3e.diagnose(base),
        "picks1": copy.deepcopy(s3d.DEFAULT_PICKS1),
        "picks2": copy.deepcopy(s3d.DEFAULT_PICKS2),
        "r1": None,
        "r2": None,
        "score": None,
        "ledger": s3e.build_ledger(base, None, None),
        "review": None,
        "report": None,
    }


def _default_s4_state(team_name: str = "") -> Dict[str, Any]:
    base = copy.deepcopy(s4c.BASE_BASELINE)
    if team_name:
        base["team_name"] = team_name
    return {
        "team_name": team_name or base["team_name"],
        "baseline": base,
        "scenario": "中性",
        "weights": {"维持": 35, "副业": 30, "扩张": 25, "退出": 10},
        "seed": s4c.SEED_DEFAULT,
        "my_cash": None,
        "review": {"cause": "", "note": "", "plan_b": "", "stop_line": ""},
        "swot": {c["key"]: "" for c in s4k.SWOT_CELLS},
        "pest": {c["key"]: "" for c in s4k.PEST_CELLS},
        "concl": {c["key"]: "" for c in s4k.CONCLUSION_QS},
        "settled": None,
        "cf": None,
        "knowledge_score": None,
        "score": None,
        "record": None,
    }


def _extract_stage2_baseline_for_s3(school_db: Any, email: str) -> Optional[Dict[str, Any]]:
    cur = school_db.current_run()
    if not cur:
        return None
    st = school_db.get_student_state(int(cur["id"]), email)
    if not st or not isinstance(st, dict):
        return None
    hist = st.get("history") or []
    if not hist:
        return None
    last = hist[-1] if isinstance(hist[-1], dict) else {}
    q_month = float(last.get("Q") or last.get("q") or 78000)
    daily_vol = max(400, min(8000, int(round(q_month / 30.0))))
    sat = float(last.get("satisfaction") or st.get("satisfaction") or 78.0)
    cum_comp = int(st.get("cum_complaints") or last.get("cum_complaints") or 62)
    last_comp = int(last.get("complaints") or 16)
    cum_profit = float(st.get("cum_profit") or last.get("cum_profit") or 62000.0)
    pay = float(last.get("fee") or last.get("p_m") or 0.55)
    raw = copy.deepcopy(s3d.BASELINE)
    raw.update({
        "dailyVolume": daily_vol,
        "satisfaction": round(max(10.0, min(100.0, sat)), 1),
        "cumComplaints": max(0, cum_comp),
        "lastComplaints": max(0, last_comp),
        "cumProfit": round(cum_profit, 2),
        "payPerPiece": round(max(0.40, min(0.75, pay)), 2),
        "fromStage2": True,
        "sourceNote": f"已自动衔接阶段二第 {len(hist)} 期经营快照（只读导入）",
    })
    return s3e.validate_baseline(raw)


def _extract_stage2_baseline_for_s4(school_db: Any, email: str, team_name: str) -> Optional[Dict[str, Any]]:
    cur = school_db.current_run()
    if not cur:
        return None
    st = school_db.get_student_state(int(cur["id"]), email)
    if not st or not isinstance(st, dict):
        return None
    hist = st.get("history") or []
    if not hist:
        return None
    last = hist[-1] if isinstance(hist[-1], dict) else {}
    rev_m = float(last.get("revenue") or 18333.0)
    cost_m = float(last.get("fixed_cost") or last.get("cost") or 10000.0)
    sat = float(last.get("satisfaction") or st.get("satisfaction") or 78.0)
    cum_profit = float(st.get("cum_profit") or 0.0)
    debt = max(0.0, min(30.0, round(max(0.0, -cum_profit / 10000.0) + 2.0, 1)))
    return {
        "team_name": team_name or "阶段二经营快照",
        "current_revenue": round(max(5.0, min(60.0, rev_m * 12.0 / 10000.0)), 1),
        "fixed_cost": round(max(3.0, min(40.0, cost_m * 12.0 / 10000.0)), 1),
        "debt": debt,
        "service_score": round(max(0.0, min(100.0, sat)), 1),
    }


def _enrich_s1_state(st: Dict[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(st)
    viewed = set(out.get("viewed_intel") or [])
    cards = []
    for c in s1c.INTEL_CARDS:
        is_v = c["key"] in viewed
        cards.append({
            "key": c["key"],
            "name": c["name"],
            "source": c["source"],
            "viewed": is_v,
            "content": c["content"] if is_v else None,
            "is_noise": c["is_noise"] if is_v else None,
            "judge": (out.get("judge") or {}).get(c["key"]) if isinstance((out.get("judge") or {}).get(c["key"]), dict) else {"level": "", "kind": "", "reason": ""},
        })
    out["intel_cards"] = cards
    out["intel_remaining"] = max(0, s1c.INTEL_VIEW_LIMIT - len(viewed))
    return out


def build_stages_router(school_db: Any, user_of_fn: Callable[[Request], dict]) -> APIRouter:
    router = APIRouter()

    def _require_user(request: Request) -> dict:
        u = user_of_fn(request)
        if not u or not u.get("email"):
            raise HTTPException(status_code=401, detail="请先登录后再访问该篇章")
        return u

    def _load_s1(email: str) -> Dict[str, Any]:
        st = school_db.get_stage_state(email, "stage1")
        base = _default_s1_state()
        if isinstance(st, dict):
            base.update(st)
        return base

    def _load_s3(email: str) -> Dict[str, Any]:
        st = school_db.get_stage_state(email, "stage3")
        base = _default_s3_state()
        if isinstance(st, dict):
            base.update(st)
        return base

    def _load_s4(email: str, name: str = "") -> Dict[str, Any]:
        st = school_db.get_stage_state(email, "stage4")
        base = _default_s4_state(name)
        if isinstance(st, dict):
            base.update(st)
        return base

    # ============================================================
    # 阶段一：创业投资选址（/stage1/*）
    # ============================================================
    @router.get("/stage1/config")
    def get_s1_config(request: Request):
        _require_user(request)
        points_out = {}
        for k, p in s1c.POINTS.items():
            g = s1c.POINT_GEO.get(k, {})
            points_out[k] = {
                **p,
                "key": k,
                "lat": g.get("lat"),
                "lon": g.get("lon"),
                "site": g.get("site", ""),
                "courier_cost": g.get("courier_cost", 0.30),
                "critical_fee": round(s1e.critical_fee(k), 2),
                "pros": g.get("pros", []),
                "cons": g.get("cons", []),
                "access": g.get("access", ""),
                "expansion": g.get("expansion", ""),
                "compliance": g.get("compliance", []),
            }
        return {
            "steps": ["看情境", "找信息", "定模式", "做组合", "写方案", "评分复盘"],
            "points": points_out,
            "point_geo_note": s1c.POINT_GEO_NOTE,
            "intel_view_limit": s1c.INTEL_VIEW_LIMIT,
            "kind_options": s1c.KIND_OPTIONS,
            "device_tiers": s1c.DEVICE_TIERS,
            "promo_options": s1c.PROMO_OPTIONS,
            "ad_options": s1c.AD_OPTIONS,
            "fee_options": s1c.FEE_OPTIONS,
            "staff_range": [3, 5],
            "staff_monthly_wage": s1c.STAFF_MONTHLY_WAGE,
            "staff_capacity": s1c.STAFF_CAPACITY,
            "self_funds": s1c.SELF_FUNDS,
            "assumption_hints": s1c.ASSUMPTION_HINTS,
            "assumption_range": s1c.ASSUMPTION_RANGE,
            "source_options": s1c.SOURCE_OPTIONS,
            "error_bands": s1c.ERROR_BANDS,
            "self_directions": s1c.SELF_DIRECTIONS,
            "self_causes": s1c.SELF_CAUSES,
            "finance_modes": s1c.FINANCE_MODES,
            "growth_options": s1c.GROWTH_OPTIONS,
            "acquire_multiple": s1c.ACQUIRE_MULTIPLE,
            "canvas_modules": s1c.CANVAS_MODULES,
            "canvas_hints": s1c.CANVAS_HINTS,
            "canvas_min_chars": s1c.CANVAS_MIN_CHARS,
            "canvas_char_limit": s1c.CANVAS_CHAR_LIMIT,
            "plan_framework": s1c.PLAN_FRAMEWORK,
            "plan_template": s1c.PLAN_TEMPLATE,
            "plan_min_chars": s1c.PLAN_MIN_CHARS,
            "plan_char_limit": s1c.PLAN_CHAR_LIMIT,
            "team_roles": s1c.TEAM_ROLES,
            "simulate_limit": s1c.SIMULATE_LIMIT,
            "negotiation_max_rounds": s1c.NEGOTIATION_MAX_ROUNDS,
            "knowledge": {
                "items": s1k.STAGE1_KNOWLEDGE,
                "common_errors": s1k.COMMON_ERRORS,
                "cross_table": s1k.COURSE_CROSS_TABLE,
            },
        }

    @router.get("/stage1/state")
    def get_s1_state(request: Request):
        u = _require_user(request)
        return _enrich_s1_state(_load_s1(u["email"]))

    @router.post("/stage1/intel/view")
    async def post_s1_intel_view(request: Request):
        u = _require_user(request)
        body = await request.json()
        key = str(body.get("key") or "").strip()
        valid_keys = {c["key"] for c in s1c.INTEL_CARDS}
        if key not in valid_keys:
            raise HTTPException(status_code=400, detail="未知的情报卡编号")
        st = _load_s1(u["email"])
        viewed = list(st.get("viewed_intel") or [])
        if key not in viewed:
            if len(viewed) >= s1c.INTEL_VIEW_LIMIT:
                raise HTTPException(
                    status_code=400,
                    detail=f"全组最多查看 {s1c.INTEL_VIEW_LIMIT} 张情报卡，额度已用完",
                )
            viewed.append(key)
            st["viewed_intel"] = viewed
            school_db.save_stage_state(u["email"], "stage1", st)
        return _enrich_s1_state(st)

    @router.post("/stage1/intel/judge")
    async def post_s1_intel_judge(request: Request):
        u = _require_user(request)
        body = await request.json()
        key = str(body.get("key") or "").strip()
        kind = str(body.get("kind") or "").strip()
        level = str(body.get("level") or "").strip()
        reason = str(body.get("reason") or "").strip()
        valid_keys = {c["key"] for c in s1c.INTEL_CARDS}
        if key not in valid_keys:
            raise HTTPException(status_code=400, detail="未知的情报卡编号")
        if kind and kind not in s1c.KIND_OPTIONS:
            raise HTTPException(status_code=400, detail="未知的数据来源类型")
        st = _load_s1(u["email"])
        judge = dict(st.get("judge") or {})
        prev = judge.get(key) if isinstance(judge.get(key), dict) else {}
        judge[key] = {
            "level": level or prev.get("level", ""),
            "kind": kind if "kind" in body else prev.get("kind", ""),
            "reason": reason if "reason" in body else prev.get("reason", ""),
        }
        st["judge"] = judge
        school_db.save_stage_state(u["email"], "stage1", st)
        return _enrich_s1_state(st)

    @router.post("/stage1/save")
    async def post_s1_save(request: Request):
        u = _require_user(request)
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="请求体必须是 JSON 对象")
        st = _load_s1(u["email"])
        allowed = (
            "step", "point", "per_capita", "diversion", "probe", "device_tier",
            "staff", "promo", "ad", "fee", "finance_mode", "growth",
            "canvas", "plan", "my_breakeven", "risks", "review",
        )
        for k in allowed:
            if k in body:
                st[k] = body[k]
        if st["point"] not in s1c.POINTS:
            st["point"] = "D"
        if st["device_tier"] not in s1c.DEVICE_TIERS:
            st["device_tier"] = "标准"
        st["staff"] = max(3, min(5, int(st.get("staff") or 5)))
        school_db.save_stage_state(u["email"], "stage1", st)
        return _enrich_s1_state(st)

    @router.post("/stage1/simulate")
    async def post_s1_simulate(request: Request):
        u = _require_user(request)
        body = await request.json()
        st = _load_s1(u["email"])
        for k in ("point", "per_capita", "diversion", "probe", "device_tier",
                  "staff", "promo", "ad", "fee", "finance_mode"):
            if isinstance(body, dict) and k in body:
                st[k] = body[k]

        pt = str(st.get("point") or "D")
        if pt not in s1c.POINTS:
            raise HTTPException(status_code=400, detail="无效的点位选择")
        tier = str(st.get("device_tier") or "标准")
        if tier not in s1c.DEVICE_TIERS:
            raise HTTPException(status_code=400, detail="无效的设备档次")
        staff = max(3, min(5, int(st.get("staff") or 5)))
        promo = float(st.get("promo") or 0.0)
        ad = float(st.get("ad") or 0.0)
        fee = float(st.get("fee") or 0.55)
        pc = float(st.get("per_capita") or 5.0)
        dv_pct = float(st.get("diversion") or 20.0)
        dv = dv_pct / 100.0 if dv_pct > 1.0 else dv_pct
        mode = str(st.get("finance_mode") or "partner")

        base_res = s1e.simulate(pt, tier, staff, promo, ad, fee, per_capita=pc, diversion=dv)
        fin = s1e.finance_plan(base_res, mode)
        if mode == "trim" and base_res["investment"] > s1c.SELF_FUNDS:
            eff_res = s1e.simulate(
                pt, "基础", staff, promo, ad, fee,
                per_capita=pc, diversion=dv,
                decoration=s1c.TRIM_DECORATION, material=s1c.TRIM_MATERIAL,
            )
        else:
            eff_res = base_res

        agents = {
            "courier": s1a.courier_says(eff_res),
            "student": s1a.student_says(eff_res),
            "logistics": s1a.logistics_says(eff_res),
            "coach": s1a.coach_comment(eff_res),
        }

        st["point"] = pt
        st["device_tier"] = tier
        st["staff"] = staff
        st["promo"] = promo
        st["ad"] = ad
        st["fee"] = fee
        st["per_capita"] = pc
        st["diversion"] = round(dv * 100.0, 1)
        st["finance_mode"] = mode
        st["sim_count"] = int(st.get("sim_count") or 0) + 1
        st["result"] = base_res
        st["finance"] = fin
        st["effective_result"] = eff_res
        st["agents"] = agents
        school_db.save_stage_state(u["email"], "stage1", st)
        return _enrich_s1_state(st)

    @router.post("/stage1/negotiate")
    async def post_s1_negotiate(request: Request):
        u = _require_user(request)
        body = await request.json()
        role = str(body.get("role") or "courier").strip()
        msg = str(body.get("message") or "").strip()
        if not msg:
            raise HTTPException(status_code=400, detail="请输入你要沟通的内容")
        if role not in ("courier", "student", "logistics"):
            raise HTTPException(status_code=400, detail="请选择快递商、学生或后勤角色")
        st = _load_s1(u["email"])
        res = st.get("effective_result") or st.get("result")
        if not res:
            raise HTTPException(status_code=400, detail="请先完成一次方案推演后再发起谈判")
        nego = dict(st.get("nego") or {"rounds": 0, "history": []})
        history = list(nego.get("history") or [])
        if int(nego.get("rounds") or 0) >= s1c.NEGOTIATION_MAX_ROUNDS:
            raise HTTPException(
                status_code=400,
                detail=f"谈判沟通已达上限（最多 {s1c.NEGOTIATION_MAX_ROUNDS} 轮）",
            )
        reply = s1a.nego_reply(role, msg, res, history)
        history.append({"role": role, "user": msg, "reply": reply})
        nego["rounds"] = len(history)
        nego["history"] = history
        st["nego"] = nego
        school_db.save_stage_state(u["email"], "stage1", st)
        return _enrich_s1_state(st)

    @router.post("/stage1/score")
    async def post_s1_score(request: Request):
        u = _require_user(request)
        body = await request.json()
        st = _load_s1(u["email"])
        if isinstance(body, dict):
            for k in ("canvas", "plan", "my_breakeven", "risks", "growth", "review", "probe"):
                if k in body:
                    st[k] = body[k]
        res = st.get("effective_result") or st.get("result")
        if not res:
            raise HTTPException(status_code=400, detail="请先在第 4 步完成方案推演，再进行综合评分")

        truth = s1e.simulate(
            res.get("point_key") or st["point"], res["device_tier"], res["staff"],
            res["promo"], res["ad"], res["fee"],
        )
        sc = s1s.score_stage1(
            res,
            st.get("viewed_intel") or [],
            st.get("judge") or {},
            st.get("canvas") or {},
            st.get("plan") or "",
            st.get("my_breakeven"),
            st.get("risks") or [],
            finance=st.get("finance"),
            growth=st.get("growth"),
            probe=st.get("probe"),
            review=st.get("review"),
            nego=st.get("nego"),
        )
        debrief = s1s.coach_debrief(
            res,
            st.get("viewed_intel") or [],
            st.get("judge") or {},
            st.get("canvas") or {},
            st.get("plan") or "",
            st.get("risks") or [],
            finance=st.get("finance"),
            growth=st.get("growth"),
            probe=st.get("probe"),
            review=st.get("review"),
            nego=st.get("nego"),
            items=sc.get("items"),
        )
        profile = s1e.export_profile(res, st.get("canvas") or {}, st.get("finance"), st.get("growth"))
        st["score"] = sc
        st["debrief"] = debrief
        st["truth_result"] = truth
        st["profile"] = profile
        st["step"] = 6
        school_db.save_stage_state(u["email"], "stage1", st)
        return _enrich_s1_state(st)

    @router.post("/stage1/reset")
    def post_s1_reset(request: Request):
        u = _require_user(request)
        school_db.delete_stage_state(u["email"], "stage1")
        return _enrich_s1_state(_default_s1_state())

    # ============================================================
    # 阶段三：服务与竞争优化（/stage3/*）
    # ============================================================
    @router.get("/stage3/config")
    def get_s3_config(request: Request):
        _require_user(request)
        return {
            "baseline": s3d.BASELINE,
            "service_options": s3d.SERVICE_OPTIONS,
            "market_options": s3d.MARKET_OPTIONS,
            "default_picks1": s3d.DEFAULT_PICKS1,
            "default_picks2": s3d.DEFAULT_PICKS2,
            "demo_picks1": s3d.DEMO_PICKS1,
            "demo_picks2": s3d.DEMO_PICKS2,
            "decision_names": s3d.DECISION_NAMES,
            "period_meta": s3d.PERIOD_META,
            "kb": s3d.S3_KB,
            "knowledge": s3k.KNOWLEDGE,
            "questions": s3e.questions(),
        }

    @router.get("/stage3/state")
    def get_s3_state(request: Request):
        u = _require_user(request)
        st = _load_s3(u["email"])
        st["stage2_available"] = _extract_stage2_baseline_for_s3(school_db, u["email"]) is not None
        return st

    @router.post("/stage3/baseline")
    async def post_s3_baseline(request: Request):
        u = _require_user(request)
        body = await request.json()
        mode = str(body.get("mode") or "default").strip()
        if mode == "default":
            base = copy.deepcopy(s3d.BASELINE)
        elif mode == "stage2":
            base = _extract_stage2_baseline_for_s3(school_db, u["email"])
            if base is None:
                raise HTTPException(status_code=400, detail="当前未检测到阶段二经营记录，可先使用默认案例快照或上传 JSON")
        elif mode == "custom":
            raw = body.get("data")
            try:
                base = s3e.validate_baseline(raw)
                base["fromStage2"] = True
                if not base.get("sourceNote"):
                    base["sourceNote"] = "已从上传的阶段二结果 JSON 导入基线"
            except s3m.Stage3InputError as exc:
                raise HTTPException(status_code=400, detail=str(exc))
        else:
            raise HTTPException(status_code=400, detail="不支持的基线模式")

        st = _default_s3_state()
        st["baseline"] = base
        st["diagnose"] = s3e.diagnose(base)
        st["ledger"] = s3e.build_ledger(base, None, None)
        school_db.save_stage_state(u["email"], "stage3", st)
        st["stage2_available"] = _extract_stage2_baseline_for_s3(school_db, u["email"]) is not None
        return st

    @router.post("/stage3/round1")
    async def post_s3_round1(request: Request):
        u = _require_user(request)
        body = await request.json()
        st = _load_s3(u["email"])
        try:
            r1 = s3e.service_round(st["baseline"], body)
        except s3m.Stage3InputError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        st["picks1"] = {k: body[k] for k in ("incentive", "staffing", "remedy", "serviceFocus") if k in body}
        st["r1"] = r1
        st["r2"] = None
        st["score"] = None
        st["review"] = None
        st["report"] = None
        st["ledger"] = s3e.build_ledger(st["baseline"], r1, None)
        school_db.save_stage_state(u["email"], "stage3", st)
        st["stage2_available"] = _extract_stage2_baseline_for_s3(school_db, u["email"]) is not None
        return st

    @router.post("/stage3/round2")
    async def post_s3_round2(request: Request):
        u = _require_user(request)
        body = await request.json()
        st = _load_s3(u["email"])
        if not st.get("r1"):
            raise HTTPException(status_code=400, detail="请先完成 3-1 服务管控，再推进 3-2 市场竞争")
        try:
            r2 = s3e.market_round(st["r1"], body, st["baseline"])
        except s3m.Stage3InputError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        sc = s3e.evaluate(st["baseline"], st["r1"], r2)
        rev = s3e.build_review(st["baseline"], st["r1"], r2, sc)
        rep = s3e.build_report(st["baseline"], st["r1"], r2, sc, rev)
        st["picks2"] = {
            k: body[k] for k in ("differentiation", "pricing", "competitiveResponse", "negotiation") if k in body
        }
        st["r2"] = r2
        st["score"] = sc
        st["ledger"] = s3e.build_ledger(st["baseline"], st["r1"], r2)
        st["review"] = rev
        st["report"] = rep
        school_db.save_stage_state(u["email"], "stage3", st)
        st["stage2_available"] = _extract_stage2_baseline_for_s3(school_db, u["email"]) is not None
        return st

    @router.post("/stage3/demo")
    def post_s3_demo(request: Request):
        u = _require_user(request)
        st = _load_s3(u["email"])
        base = st["baseline"]
        r1 = s3e.service_round(base, s3d.DEMO_PICKS1)
        r2 = s3e.market_round(r1, s3d.DEMO_PICKS2, base)
        sc = s3e.evaluate(base, r1, r2)
        rev = s3e.build_review(base, r1, r2, sc)
        rep = s3e.build_report(base, r1, r2, sc, rev)
        st["picks1"] = copy.deepcopy(s3d.DEMO_PICKS1)
        st["picks2"] = copy.deepcopy(s3d.DEMO_PICKS2)
        st["r1"] = r1
        st["r2"] = r2
        st["score"] = sc
        st["ledger"] = s3e.build_ledger(base, r1, r2)
        st["review"] = rev
        st["report"] = rep
        school_db.save_stage_state(u["email"], "stage3", st)
        st["stage2_available"] = _extract_stage2_baseline_for_s3(school_db, u["email"]) is not None
        return st

    @router.post("/stage3/reset")
    def post_s3_reset(request: Request):
        u = _require_user(request)
        school_db.delete_stage_state(u["email"], "stage3")
        st = _default_s3_state()
        st["stage2_available"] = _extract_stage2_baseline_for_s3(school_db, u["email"]) is not None
        return st

    # ============================================================
    # 阶段四：长期战略评估（/stage4/*）
    # ============================================================
    @router.get("/stage4/config")
    def get_s4_config(request: Request):
        _require_user(request)
        return {
            "roles": [{"key": k, "title": t, "desc": d} for k, t, d in s4c.ROLES],
            "base_baseline": s4c.BASE_BASELINE,
            "baseline_fields": {
                k: {"label": v[0], "min": v[1], "max": v[2], "step": v[3]}
                for k, v in s4c.BASELINE_FIELDS.items()
            },
            "scenarios": s4c.SCENARIO_CARDS,
            "strategies": s4c.STRATEGIES,
            "strategy_list": s4c.STRATEGY_LIST,
            "debt_annual_rate": s4c.DEBT_ANNUAL_RATE,
            "horizon_years": s4c.HORIZON_YEARS,
            "expansion_service_min": s4c.EXPANSION_SERVICE_MIN,
            "seed_default": s4c.SEED_DEFAULT,
            "review_causes": S4_REVIEW_CAUSES,
            "knowledge_cards": {
                # SWOT 共 10 分、PEST 共 8 分，按格均分（与 stage4_knowledge.score_knowledge 一致）
                "swot": [{**c, "max": round(10.0 / len(s4k.SWOT_CELLS), 1)} for c in s4k.SWOT_CELLS],
                "pest": [{**c, "max": round(8.0 / len(s4k.PEST_CELLS), 1)} for c in s4k.PEST_CELLS],
                "concl": s4k.CONCLUSION_QS,
                "swot_min": s4k.SWOT_MIN,
                "pest_min": s4k.PEST_MIN,
                "q_min": s4k.Q_MIN,
                "char_limit": s4k.CHAR_LIMIT,
            },
            "strategy_knowledge": s4c.STRATEGY_KNOWLEDGE,
            "cross_table": s4c.STAGE4_CROSS_TABLE,
        }

    @router.get("/stage4/state")
    def get_s4_state(request: Request):
        u = _require_user(request)
        st = _load_s4(u["email"], u.get("name") or "")
        st["stage2_available"] = (
            _extract_stage2_baseline_for_s4(school_db, u["email"], u.get("name") or "") is not None
        )
        return st

    @router.post("/stage4/baseline-stage2")
    def post_s4_baseline_stage2(request: Request):
        u = _require_user(request)
        b = _extract_stage2_baseline_for_s4(school_db, u["email"], u.get("name") or "")
        if b is None:
            raise HTTPException(status_code=400, detail="当前未检测到阶段二经营记录，请使用默认基线或手动调整数值")
        st = _load_s4(u["email"], u.get("name") or "")
        st["baseline"] = b
        st["settled"] = None
        st["cf"] = None
        st["score"] = None
        st["record"] = None
        school_db.save_stage_state(u["email"], "stage4", st)
        st["stage2_available"] = True
        return st

    @router.post("/stage4/preview")
    async def post_s4_preview(request: Request):
        _require_user(request)
        body = await request.json()
        baseline = body.get("baseline") or s4c.BASE_BASELINE
        scenario = str(body.get("scenario") or "中性")
        if scenario not in s4c.SCENARIO_CARDS:
            raise HTTPException(status_code=400, detail="无效的情景卡")
        weights = body.get("weights") or {k: 25 for k in s4c.STRATEGY_LIST}
        base3 = s4e.baseline_3y(baseline, scenario)
        table = s4e.strategy_table(base3, scenario)
        norm_w = s4e.normalize_weights(weights)
        exp_combo = sum(table[k]["expect"] * (norm_w[k] / 100.0) for k in s4c.STRATEGY_LIST)
        return {
            "base3": base3,
            "table": table,
            "weights": norm_w,
            "expected_combo": round(exp_combo, 2),
        }

    @router.post("/stage4/save")
    async def post_s4_save(request: Request):
        u = _require_user(request)
        body = await request.json()
        st = _load_s4(u["email"], u.get("name") or "")
        for k in ("team_name", "baseline", "scenario", "weights", "seed",
                  "my_cash", "review", "swot", "pest", "concl"):
            if isinstance(body, dict) and k in body:
                st[k] = body[k]
        school_db.save_stage_state(u["email"], "stage4", st)
        st["stage2_available"] = (
            _extract_stage2_baseline_for_s4(school_db, u["email"], u.get("name") or "") is not None
        )
        return st

    @router.post("/stage4/settle")
    async def post_s4_settle(request: Request):
        u = _require_user(request)
        body = await request.json()
        st = _load_s4(u["email"], u.get("name") or "")
        for k in ("team_name", "baseline", "scenario", "weights", "seed", "my_cash"):
            if isinstance(body, dict) and k in body:
                st[k] = body[k]
        scenario = str(st.get("scenario") or "中性")
        if scenario not in s4c.SCENARIO_CARDS:
            raise HTTPException(status_code=400, detail="无效的情景卡")
        baseline = st.get("baseline") or s4c.BASE_BASELINE
        weights = s4e.normalize_weights(st.get("weights") or {})
        seed = int(st.get("seed") or s4c.SEED_DEFAULT)

        settled = s4e.settle(baseline, scenario, weights, seed=seed)
        cf = s4e.counterfactual(settled)
        st["weights"] = weights
        st["seed"] = seed
        st["settled"] = settled
        st["cf"] = cf
        st["score"] = None
        st["knowledge_score"] = None
        st["record"] = None
        school_db.save_stage_state(u["email"], "stage4", st)
        st["stage2_available"] = (
            _extract_stage2_baseline_for_s4(school_db, u["email"], u.get("name") or "") is not None
        )
        return st

    @router.post("/stage4/score")
    async def post_s4_score(request: Request):
        u = _require_user(request)
        body = await request.json()
        st = _load_s4(u["email"], u.get("name") or "")
        if not st.get("settled") or not st.get("cf"):
            raise HTTPException(status_code=400, detail="请先完成战略筹码锁定与 3 年结算，再提交复盘评分")
        for k in ("review", "swot", "pest", "concl", "my_cash"):
            if isinstance(body, dict) and k in body:
                st[k] = body[k]

        kscore = s4k.score_knowledge(
            st.get("swot") or {},
            st.get("pest") or {},
            st.get("concl") or {},
        )
        sc = s4s.score_stage4(
            st["settled"],
            st["cf"],
            st.get("my_cash"),
            review=st.get("review") or {},
            knowledge=kscore,
        )
        rec = s4e.export_record(
            st.get("team_name") or u.get("name") or "未命名小组",
            st["settled"],
            st["cf"],
            st.get("review") or {},
            sc,
        )
        st["knowledge_score"] = kscore
        st["score"] = sc
        st["record"] = rec
        school_db.save_stage_state(u["email"], "stage4", st)
        st["stage2_available"] = (
            _extract_stage2_baseline_for_s4(school_db, u["email"], u.get("name") or "") is not None
        )
        return st

    @router.post("/stage4/reset")
    def post_s4_reset(request: Request):
        u = _require_user(request)
        school_db.delete_stage_state(u["email"], "stage4")
        st = _default_s4_state(u.get("name") or "")
        st["stage2_available"] = (
            _extract_stage2_baseline_for_s4(school_db, u["email"], u.get("name") or "") is not None
        )
        return st


    # ============================================================
    # 跨阶段成长旅程汇总（/journey，允许未登录访客返回空态）
    # ============================================================
    @router.get("/journey")
    def get_journey(request: Request):
        u = user_of_fn(request)
        empty = {
            "authenticated": False,
            "user": None,
            "completed_count": 0,
            "total_stages": 4,
            "stages": {
                "stage1": {"status": "todo", "title": "创业投资选址", "highlight": "尚未开始", "score": None, "detail": {}},
                "stage2": {"status": "todo", "title": "月度运营仿真", "highlight": "尚未开始", "score": None, "detail": {}},
                "stage3": {"status": "todo", "title": "服务与竞争优化", "highlight": "尚未开始", "score": None, "detail": {}},
                "stage4": {"status": "todo", "title": "长期战略评估", "highlight": "尚未开始", "score": None, "detail": {}},
            },
        }
        if not u or not u.get("email"):
            return empty

        email = u["email"]
        # Stage 1
        s1_raw = school_db.get_stage_state(email, "stage1")
        s1_info = {"status": "todo", "title": "创业投资选址", "highlight": "待选址推演", "score": None, "detail": {}}
        if isinstance(s1_raw, dict):
            pt = s1_raw.get("point") or "D"
            pt_name = (s1c.POINTS.get(pt) or {}).get("name", pt)
            eff = s1_raw.get("effect") if isinstance(s1_raw.get("effect"), dict) else None
            sc1 = s1_raw.get("score") if isinstance(s1_raw.get("score"), dict) else None
            if sc1 and sc1.get("total") is not None:
                s1_info["status"] = "done"
                s1_info["score"] = sc1.get("total")
                s1_info["highlight"] = f"{pt} 点位 · {sc1.get('total')} 分"
            elif eff or (s1_raw.get("sim_count") or 0) > 0:
                s1_info["status"] = "in_progress"
                prof = eff.get("profit") if eff else None
                s1_info["highlight"] = f"主攻 {pt} 点位" + (f" · 月利 {int(round(prof))} 元" if prof is not None else "")
            s1_info["detail"] = {
                "point": pt,
                "point_name": pt_name,
                "profit": eff.get("profit") if eff else None,
                "risk": eff.get("risk") if eff else None,
                "sim_count": s1_raw.get("sim_count") or 0,
            }

        # Stage 2
        s2_info = {"status": "todo", "title": "月度运营仿真", "highlight": "待开启 7 期经营", "score": None, "detail": {}}
        cur_run = school_db.current_run()
        if cur_run:
            s2_st = school_db.get_student_state(int(cur_run["id"]), email)
            if isinstance(s2_st, dict):
                hist = s2_st.get("history") or []
                months = len(hist)
                last = hist[-1] if hist and isinstance(hist[-1], dict) else {}
                cum_p = s2_st.get("cum_profit") or s2_st.get("total_profit") or last.get("cum_profit")
                sat = last.get("satisfaction") or s2_st.get("satisfaction")
                if months >= 7:
                    s2_info["status"] = "done"
                    s2_info["highlight"] = f"已完成 7/7 期" + (f" · 累利 {int(round(float(cum_p))):,} 元" if cum_p is not None else "")
                elif months > 0:
                    s2_info["status"] = "in_progress"
                    s2_info["highlight"] = f"进行至第 {months}/7 期"
                s2_info["detail"] = {
                    "months": months,
                    "cum_profit": float(cum_p) if cum_p is not None else None,
                    "satisfaction": float(sat) if sat is not None else None,
                }

        # Stage 3
        s3_raw = school_db.get_stage_state(email, "stage3")
        s3_info = {"status": "todo", "title": "服务与竞争优化", "highlight": "待完成两期博弈", "score": None, "detail": {}}
        if isinstance(s3_raw, dict):
            sc3 = s3_raw.get("score") if isinstance(s3_raw.get("score"), dict) else None
            r1 = s3_raw.get("r1") if isinstance(s3_raw.get("r1"), dict) else None
            r2 = s3_raw.get("r2") if isinstance(s3_raw.get("r2"), dict) else None
            if sc3 and sc3.get("total") is not None:
                s3_info["status"] = "done"
                s3_info["score"] = sc3.get("total")
                s3_info["highlight"] = f"{sc3.get('grade', '-')} 级 · {sc3.get('total')} 分"
            elif r1:
                s3_info["status"] = "in_progress"
                s3_info["highlight"] = "已完成 3-1 服务管控"
            s3_info["detail"] = {
                "grade": sc3.get("grade") if sc3 else None,
                "status": sc3.get("status") if sc3 else None,
                "r2_satisfaction": r2.get("satisfaction") if r2 else None,
                "r2_profit": r2.get("profit") if r2 else None,
            }

        # Stage 4
        s4_raw = school_db.get_stage_state(email, "stage4")
        s4_info = {"status": "todo", "title": "长期战略评估", "highlight": "待完成 3 年结算", "score": None, "detail": {}}
        if isinstance(s4_raw, dict):
            settled = s4_raw.get("settled") if isinstance(s4_raw.get("settled"), dict) else None
            sc4 = s4_raw.get("score") if isinstance(s4_raw.get("score"), dict) else None
            scen = s4_raw.get("scenario") or "中性"
            weights = s4_raw.get("weights") or {}
            if settled:
                s4_info["status"] = "done"
                s4_info["score"] = sc4.get("total") if sc4 else None
                adj = settled.get("combo_adj")
                s4_info["highlight"] = f"{scen}情景 · 风险调整 {adj} 万" + (f" · {sc4.get('total')} 分" if sc4 and sc4.get("total") is not None else "")
            elif s4_raw.get("team_name"):
                s4_info["status"] = "in_progress"
                s4_info["highlight"] = f"已配置 {scen}情景筹码"
            s4_info["detail"] = {
                "scenario": scen,
                "weights": weights,
                "combo_adj": settled.get("combo_adj") if settled else None,
                "combo_raw": settled.get("combo_raw") if settled else None,
            }

        stages = {
            "stage1": s1_info,
            "stage2": s2_info,
            "stage3": s3_info,
            "stage4": s4_info,
        }
        done_count = sum(1 for v in stages.values() if v["status"] == "done")
        return {
            "authenticated": True,
            "user": {
                "name": u.get("name") or email.split("@")[0],
                "email": email,
                "role": u.get("role") or "student",
            },
            "completed_count": done_count,
            "total_stages": 4,
            "stages": stages,
        }

    return router
