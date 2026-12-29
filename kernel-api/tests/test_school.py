# -*- coding: utf-8 -*-
"""平台层验收测试（SQLite + run 生命周期 + 公布闸门）。

覆盖目标条款：
- 注册：仅学校邮箱；教师邮箱不可注册；邮箱大小写不敏感唯一；角色固定 student
- 登录：邮箱+密码；教师预置；密码 scrypt 哈希存储
- 整轮控制：waiting/active/closed 三态；开始/结束/重结算/下一轮；未完成名单预检
- 学生端：非 active 锁提交（423）；成绩公布前后端闸门；只看自己的结果
- 数据：student_states/submissions/scores 按 run_id+email 隔离；重启持久化
- 教师花名册（无成绩数字）；成绩表与导出在公布后才可见
"""
import json
import pathlib

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    import main  # conftest 已隔离 STATION_KERNEL_API_ROOT 与 LLM 强制本地
    with TestClient(main.app) as c:
        yield c


def _fresh(client):
    """清掉 client 的 cookie jar：每个用例都从未登录状态开始（多浏览器语义）。"""
    client.cookies.clear()
    return client


def _reset_school():
    """每个用例从干净库开始：删除 SQLite 文件重建，并把 ENGINE 的 journal 重新指向它。"""
    import main
    import school as SCH
    main.SCHOOL.close()
    db_path = main.DATA_DIR / "school" / "school.db"
    for suffix in ("", "-wal", "-shm"):
        p = pathlib.Path(str(db_path) + suffix)
        if p.exists():
            p.unlink()
    main.SCHOOL = SCH.SchoolStore(main.DATA_DIR / "school")

    def journal(uid, st, executed_period, params, result):
        try:
            run_id_s, email = str(uid).split(":", 1)
            main.SCHOOL.put_student_state(int(run_id_s), email, st)
            if executed_period is not None:
                main.SCHOOL.add_submission(int(run_id_s), email, int(executed_period),
                                           params, result)
        except Exception:
            pass
    main.ENGINE._journal = journal
    main.ENGINE._states.clear()
    main.ENGINE._snapshots.clear()
    return main.SCHOOL


def _login(client, email, password):
    r = client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r


def _signup_student(client, email, name="测试学生"):
    r = client.post("/auth/signup", json={"email": email, "name": name,
                                          "password": "pw123456"})
    assert r.status_code == 200, r.text
    return r


TEACHER = {"email": "2024060020@buct.edu.cn", "password": "teacher-2026"}


# ============================================================
# 注册与角色
# ============================================================
def test_signup_rules(client):
    _fresh(client)
    _reset_school()
    # 非学校邮箱直接拒绝，提示语精确
    r = client.post("/auth/signup", json={"email": "stu@qq.com", "name": "张",
                                          "password": "pw123456"})
    assert r.status_code == 400
    assert "请使用学校邮箱注册，否则无法记录成绩" == r.json()["detail"]

    # 教师邮箱不可公开注册
    r = client.post("/auth/signup", json={"email": "2024060020@buct.edu.cn",
                                          "name": "假教师", "password": "pw123456"})
    assert r.status_code == 400
    assert "教师" in r.json()["detail"]

    # 正常注册：角色固定 student；大小写不同视为同一邮箱
    r = _signup_student(client, "Alice@Buct.edu.cn", "爱丽丝")
    assert r.json()["user"]["role"] == "student"
    r = client.post("/auth/signup", json={"email": "alice@buct.edu.cn",
                                          "name": "再注册", "password": "pw123456"})
    assert r.status_code == 400
    assert "已被注册" in r.json()["detail"]

    # 预置教师存在且为 teacher；登录按角色分流
    t = _login(client, TEACHER["email"], TEACHER["password"]).json()
    assert t["user"]["role"] == "teacher"
    assert t["redirect"] == "/teacher/"
    s = _login(client, "alice@buct.edu.cn", "pw123456").json()
    assert s["redirect"] == "/play/"

    # 错误密码
    r = client.post("/auth/login", json={"email": TEACHER["email"], "password": "wrong"})
    assert r.status_code == 401

    # 密码必须哈希存储：库文件里不允许出现明文
    import main
    db_bytes = (main.DATA_DIR / "school" / "school.db").read_bytes()
    assert b"pw123456" not in db_bytes

    # 学生端不得看到其他学生信息：session 只回自己
    me = client.get("/auth/session").json()
    assert me["authenticated"] is True and me["user"]["role"] == "student"
    client.post("/auth/logout")
    assert client.get("/auth/session").json()["authenticated"] is False


# ============================================================
# 整轮控制：waiting/active/closed + 未完成名单 + 公布闸门
# ============================================================
def _prepare_two_students(client):
    _fresh(client)
    _reset_school()
    _signup_student(client, "s1@buct.edu.cn", "学生一")
    _signup_student(client, "s2@buct.edu.cn", "学生二")
    import main
    main.SCHOOL.bootstrap_first_run()            # run1 waiting（测试环境初始化）
    return main.SCHOOL


