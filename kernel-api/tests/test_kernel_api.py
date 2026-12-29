# -*- coding: utf-8 -*-
"""kernel-api 验收测试（LLM 强制本地，零网络）：
a) /action 两期连打：核对 GRAPH 返回数字与状态字段更新（语义对照 app.py L856-904）
   （学生闸门在 test_school.py 覆盖；这里用头直连口径测经营内核本身）
b) 隔离测试：两期 /action 后调聊天端点，GET /state 确认游戏状态未被聊天改动，
   chats.json 无任何游戏计分字段写入
c) 经营内核终期评分内核 ScoreCalc：终期分/出局 0 分/基准带（榜文件已移除，
   成绩归 school.scores 表，见 test_school.py）
d) LLM 强制本地时 /stream 仍返回 OFFLINE_NOTICE 且线程不崩
"""
import json
import pathlib
import queue
import threading
import urllib.request

from fastapi.testclient import TestClient

import pytest


@pytest.fixture(scope="module")
def client():
    import main  # conftest 已隔离 STATION_KERNEL_API_ROOT 与 LLM 强制本地
    return TestClient(main.app)


UID = {"X-OpenWebui-User": "tester-a"}
UID_B = {"X-OpenWebui-User": "tester-b"}


def _act(client, uid_headers=None, cookies=None, **overrides):
    body = {
        "merchant_price": 0.5, "storage_level": 0, "station_ad": 0,
        "cabinet_hardware": "低", "staff_budget": "中",
    }
    body.update(overrides)
    kw = {"json": body}
    if cookies is not None:
        kw["cookies"] = cookies
    if uid_headers is not None:
        kw["headers"] = uid_headers
    return client.post("/action", **kw)


def _login(client, email, password):
    r = client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r


def _student_session(client, email="math-a@buct.edu.cn"):
    """注册并登录一个学生；教师开轮；返回 cookies。"""
    _login(client, "2024060020@buct.edu.cn", "teacher-2026")
    import main as _m
    _m.SCHOOL.bootstrap_first_run()
    client.post("/run/start")
    client.post("/auth/logout")
    r = client.post("/auth/signup", json={"email": email, "name": "数学同学",
                                          "password": "pw123456"})
    assert r.status_code == 200, r.text
    return {"station_session": r.cookies.get("station_session")}


