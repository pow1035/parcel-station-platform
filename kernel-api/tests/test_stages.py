# -*- coding: utf-8 -*-
"""阶段一、阶段三、阶段四后端规则与 API 端到端测试。"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

os.environ["STATION_ALLOW_TEMPLATE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import main as kernel_main  # noqa: E402


@pytest.fixture()
def client(tmp_path):
    # 使用临时 SQLite，避免污染线上数据
    orig_school = kernel_main.SCHOOL
    import school as sch_mod
    tmp_db = sch_mod.SchoolStore(tmp_path / "test_stages.db")
    kernel_main.SCHOOL = tmp_db
    # 重新挂载一个指向 tmp_db 的 test app 或直接复用 app 的 router 闭包
    # 注意：router 闭包捕获的是当时的 SCHOOL 引用，因此我们新建轻量 FastAPI 实例
    from fastapi import FastAPI
    from stages.router import build_stages_router

    app = FastAPI()

    def _user_of(req):
        tok = req.cookies.get(sch_mod.SESSION_COOKIE)
        if not tok:
            return {}
        return tmp_db.session_user(tok) or {}

    @app.post("/auth/signup")
    async def signup(req: kernel_main.Request):
        b = await req.json()
        u = tmp_db.signup(b["name"], b["email"], b["password"])
        res_l = tmp_db.login(b["email"], b["password"])
        tok = res_l["token"] if isinstance(res_l, dict) else res_l[0]
        resp = kernel_main.JSONResponse({"user": u})
        resp.set_cookie(sch_mod.SESSION_COOKIE, tok, httponly=True)
        return resp

    app.include_router(build_stages_router(tmp_db, _user_of))
    c = TestClient(app)
    yield c
    kernel_main.SCHOOL = orig_school


def _signup(client: TestClient, email: str, name: str = "测试同学"):
    r = client.post("/auth/signup", json={"email": email, "name": name, "password": "password123"})
    assert r.status_code == 200, r.text


def test_stages_require_auth(client):
    for url in ("/stage1/config", "/stage1/state", "/stage3/config", "/stage3/state", "/stage4/config", "/stage4/state"):
        assert client.get(url).status_code == 401


def test_stage1_full_playthrough(client):
    _signup(client, "s1_test@buct.edu.cn", "选址同学")
    cfg = client.get("/stage1/config").json()
    assert set(cfg["points"].keys()) == {"A", "B", "C", "D"}
    assert cfg["intel_view_limit"] == 5

    st = client.get("/stage1/state").json()
    assert len(st["intel_cards"]) == 6
    assert st["intel_remaining"] == 5

    # 查看 5 张情报卡（第 6 张应被拒）
    keys = [c["key"] for c in st["intel_cards"]]
    for k in keys[:5]:
        r = client.post("/stage1/intel/view", json={"key": k})
        assert r.status_code == 200
    assert client.post("/stage1/intel/view", json={"key": keys[5]}).status_code == 400

    # 标注情报来源
    r = client.post("/stage1/intel/judge", json={"key": keys[0], "level": "采信", "kind": cfg["kind_options"][0], "reason": "样本来自校内实地抽样"})
    assert r.status_code == 200
    assert r.json()["judge"][keys[0]]["kind"] == cfg["kind_options"][0]

    # 推演方案
    sim = client.post("/stage1/simulate", json={
        "point": "D",
        "device_tier": "标准",
        "staff": 5,
        "promo": 0,
        "ad": 0,
        "fee": 0.55,
        "per_capita": 6.0,
        "diversion": 15.0,
        "finance_mode": "partner",
        "probe": {"pc_source": "后台", "dv_source": "走访", "error_band": 10},
    })
    assert sim.status_code == 200, sim.text
    sdata = sim.json()
    assert sdata["result"]["profit"] > 0
    assert sdata["agents"]["courier"]
    assert sdata["agents"]["student"]
    assert sdata["agents"]["logistics"]

    # 谈判最多 3 轮
    for i in range(3):
        nr = client.post("/stage1/negotiate", json={"role": "courier", "message": f"第{i+1}轮：日均件量高，希望维持0.55元派费"})
        assert nr.status_code == 200, nr.text
    assert client.post("/stage1/negotiate", json={"role": "courier", "message": "第4轮"}).status_code == 400

    # 综合评分
    canvas = {m: f"围绕{m}：面向南口校区16000名学生，月件量8万件，控制单件操作成本0.15元并提升寄件转化3%。" for m in cfg["canvas_modules"]}
    sc_r = client.post("/stage1/score", json={
        "canvas": canvas,
        "plan": "本创业计划书围绕北京化工大学昌平南口校区唯一驿站点位展开，结合16000名在校生与人均6件需求测算盈亏平衡与融资结构。" * 10,
        "my_breakeven": round(sdata["result"]["breakeven"]),
        "risks": [
            "派费若下调0.05元则月利润减少约4000元，需提前签年度协议并拓展寄件业务",
            "旺季爆仓导致取件排队超10分钟，需在双十一雇2名学生兼职分流",
            "远郊分拨点到件延迟，需设置错峰入库与短信提醒机制",
        ],
        "growth": {"choice": "自营复制", "reason": "单店月利润7700元、14个月回本，第二年可复制至昌平周边高校，保持85%服务分与标准化流程。"},
        "review": {"direction": cfg["self_directions"][1], "cause": cfg["self_causes"][0], "note": "后台件量与现场走访交叉验证。"},
    })
    assert sc_r.status_code == 200, sc_r.text
    scored = sc_r.json()
    assert scored["score"]["total"] > 40
    assert scored["truth_result"] is not None
    assert "北京化工大学" in scored["profile"]["point"]

    # 重置
    rr = client.post("/stage1/reset")
    assert rr.status_code == 200
    assert rr.json()["result"] is None


def test_stage3_full_playthrough(client):
    _signup(client, "s3_test@buct.edu.cn", "竞争同学")
    cfg = client.get("/stage3/config").json()
    assert len(cfg["knowledge"]) == 30

    # 未跑 3-1 直接跑 3-2 必须报错
    assert client.post("/stage3/round2", json=cfg["default_picks2"]).status_code == 400

    # 跑 3-1
    r1 = client.post("/stage3/round1", json=cfg["default_picks1"])
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    assert d1["r1"]["satisfaction"] > 0
    assert len(d1["r1"]["roleReactions"]) > 0

    # 跑 3-2
    r2 = client.post("/stage3/round2", json=cfg["default_picks2"])
    assert r2.status_code == 200, r2.text
    d2 = r2.json()
    assert d2["score"]["total"] == pytest.approx(78.2, abs=0.2)
    assert d2["score"]["grade"] == "B"
    assert len(d2["ledger"]) == 11
    assert d2["report"]

    # 一键示范组合应得 88.3 A 档
    demo = client.post("/stage3/demo")
    assert demo.status_code == 200
    assert demo.json()["score"]["total"] == pytest.approx(88.3, abs=0.2)
    assert demo.json()["score"]["grade"] == "A"

    # 重置
    rr = client.post("/stage3/reset")
    assert rr.status_code == 200
    assert rr.json()["r1"] is None


def test_stage4_full_playthrough(client):
    _signup(client, "s4_test@buct.edu.cn", "战略同学")
    cfg = client.get("/stage4/config").json()
    assert set(cfg["scenarios"].keys()) == {"保守", "中性", "压力"}
    assert len(cfg["strategy_list"]) == 4

    # 预览
    prev = client.post("/stage4/preview", json={
        "baseline": cfg["base_baseline"],
        "scenario": "中性",
        "weights": {"维持": 40, "副业": 30, "扩张": 20, "退出": 10},
    })
    assert prev.status_code == 200
    assert prev.json()["expected_combo"] > 0

    # 未结算直接评分必须报错
    assert client.post("/stage4/score", json={}).status_code == 400

    # 结算
    settle_r = client.post("/stage4/settle", json={
        "team_name": "测试战略组",
        "baseline": cfg["base_baseline"],
        "scenario": "中性",
        "weights": {"维持": 40, "副业": 30, "扩张": 20, "退出": 10},
        "seed": 20261114,
        "my_cash": prev.json()["expected_combo"],
    })
    assert settle_r.status_code == 200, settle_r.text
    s4 = settle_r.json()
    assert s4["settled"]["combo_adj"] is not None
    assert s4["cf"]["best"] in cfg["strategy_list"]

    # 复盘与知识点卡评分
    swot = {
        "S": "驿站年营收22万元、月件量稳定且有固定师生客群，服务分78分具备流程改善基础，内部效率提升空间大。",
        "W": "当前待偿负债5万元，服务分78分低于扩张门槛80分，若盲目扩店会导致管理半径拉长和现金流紧张。",
        "O": "校内寄件、打印和团购自提等副业毛利高，投入仅2万元即可在3个月内验证新增现金流来源。",
        "T": "中性情景下快递商派费下调10%且学校租金上涨8%，单件贡献被双向挤压，需防范现金流下行风险。",
    }
    pest = {
        "P": "高校后勤对校园网点实行准入审批与消防合规检查，租期与重招政策直接影响3年经营稳定性。",
        "E": "派费下行10%与租金上涨8%同步发生，负债年利率5%持续侵蚀利润，必须优先保障正现金流。",
        "S": "高校学生对取件时效和增值服务（寄件、打印）接受度高，复购稳定，适合挖掘副业客单价。",
        "T": "智能出库仪与扫码核验技术可降低错件率与人工成本，是把服务分从78分拉到85分的关键抓手。",
    }
    concl = {
        "assume": "核心假设是未来3年校园件量维持稳定且副业投入2万元能在半年内实现盈亏平衡，服务分提升至82分以上。",
        "falsify": "若日均件量跌破900件、单件毛利低于0.35元或服务分跌破70分，说明扩张与副业假设失效需立即调整。",
        "worst": "最坏情景下现金储备叠加运营现金流约8万元，按年固定成本12万元测算可缓冲8个月，高于6个月安全线。",
    }
    sc_r = client.post("/stage4/score", json={
        "review": {
            "cause": cfg["review_causes"][0],
            "note": "在中性情景下对扩张分配了20%筹码，而当前服务分78分未达80分门槛，导致执行打折，应将筹码更多转向维持与副业。",
            "plan_b": "如果连续2个月现金流低于1万元或服务分跌破75分，就立即停止扩张投入并缩减兼职成本，把资金全部转向还债与副业。",
            "stop_line": "现金余额低于6万元（6个月固定成本）就立即停止新投入并启动退出预案。",
        },
        "swot": swot,
        "pest": pest,
        "concl": concl,
    })
    assert sc_r.status_code == 200, sc_r.text
    scored = sc_r.json()
    assert scored["score"]["total"] >= 70
    assert scored["record"]["team_name"] == "测试战略组"

    # 重置
    rr = client.post("/stage4/reset")
    assert rr.status_code == 200
    assert rr.json()["settled"] is None


def test_stage_user_isolation(client):
    _signup(client, "alice@buct.edu.cn", "Alice")
    client.post("/stage3/demo")
    assert client.get("/stage3/state").json()["score"] is not None

    # 切换新用户 Bob，进度应完全独立
    _signup(client, "bob@buct.edu.cn", "Bob")
    assert client.get("/stage3/state").json()["score"] is None

def test_journey_endpoint(client):
    # 未登录时应优雅返回空态而非 401
    anon = client.get("/journey")
    assert anon.status_code == 200
    body = anon.json()
    assert body["authenticated"] is False
    assert body["completed_count"] == 0
    assert body["total_stages"] == 4

    # 登录后完成阶段三一键演示，journey 应反映完成进度
    _signup(client, "journey_user@buct.edu.cn", "旅程同学")
    demo = client.post("/stage3/demo")
    assert demo.status_code == 200
    authed = client.get("/journey")
    assert authed.status_code == 200
    j = authed.json()
    assert j["authenticated"] is True
    assert j["stages"]["stage3"]["status"] == "done"
    assert j["stages"]["stage3"]["detail"]["grade"] == "A"
    assert j["completed_count"] >= 1


def test_stage3_review_complaint_direction(client):
    """复盘须分别说清「本期新增投诉」与「累计投诉」的方向：新增下降时累计仍可能上升。"""
    _signup(client, "s3_review_dir@buct.edu.cn", "复盘同学")
    d = client.post("/stage3/demo").json()
    base, r2 = d["baseline"], d["r2"]
    text = d["review"]["items"][0]["text"]
    cum_row = next(x for x in d["ledger"] if x["name"] == "累计投诉")
    assert cum_row["change"] > 0, "示范组合下累计投诉应上升"
    assert r2["newComplaints"] < base["lastComplaints"]
    assert f"本期新增投诉减少 {base['lastComplaints'] - r2['newComplaints']} 起" in text
    assert f"累计投诉仍在上升（{base['cumComplaints']} 起 → {r2['cumComplaints']} 起" in text
    assert "新增投诉减少 -" not in text
    assert text in d["report"]

    from stages.stage3 import engine as s3e
    # 新增投诉反而增加时，不能写成「减少」
    b = dict(base)
    worse_r2 = dict(r2, newComplaints=base["lastComplaints"] + 4,
                    cumComplaints=base["cumComplaints"] + 9)
    rev = s3e.build_review(b, d["r1"], worse_r2, d["score"])
    t = rev["items"][0]["text"]
    assert "本期新增投诉增加 4 起" in t
    assert "累计投诉仍在上升" in t
    assert "减少" not in t.split("本期新增投诉")[1].split("起")[0]


def test_stage4_knowledge_card_max_points(client):
    """知识点卡配置须带每格满分，避免前端显示「满分 undefined」。"""
    _signup(client, "s4_kc_max@buct.edu.cn", "战略同学")
    kc = client.get("/stage4/config").json()["knowledge_cards"]
    assert [c["max"] for c in kc["swot"]] == [2.5] * 4
    assert [c["max"] for c in kc["pest"]] == [2.0] * 4
    assert [c["max"] for c in kc["concl"]] == [3, 2, 2]
    assert sum(c["max"] for c in kc["swot"]) == 10
    assert sum(c["max"] for c in kc["pest"]) == 8