def test_run_lifecycle_and_gates(client):
    _fresh(client)
    _reset_school()
    import main
    from fastapi.testclient import TestClient as _TC  # noqa

    # 未登录读轮次状态 -> 401（先于任何登录动作）
    assert client.get("/run/state").status_code == 401
    # 未登录开始轮次 -> 403
    assert client.post("/run/start").status_code == 403

    SCH = _prepare_two_students(client)

    # 轮次 waiting；学生操作 423（等待老师开始本轮实训）
    r = _login(client, TEACHER["email"], TEACHER["password"])
    st = client.get("/run/state").json()
    assert st["status"] == "waiting"
    _login(client, "s1@buct.edu.cn", "pw123456")
    r = client.post("/action", json={"merchant_price": 0.5, "storage_level": 0,
                                     "station_ad": 0, "cabinet_hardware": "低",
                                     "staff_budget": "中"})
    assert r.status_code == 423
    assert "等待老师开始本轮实训" in r.json()["detail"]

    # 学生不能碰控制接口
    for path in ("/run/start", "/run/close", "/run/resettle", "/run/next"):
        r = client.post(path, json={} if path == "/run/close" else None)
        assert r.status_code == 403, path
    assert client.get("/run/roster").status_code == 403

    # 教师开始 -> active；两个学生各执行一期（本地模板，秒级）
    _login(client, TEACHER["email"], TEACHER["password"])
    assert client.post("/run/start").json()["status"] == "active"
    # 同一轮不能重复开始
    assert client.post("/run/start").status_code == 409
    # 开下一轮被拒绝（当前轮 active 未结束）
    assert client.post("/run/next").status_code == 409

    body = {"merchant_price": 0.5, "storage_level": 0, "station_ad": 0,
            "cabinet_hardware": "中", "staff_budget": "中"}
    _login(client, "s1@buct.edu.cn", "pw123456")
    r1 = client.post("/action", json=body)
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    assert d1["state"]["period"] == 2
    assert "__final" not in d1, "学生操作响应不得携带终期成绩"
    # 本期经营结果可见（件量、利润、满意度、投诉）
    res1 = d1["result"]
    for key in ("Q_period", "profit_period", "sat_new", "new_complaint"):
        assert key in res1
    # 终期分不出现在任何学生可读响应
    flat1 = json.dumps(d1, ensure_ascii=False)
    assert "final_score" not in flat1 and "rank" not in flat1

    _login(client, "s2@buct.edu.cn", "pw123456")
    r2 = client.post("/action", json=body)
    assert r2.status_code == 200

    # 花名册：教师可见两人的期次与完成状态；无成绩数字
    _login(client, TEACHER["email"], TEACHER["password"])
    roster = client.get("/run/roster").json()
    assert roster["status"] == "active"
    by_email = {x["email"]: x for x in roster["students"]}
    assert by_email["s1@buct.edu.cn"]["period"] == 2
    assert by_email["s1@buct.edu.cn"]["completed"] is False
    assert by_email["s2@buct.edu.cn"]["missing"] is False
    roster_flat = json.dumps(roster, ensure_ascii=False)
    assert "final_score" not in roster_flat and '"rank"' not in roster_flat

    # 成绩表在公布前不可见
    sc = client.get("/run/scores").json()
    assert sc["scores"] is None and sc["published"] is False

    # 结束预检：有学生未完成 -> 409 + 未完成名单（弹窗数据）
    r = client.post("/run/close", json={})
    assert r.status_code == 409
    assert r.json()["detail"] == "有学生未完成"
    assert set(r.json()["unfinished"]) == {"s1@buct.edu.cn", "s2@buct.edu.cn"}

    # 强制结束：未完成学生标记 unfinished、不参与排名；公布后学生可见自己的结果
    r = client.post("/run/close", json={"force": True})
    assert r.status_code == 200, r.text
    assert r.json()["published"] is True
    st = client.get("/run/state").json()
    assert st["status"] == "closed"

    _login(client, "s1@buct.edu.cn", "pw123456")
    ov = client.get("/run/overview").json()
    assert ov["status"] == "closed"
    assert ov["result"] is not None and ov["result"]["unfinished"] is True
    assert ov["result"]["rank"] is None
    # closed 后不能再提交
    r = client.post("/action", json=body)
    assert r.status_code == 423
    assert "已结束出分" in r.json()["detail"]

    # 教师端：成绩表已可见；导出 CSV 可下载
    _login(client, TEACHER["email"], TEACHER["password"])
    sc = client.get("/run/scores").json()
    assert sc["published"] is True and len(sc["scores"]) == 2
    csv = client.get("/run/export").content.decode("utf-8-sig")
    assert csv.splitlines()[0] == "邮箱,姓名,终期分,排名"
    assert "s1@buct.edu.cn" in csv

    # resettle：只重排名，状态仍 closed，不重开提交
    r = client.post("/run/resettle")
    assert r.status_code == 200
    assert client.get("/run/state").json()["status"] == "closed"
    _login(client, "s1@buct.edu.cn", "pw123456")
    assert client.post("/action", json=body).status_code == 423

    # 开启下一轮：新 waiting run；旧 run closed 且成绩仍可读、不可改
    _login(client, TEACHER["email"], TEACHER["password"])
    nxt = client.post("/run/next").json()
    assert nxt["status"] == "waiting" and nxt["round_no"] == 2
    rounds = client.get("/run/rounds").json()["runs"]
    assert len(rounds) == 2
    old = next(x for x in rounds if x["round_no"] == 1)
    assert old["status"] == "closed" and old["published"] is True
    old_scores = client.get(f"/run/round_scores?run_id={old['id']}").json()
    assert old_scores["scores"] and len(old_scores["scores"]) == 2

    # 新一轮：学生数据重新初始化（不复用上一轮），且必须等教师开始
    _login(client, "s1@buct.edu.cn", "pw123456")
    ov = client.get("/run/overview").json()
    assert ov["status"] == "waiting" and ov["game"]["started"] is False
    assert client.post("/action", json=body).status_code == 423