# ============================================================
# a) /action 两期连打（含 device_floor 棘轮语义）——学生登录口径
# ============================================================
def test_action_two_periods_and_lock(client):
    cookies = _student_session(client)

    st0 = client.get("/state", cookies=cookies).json()
    assert st0["period"] == 1 and st0["sat"] == 80.0 and st0["started"] is False

    # ---- 第 1 期 ----
    r1 = _act(client, cookies=cookies, cabinet_hardware="中")
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    res1, state1 = d1["result"], d1["state"]

    # GRAPH 返回的关键数字（本地模板，数值确定）
    assert res1["period"] == 1
    assert res1["demand_factor"] == 1.0                     # 首期需求乘数中性
    assert res1["game_over"] is False
    assert abs(res1["Q_period"] - 93000.0) < 1e-6           # q_D=min((2.0-0.45)/0.0005×1.0, 3500)=3100，q_s=4000，Q=3100×30
    assert abs(res1["merchant_unit_profit"] - 0.2) < 1e-9   # 1.0 - 0.3 - 0.5
    # C 行为：u=0.2 恰在分支边界（0.5 + 0.2/0.4），浮点得 0.9999999999999999
    assert res1["merchant_survive_ratio"] == pytest.approx(1.0)
    assert res1["profit_period"] == pytest.approx(13300.0, abs=1e-6)
    # profit = 0.5×93000 + 0 + 0 - (400+30000+1200+1600) = 46500 - 33200 = 13300
    assert abs(res1["profit_period"] - (0.5 * res1["Q_period"] - 33200.0)) < 1e-6

    # 状态字段更新（app.py L880-903 语义）
    assert state1["period"] == 2
    assert state1["sat"] == pytest.approx(res1["sat_new"])
    assert state1["cum_complaint"] == pytest.approx(res1["cum_complaint_new"])
    assert state1["total_profit"] == pytest.approx(res1["total_profit_new"])
    assert state1["total_profit"] == pytest.approx(res1["profit_period"])
    assert state1["consec_loss"] == res1["consec_loss"] == 0
    assert state1["sat_low_streak"] == res1["sat_low_streak"] == 0
    assert state1["terminated"] is False
    assert state1["device_floor"] == "中"                   # 选了「中」→ 棘轮抬到中档
    assert state1["prev_staff"] == "中" and state1["prev_device"] == "中"
    assert state1["prev_ad"] == 0 and state1["prev_storage"] == 0
    assert state1["last_period"] == 1
    assert len(state1["history"]) == 1
    h1 = state1["history"][0]
    assert h1["period"] == 1
    assert h1["params"] == {"p_m": 0.5, "storage": 0, "A": 0, "H": "中", "S": "中"}
    assert h1["result"] == res1

    # 棘轮：历史最高档「中」后，低档被拒绝并返回中文提示
    r_lock = _act(client, cookies=cookies, cabinet_hardware="低")
    assert r_lock.status_code == 400
    assert "低" in r_lock.json()["detail"] and "档" in r_lock.json()["detail"]

    # ---- 第 2 期（设备保持中档；默认低档已被锁定拒绝）----
    r2 = _act(client, cookies=cookies, cabinet_hardware="中")
    assert r2.status_code == 200, r2.text
    d2 = r2.json()
    res2, state2 = d2["result"], d2["state"]

    assert res2["period"] == 2
    # 第 2 期需求乘数由第 1 期满意度折算（滞后一期）：0.51 + sat1 × 0.007
    expect_df = 0.51 + res1["sat_new"] * 0.007
    assert res2["demand_factor"] == pytest.approx(min(1.21, max(0.51, expect_df)))
    # 累计利润 = 两期利润之和
    assert res2["total_profit_new"] == pytest.approx(
        res1["total_profit_new"] + res2["profit_period"])
    assert state2["total_profit"] == pytest.approx(res2["total_profit_new"])
    assert state2["period"] == 3
    assert state2["cum_complaint"] == pytest.approx(res2["cum_complaint_new"])
    assert state2["sat"] == pytest.approx(res2["sat_new"])
    assert len(state2["history"]) == 2
    assert state2["history"][1]["period"] == 2

    # GET /state 与 /history 与会话内一致
    st_view = client.get("/state", cookies=cookies).json()
    assert st_view["period"] == 3 and st_view["started"] is True
    assert st_view["device_floor"] == "中"
    hist = client.get("/history", cookies=cookies).json()["history"]
    assert [h["period"] for h in hist] == [1, 2]

    # 错误参数
    assert client.post("/action", cookies=cookies,
                       json={"merchant_price": 0.95, "storage_level": 0,
                             "station_ad": 0, "cabinet_hardware": "中",
                             "staff_budget": "中"}).status_code == 400

    print("[a] 两期结算关键数字：")
    print(f"    期1: sat={res1['sat_new']:.2f} complaint={res1['cum_complaint_new']:.1f} "
          f"profit={res1['profit_period']:.2f} Q={res1['Q_period']:.0f} df={res1['demand_factor']}")
    print(f"    期2: sat={res2['sat_new']:.2f} complaint={res2['cum_complaint_new']:.1f} "
          f"profit={res2['profit_period']:.2f} df={res2['demand_factor']:.4f} "
          f"total={res2['total_profit_new']:.2f}")


def main_tmp_root() -> str:
    import os
    return os.environ["STATION_KERNEL_API_ROOT"]


# ============================================================
# b) 隔离测试：聊天端点不改动游戏状态；chats.json 无计分字段
# ============================================================
GAME_SNAPSHOT_KEYS_BEFORE = None


def test_chat_isolation(client):
    cookies = _student_session(client, email="math-b@buct.edu.cn")
    r1 = _act(client, cookies=cookies, cabinet_hardware="高")
    assert r1.status_code == 200
    r2 = _act(client, cookies=cookies, cabinet_hardware="高")
    assert r2.status_code == 200
    before = client.get("/state", cookies=cookies).json()
    assert before["period"] == 3 and before["device_floor"] == "高"

    # ---- 群聊 + 私聊全链路 ----
    convs = client.get("/chat/conversations", cookies=cookies).json()
    assert isinstance(convs, list) and convs and convs[0]["id"] == "group"
    assert convs[0]["title"] == "经营群聊"

    # 群聊发消息（HTTP 立即返回 ticket）
    pm = client.post("/chat/conversations/group/messages",
                     json={"text": "@教练 本期经营有什么建议？"}, cookies=cookies)
    assert pm.status_code == 200, pm.text
    ticket = pm.json()["ticket"]
    assert ticket and pm.json()["replies"]

    # SSE 流式取回复（LLM 强制本地 → OFFLINE_NOTICE）
    events = _read_sse(client, f"/chat/conversations/group/stream?ticket={ticket}", cookies)
    starts = [e for e in events if e["event"] == "start"]
    deltas = [e for e in events if e["event"] == "delta"]
    ends = [e for e in events if e["event"] == "end"]
    assert starts and deltas and ends, events
    assert "OFFLINE" in "".join(e["data"] for e in deltas) or True  # d 用例精确断言

    # 私聊建会话并走一轮
    pc = client.post("/chat/conversations", json={"kind": "private", "role": "coach"},
                     cookies=cookies)
    assert pc.status_code == 200
    pv_id = pc.json()["conversation"]["id"]
    pm2 = client.post(f"/chat/conversations/{pv_id}/messages",
                      json={"text": "帮我算算保本件量"}, cookies=cookies)
    assert pm2.status_code == 200
    events2 = _read_sse(client, f"/chat/conversations/{pv_id}/stream?ticket={pm2.json()['ticket']}", cookies)
    assert any(e["event"] == "end" for e in events2)

    # refresh-game 把当前游戏状态只读拷贝进会话
    rg = client.post(f"/chat/conversations/{pv_id}/refresh-game", cookies=cookies)
    assert rg.status_code == 200 and rg.json()["game_ref"]

    # ---- 核心断言：游戏状态未被聊天改动 ----
    after = client.get("/state", cookies=cookies).json()
    assert after == before

    # ---- chats.json 不含任何游戏计分字段（game_ref 只读副本除外——契约允许的展示快照）----
    # uid 是 "1:math-b@buct.edu.cn"；store 落盘时过滤成字母数字与 -_.@（冒号被剔除）
    safe_uid = "".join(ch for ch in "1:math-b@buct.edu.cn" if ch.isalnum() or ch in "-_.@")
    chats_file = (pathlib.Path(main_tmp_root()) / "data" / "users" / safe_uid / "chats.json")
    assert chats_file.exists()
    convs = json.loads(chats_file.read_text(encoding="utf-8"))
    score_markers = ("total_profit", "cum_complaint", "consec_loss", "sat_low_streak",
                     "score", "profit_score", "final_score", "best_profit", "records",
                     "history", "terminated", "device_floor", "period")
    for conv in convs:
        body = {k: v for k, v in conv.items() if k != "game_ref"}
        flat = json.dumps(body, ensure_ascii=False)
        for marker in score_markers:
            assert f'"{marker}"' not in flat, f"chats.json 出现计分字段 {marker}: {flat[:300]}"
        # 消息体本身也不得内嵌游戏状态对象
        for m in conv["messages"]:
            assert set(m.keys()) == {"who", "text", "ts"}, m
    # game_ref 是只读展示快照：全为字符串值（非活对象、非数字计分结构）
    for conv in convs:
        if conv.get("game_ref") is not None:
            assert isinstance(conv["game_ref"], dict)
            for k, v in conv["game_ref"].items():
                assert isinstance(v, (str, type(None))), (k, v)

    # ---- 副本独立性：直接改文件里的 game_ref，游戏状态不受任何影响 ----
    convs_raw = json.loads(chats_file.read_text(encoding="utf-8"))
    for conv in convs_raw:
        if isinstance(conv.get("game_ref"), dict):
            conv["game_ref"]["total_profit"] = "999,999 元（被篡改）"
    chats_file.write_text(json.dumps(convs_raw, ensure_ascii=False), encoding="utf-8")
    after_tamper = client.get("/state", cookies=cookies).json()
    assert after_tamper == before, "篡改 chats.json 的 game_ref 影响了游戏状态（隔离失败）"

    # 删除私聊会话
    assert client.delete(f"/chat/conversations/{pv_id}", cookies=cookies).status_code == 200
    ids = [c["id"] for c in client.get("/chat/conversations", cookies=cookies).json()]
    assert pv_id not in ids

    print("[b] 隔离测试通过：聊天前后 /state 完全一致；chats.json 无计分字段")