# ============================================================
# 数据落盘与恢复：重启后状态不丢；换设备登录恢复同一进度
# ============================================================
def test_persistence_and_progress_restore(client):
    _fresh(client)
    _prepare_two_students(client)
    import main
    import school as SCH
    _login(client, TEACHER["email"], TEACHER["password"])
    client.post("/run/start")
    body = {"merchant_price": 0.55, "storage_level": 1, "station_ad": 0,
            "cabinet_hardware": "低", "staff_budget": "中"}
    _login(client, "s1@buct.edu.cn", "pw123456")
    r = client.post("/action", json=body)
    assert r.status_code == 200
    state_after = r.json()["state"]

    # 模拟服务重启：SCHOOL 从同一数据库文件重新打开（不删库）+ ENGINE 内存清空
    main.SCHOOL.close()
    main.SCHOOL = SCH.SchoolStore(main.DATA_DIR / "school")

    def journal(uid, st, executed_period, params, result):
        try:
            run_id_s, email = str(uid).split(":", 1)
            main.SCHOOL.put_student_state(int(run_id_s), email, st)
            if executed_period is not None:
                main.SCHOOL.add_submission(int(run_id_s), email, int(executed_period),
                                           params, result)
        except Exception:
            pass
    main.ENGINE._journal = journal
    main.ENGINE._states.clear()
    main.ENGINE._snapshots.clear()
    _login(client, "s1@buct.edu.cn", "pw123456")
    ov = client.get("/run/overview").json()
    assert ov["game"]["started"] is True, "重启后必须从数据库恢复进度"
    assert ov["game"]["period"] == state_after["period"] == 2
    assert len(ov["game"]["history"]) == 1
    assert ov["game"]["total_profit"] == state_after["total_profit"]

    # 提交记录在库（期次、决策、时间）；决策按引擎内部口径 p_m/storage/A/H/S
    subs = main.SCHOOL.submissions_of(main.SCHOOL.current_run()["id"], "s1@buct.edu.cn")
    assert len(subs) == 1 and subs[0]["period"] == 1
    assert subs[0]["decision"]["p_m"] == 0.55
    assert subs[0]["locked"] is False


# ============================================================
# 排名：完成者按分排序；未完成与出局不占名次
# ============================================================
def test_ranking_rules(client):
    _fresh(client)
    SCH = _prepare_two_students(client)
    import main
    from game_engine import fresh_state, ScoreCalc
    from station_graph.graph import GRAPH
    from station_graph import llm_client

    def replay(periods=7, hw="中", staff="中"):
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

    _login(client, TEACHER["email"], TEACHER["password"])
    client.post("/run/start")
    rid = main.SCHOOL.current_run()["id"]
    # 学生一：完整 7 期（中设备）
    main.SCHOOL.put_student_state(rid, "s1@buct.edu.cn", replay())
    # 学生二：只交 1 期（未完成）
    main.SCHOOL.put_student_state(rid, "s2@buct.edu.cn", replay(periods=1))

    summary = main.SCHOOL.close_run(force=True)
    assert summary["published"] is True
    table = main.SCHOOL.score_table(rid)
    done = [x for x in table if x["email"] == "s1@buct.edu.cn"][0]
    undone = [x for x in table if x["email"] == "s2@buct.edu.cn"][0]
    assert done["completed"] is True and done["rank"] == 1 and done["final_score"] > 0
    assert undone["unfinished"] is True and undone["rank"] is None
    # 基准带：单班最高存活利润不足 16 万 -> B 抬到下限 16 万（内部明细验证）
    row = main.SCHOOL.my_result(rid, "s1@buct.edu.cn")
    assert row["detail"]["bench"] == pytest.approx(160000.0)