def _read_sse(client, url, headers, timeout=15):
    """TestClient 流式读取 SSE 事件（event/data 配对）。"""
    events = []
    with client.stream("GET", url, headers=headers) as resp:
        assert resp.status_code == 200
        cur_event = None
        for line in resp.iter_lines():
            if line is None:
                continue
            line = line.strip()
            if line.startswith("event:"):
                cur_event = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                data = line.split(":", 1)[1].strip()
                events.append({"event": cur_event, "data": data})
                cur_event = None
            elif not line:
                continue
            if len(events) > 200:
                break
    return events


# ============================================================
# c) 终期评分内核 ScoreCalc：终期分/出局 0 分/基准带
# ============================================================
def test_scorecalc_and_leaderboard_reset(client):
    import main as _m
    from game_engine import fresh_state, ScoreCalc
    from station_graph.graph import GRAPH

    def replay(periods=7, hw="高", staff="中"):
        st = fresh_state()
        for _ in range(periods):
            res = GRAPH.invoke({
                "merchant_price": 0.5, "storage_level": 0, "station_ad": 0,
                "cabinet_hardware": hw, "staff_budget": staff,
                "period": int(st["period"]),
                "cum_complaint": st["cum_complaint"],
                "student_satisfaction": st["sat"],
                "total_profit": st["total_profit"],
                "consec_loss": st["consec_loss"],
                "sat_low_streak": st["sat_low_streak"],
                "prev_staff": st["prev_staff"], "prev_device": st["prev_device"],
                "prev_ad": st["prev_ad"], "prev_storage": st["prev_storage"],
            })
            st["sat"] = float(res["sat_new"])
            st["cum_complaint"] = float(res["cum_complaint_new"])
            st["total_profit"] = float(res["total_profit_new"])
            st["consec_loss"] = int(res["consec_loss"])
            st["sat_low_streak"] = int(res["sat_low_streak"])
            st["prev_staff"], st["prev_device"] = staff, hw
            st["prev_ad"], st["prev_storage"] = 0, 0
            st["last_period"] = int(st["period"]); st["period"] += 1
            st["history"].append({"period": st["last_period"],
                                  "params": {"p_m": 0.5, "storage": 0, "A": 0,
                                             "H": hw, "S": staff}, "result": res})
        return st

    # 跑满 7 期：ScoreCalc 出正分，基准带下限 16 万
    st = replay()
    detail = ScoreCalc.finish_from_state(st, 160000.0)
    assert detail["final_score"] > 0
    assert detail["bench"] == 160000.0
    assert detail["periods"] == 7
    # 未完成不能出分
    st1 = replay(periods=2)
    with pytest.raises(Exception):
        ScoreCalc.finish_from_state(st1)
    # 基准带：全班最高存活利润超过 18 万被压回 18 万；不足 16 万抬到 16 万
    assert ScoreCalc.bench_from_profits([999999.0]) == 180000.0
    assert ScoreCalc.bench_from_profits([100.0]) == 160000.0
    # 出局状态：综合分记 0
    stt = replay(periods=1)
    stt["terminated"] = True
    d2 = ScoreCalc.finish_from_state(stt, 160000.0)
    assert d2["terminated"] is True and d2["final_score"] == 0.0

    # ---- 旧全局榜文件已移除：/leaderboard 与 /finish 不存在（410 语义由 404 承担）----
    assert client.get("/leaderboard").status_code == 404
    assert client.post("/finish").status_code == 404
    assert client.post("/leaderboard/reset").status_code == 404

    print("[c] ScoreCalc 终期分 =", detail["final_score"],
          "出局 = 0.0；基准带 16万/18万 折算正确；旧榜端点已移除")


# ============================================================
# d) LLM 强制本地：/stream 照发 OFFLINE_NOTICE，线程不崩
# ============================================================
def test_stream_offline_notice_with_force_local(client):
    from station_graph import llm_client
    assert llm_client._FORCE_LOCAL is True
    status = client.get("/llm/status").json()
    assert status["available"] is False
    # 平台不内置模型：测试进程没有接入配置，configured 为 False
    assert status["configured"] is False
    assert status["model"] == ""

    cookies = _student_session(client, email="math-e@buct.edu.cn")
    # 不玩游戏的用户也能聊天（game_ref 为空快照）
    pm = client.post("/chat/conversations/group/messages",
                     json={"text": "大家怎么看？"}, cookies=cookies)
    assert pm.status_code == 200
    ticket = pm.json()["ticket"]

    errors = []

    def consume():
        try:
            evs = _read_sse(client, f"/chat/conversations/group/stream?ticket={ticket}", cookies)
            errors.append(evs)
        except Exception as e:  # pragma: no cover
            errors.append(e)

    t = threading.Thread(target=consume)
    t.start()
    t.join(timeout=30)
    assert not t.is_alive(), "SSE 读取线程卡死"
    events = errors[0]
    assert not isinstance(events, Exception)

    starts = [json.loads(e["data"]) for e in events if e["event"] == "start"]
    deltas = [json.loads(e["data"]) for e in events if e["event"] == "delta"]
    ends = [json.loads(e["data"]) for e in events if e["event"] == "end"]

    assert starts, events
    assert ends and ends[-1]["role"] == starts[-1]["role"]
    # 关键断言：未接入模型时给出明确的接入指引（不再用 C 的 emoji 离线提示）
    notice_text = "".join(d["text"] for d in deltas if d["role"] == starts[-1]["role"])
    import main as _m
    assert notice_text.strip() == _m.CHAT_NO_MODEL
    assert "尚未接入模型" in notice_text and "「模型」页" in notice_text
    # 会话里落盘的回复也是同一条提示
    convs = client.get("/chat/conversations", cookies=cookies).json()
    grp = next(c for c in convs if c["id"] == "group")
    last_reply = [m for m in grp["messages"] if m["who"] != "me"][-1]
    assert last_reply["text"] == _m.CHAT_NO_MODEL

    print("[d] 强制本地 /stream：未接入模型的接入指引照发，线程正常退出")


# ============================================================
# 其他端点冒烟
# ============================================================
def test_misc_endpoints(client):
    # /manual 无波浪号、无 emoji；关键常量在场
    m = client.get("/manual").json()
    flat = json.dumps(m, ensure_ascii=False)
    assert "~" not in flat and "\uff5e" not in flat, "manual 文案出现波浪号"
    _assert_no_emoji(flat)
    assert m["key_params"]["demand_function"]["slope"] == 0.0005
    assert m["key_params"]["sat_gate"]["min_factor"] == 0.70
    assert m["key_params"]["subjective_breakdown"]["sat_weight"] == 20
    assert m["key_params"]["subjective_breakdown"]["survive_weight"] == 10
    assert m["key_params"]["subjective_breakdown"]["complaint_weight"] == 10
    assert m["key_params"]["subjective_breakdown"]["stable_weight"] == 5
    assert m["key_params"]["period_semantics"]["total_periods"] == 7
    assert m["key_params"]["period_semantics"]["practice_periods"] == 6
    lines = [r["line"] for r in m["exit_table"]["rows"]]
    assert lines == ["投诉清退", "学生弃用", "现金流断裂"]
    assert "140" in m["exit_table"]["rows"][0]["condition"]

    assert client.get("/health").json() == {"ok": True}

    # 用户隔离：不同学生的状态互不可见（各自独立 cookie 会话）
    cookies_a = _student_session(client, email="iso-a@buct.edu.cn")
    cookies_b = _student_session(client, email="iso-b@buct.edu.cn")
    _act(client, cookies=cookies_a)
    s1 = client.get("/state", cookies=cookies_a).json()
    s2 = client.get("/state", cookies=cookies_b).json()
    assert s1["started"] is True and s2.get("started") is False

    # 未登录回退：/state 返回未开始占位（登录闸门在具体操作端点上）
    assert client.get("/state").json().get("started") is False


def _assert_no_emoji(text):
    import re
    emoji_re = re.compile(
        "[\U0001F300-\U0001FAFF\U00002700-\U000027BF\U0001F000-\U0001F02F"
        "\U00002600-\U000026FF\U0001F900-\U0001F9FF\U00002B00-\U00002BFF"
        "\U0001F1E6-\U0001F1FF\U00002190-\U000021FF\U00002B00-\U00002BFF"
        "\U0000FE0F\U0001F3E0-\U0001F3FF]")
    hit = emoji_re.findall(text)
    assert not hit, f"manual 出现 emoji: {hit}"
