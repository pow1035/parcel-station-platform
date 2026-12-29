# -*- coding: utf-8 -*-
"""
school.py · 平台层：账号、会话、整轮实训（run）、学生状态、提交、成绩

职责（与经营内核严格分层）：
- 账号：学校邮箱注册（@buct.edu.cn）、scrypt 密码哈希、角色 student/teacher、
  服务端 session（HttpOnly cookie 对应 token -> session 行）。
- 整轮控制：runs 表只有 waiting/active/closed 三态；同一时间至多一个 active；
  closed 可重结算（只重算成绩，不重开提交）；closed 可开启下一轮（新 run，学生账号不变）。
- 学生数据：student_states / submissions / scores 全部按 (run_id, email) 唯一，
  每轮重新初始化，不复用上一轮任何经营数据。
- 成绩公布：出分前 /api/school/* 不向外返回任何学生终期分或排名；
  统一结算在一个数据库事务里完成（写 scores -> run 置 closed -> published 置位）。

红线：本模块不改动经营模型与评分公式——终期评分数字 100% 由 GameEngine.finish
（station_graph.math_core 口径）算出，这里只负责把分数落库、排名与公布。
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import threading
import time
from pathlib import Path
from typing import Optional

from station_graph.config import MONTHLY_TOTAL_PERIODS  # 7 期，课程口径唯一来源

SCHOOL_EMAIL_SUFFIX = "@buct.edu.cn"
TEACHER_EMAIL = "2024060020@buct.edu.cn"
RUN_WAITING, RUN_ACTIVE, RUN_CLOSED = "waiting", "active", "closed"

SESSION_TTL_MS = 7 * 24 * 60 * 60 * 1000        # 7 天
SESSION_COOKIE = "station_session"

_INIT_SQL = """
CREATE TABLE IF NOT EXISTS users (
  email       TEXT PRIMARY KEY,          -- 全小写，全局唯一
  name        TEXT NOT NULL,
  role        TEXT NOT NULL DEFAULT 'student',
  salt        TEXT NOT NULL,
  hash        TEXT NOT NULL,
  created_at  TEXT NOT NULL,
  updated_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
  token       TEXT PRIMARY KEY,
  email       TEXT NOT NULL,
  created_at  TEXT NOT NULL,
  expires_at  INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  round_no    INTEGER NOT NULL,
  status      TEXT NOT NULL DEFAULT 'waiting',   -- waiting / active / closed
  started_at  TEXT,
  closed_at   TEXT,
  published   INTEGER NOT NULL DEFAULT 0,
  bench       REAL,
  created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS student_states (
  run_id      INTEGER NOT NULL,
  email       TEXT NOT NULL,
  state       TEXT NOT NULL,             -- GameEngine 跨期状态 JSON（含 history）
  updated_at  TEXT NOT NULL,
  PRIMARY KEY (run_id, email)
);
CREATE TABLE IF NOT EXISTS submissions (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id      INTEGER NOT NULL,
  email       TEXT NOT NULL,
  period      INTEGER NOT NULL,
  decision    TEXT NOT NULL,             -- 学生本期决策 JSON
  result      TEXT,                      -- 本期结算 JSON（执行成功后回填）
  locked      INTEGER NOT NULL DEFAULT 0,-- 结算后整轮锁定置 1
  created_at  TEXT NOT NULL,
  UNIQUE (run_id, email, period)
);
CREATE TABLE IF NOT EXISTS scores (
  run_id      INTEGER NOT NULL,
  email       TEXT NOT NULL,
  final_score REAL,
  rank        INTEGER,                   -- NULL = 未参与排名（未完成 / 出局）
  completed   INTEGER NOT NULL DEFAULT 0,
  unfinished  INTEGER NOT NULL DEFAULT 0,-- 教师强制结束时未走完 7 期置 1
  terminated  INTEGER NOT NULL DEFAULT 0,
  detail      TEXT,                      -- finish 返回的明细 JSON
  PRIMARY KEY (run_id, email)
);
CREATE TABLE IF NOT EXISTS meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS stage_states (
  email       TEXT NOT NULL,
  stage_key   TEXT NOT NULL,
  state       TEXT NOT NULL,
  updated_at  TEXT NOT NULL,
  PRIMARY KEY (email, stage_key)
);
"""


def _now_ms() -> int:
    return int(time.time() * 1000)


def _iso(ts: Optional[float] = None) -> str:
    import datetime
    if ts is None:
        ts = time.time()
    return datetime.datetime.fromtimestamp(ts).isoformat(timespec="seconds")


def normalize_email(email: str) -> str:
    return str(email or "").strip().lower()


def is_school_email(email: str) -> bool:
    e = normalize_email(email)
    return bool(e) and e.endswith(SCHOOL_EMAIL_SUFFIX) and e.count("@") == 1


class SchoolError(Exception):
    """平台层业务错误：main.py 统一转 400/403/409。"""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def hash_password(password: str, salt: str) -> str:
    return hashlib.scrypt(
        str(password).encode("utf-8"), salt=salt.encode("utf-8"), n=16384, r=8, p=1, dklen=64
    ).hex()


def verify_password(password: str, salt: str, expected: str) -> bool:
    try:
        actual = bytes.fromhex(hash_password(password, salt))
        want = bytes.fromhex(expected)
        return hmac.compare_digest(actual, want)
    except Exception:
        return False


class SchoolStore:
    """SQLite 平台层。写入集中在 self._lock（进程内）+ SQLite 事务（落盘原子性）。

    thread 模型：GameEngine 的 action 在线程池里跑，FastAPI 并发进来的
    学生提交与教师控制都会撞这张库，所有写路径与事务统一拿 self._lock。
    """

    def __init__(self, data_dir: Path):
        self._data_dir = Path(data_dir)
        self._data_dir.mkdir(parents=True, exist_ok=True)
        self._db_path = self._data_dir / "school.db"
        self._lock = threading.RLock()
        self._conn: Optional[sqlite3.Connection] = None
        self._connect()
        self._ensure_teacher()

    # ---------------- 连接 ----------------
    def _connect(self) -> None:
        first = not self._db_path.exists()
        conn = sqlite3.connect(str(self._db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript(_INIT_SQL)
        conn.commit()
        self._conn = conn
        if first:
            self._conn.execute(
                "INSERT OR IGNORE INTO meta(key, value) VALUES('current_run', '0')")
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    def _db(self) -> sqlite3.Connection:
        if self._conn is None:
            self._connect()
        return self._conn

    # ---------------- 教师预置账号 ----------------
    def _ensure_teacher(self) -> None:
        """教师账号预置：不存在则创建；存在则只把角色改为 teacher，不动密码姓名。"""
        with self._lock:
            db = self._db()
            row = db.execute("SELECT email, role FROM users WHERE email=?",
                             (TEACHER_EMAIL,)).fetchone()
            if row is None:
                pw = os.environ.get("STATION_TEACHER_PASSWORD") or "teacher-2026"
                salt = secrets.token_hex(16)
                db.execute(
                    "INSERT INTO users(email, name, role, salt, hash, created_at, updated_at) "
                    "VALUES(?,?,?,?,?,?,?)",
                    (TEACHER_EMAIL, "教师", "teacher", salt,
                     hash_password(pw, salt), _iso(), _iso()))
            elif row["role"] != "teacher":
                db.execute("UPDATE users SET role='teacher', updated_at=? WHERE email=?",
                           (_iso(), TEACHER_EMAIL))
            db.commit()

    # ---------------- 账号 ----------------
    def signup(self, name: str, email: str, password: str) -> dict:
        e = normalize_email(email)
        if not e or not password:
            raise SchoolError("请输入邮箱和密码")
        if not is_school_email(e):
            raise SchoolError("请使用学校邮箱注册，否则无法记录成绩", 400)
        if len(str(password)) < 6:
            raise SchoolError("密码至少 6 位")
        if e == TEACHER_EMAIL:
            # 教师邮箱不允许公开注册：走登录即可（预置账号由后台保证存在）
            raise SchoolError("该邮箱为教师账号，请直接登录")
        display = str(name or "").strip() or e.split("@", 1)[0]
        with self._lock:
            db = self._db()
            exists = db.execute("SELECT email FROM users WHERE email=?", (e,)).fetchone()
            if exists:
                raise SchoolError("该邮箱已被注册，请直接登录")
            salt = secrets.token_hex(16)
            db.execute(
                "INSERT INTO users(email, name, role, salt, hash, created_at, updated_at) "
                "VALUES(?,?,?,?,?,?,?)",
                (e, display, "student", salt, hash_password(password, salt), _iso(), _iso()))
            db.commit()
        return self.get_user(e)

    def login(self, email: str, password: str) -> dict:
        """登录校验成功后创建服务端 session；返回 (session_row, user_dict)。"""
        e = normalize_email(email)
        with self._lock:
            db = self._db()
            user = db.execute("SELECT * FROM users WHERE email=?", (e,)).fetchone()
            if user is None or not verify_password(password, user["salt"], user["hash"]):
                raise SchoolError("邮箱或密码不正确", 401)
            token = secrets.token_hex(32)
            db.execute("INSERT INTO sessions(token, email, created_at, expires_at) VALUES(?,?,?,?)",
                       (token, e, _iso(), _now_ms() + SESSION_TTL_MS))
            db.execute("DELETE FROM sessions WHERE expires_at < ?", (_now_ms(),))
            db.commit()
        return token, self.get_user(e)

    def logout(self, token: str) -> None:
        if not token:
            return
        with self._lock:
            db = self._db()
            db.execute("DELETE FROM sessions WHERE token=?", (token,))
            db.commit()

    def session_user(self, token: str) -> Optional[dict]:
        if not token:
            return None
        with self._lock:
            db = self._db()
            row = db.execute("SELECT * FROM sessions WHERE token=?", (token,)).fetchone()
            if row is None or int(row["expires_at"]) <= _now_ms():
                if row is not None:
                    db.execute("DELETE FROM sessions WHERE token=?", (token,))
                    db.commit()
                return None
            return self.get_user(row["email"])

    def get_user(self, email: str) -> dict:
        with self._lock:
            row = self._db().execute(
                "SELECT email, name, role, created_at, updated_at FROM users WHERE email=?",
                (normalize_email(email),)).fetchone()
        if row is None:
            raise SchoolError("用户不存在", 404)
        return dict(row)

    def all_students(self) -> list:
        with self._lock:
            rows = self._db().execute(
                "SELECT email, name, created_at FROM users WHERE role='student' "
                "ORDER BY created_at ASC, email ASC").fetchall()
        return [dict(r) for r in rows]

    # ---------------- 整轮（run）生命周期 ----------------
    def current_run(self) -> Optional[dict]:
        with self._lock:
            db = self._db()
            row = db.execute("SELECT value FROM meta WHERE key='current_run'").fetchone()
            run_id = int(row["value"]) if row and str(row["value"]).strip() else 0
            if not run_id:
                return None
            r = db.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        return dict(r) if r else None

    def _current_run_locked(self, db) -> Optional[dict]:
        row = db.execute("SELECT value FROM meta WHERE key='current_run'").fetchone()
        run_id = int(row["value"]) if row and str(row["value"]).strip() else 0
        if not run_id:
            return None
        r = db.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        return dict(r) if r else None

    def list_runs(self) -> list:
        with self._lock:
            rows = self._db().execute(
                "SELECT * FROM runs ORDER BY round_no DESC, id DESC").fetchall()
        return [dict(r) for r in rows]

    def get_run(self, run_id: int) -> Optional[dict]:
        with self._lock:
            r = self._db().execute("SELECT * FROM runs WHERE id=?", (int(run_id),)).fetchone()
        return dict(r) if r else None

    def run_state(self) -> dict:
        """当前 run 概览（公开口径：不含任何成绩数字）。"""
        cur = self.current_run()
        if cur is None:
            return {"run_id": None, "round_no": 0, "status": "none"}
        return {
            "run_id": cur["id"], "round_no": cur["round_no"], "status": cur["status"],
            "started_at": cur["started_at"], "closed_at": cur["closed_at"],
            "published": bool(cur["published"]),
        }

    def start_run(self) -> dict:
        """开始本轮实训：waiting -> active；同一时间只允许一个 active。"""
        with self._lock:
            db = self._db()
            cur = self._current_run_locked(db)
            if cur is None:
                raise SchoolError("还没有轮次：请先点「开启下一轮」创建第 1 轮", 409)
            if cur["status"] == RUN_ACTIVE:
                raise SchoolError("本轮实训已在进行中", 409)
            if cur["status"] == RUN_CLOSED:
                raise SchoolError("本轮已结束出分，不能重新开放；只能重新结算或开启下一轮", 409)
            db.execute("UPDATE runs SET status='active', started_at=? WHERE id=?",
                       (_iso(), cur["id"]))
            db.commit()
            return self.run_state()

    def close_run(self, force: bool = False) -> dict:
        """结束本轮实训并出分：整轮在同一个事务里完成。

        事务内：锁定本轮所有提交 -> 读取所有学生累计经营数据 ->
        按 B=min(18万, max(16万, 本轮最高存活利润)) 统一算终期分 -> 写成绩 ->
        run 置 closed + 公布 -> 全班提交锁定。未完成学生标记 unfinished，不参与排名。
        """
        from game_engine import ScoreCalc
        with self._lock:
            db = self._db()
            cur = self._current_run_locked(db)
            if cur is None:
                raise SchoolError("还没有轮次可结束", 409)
            if cur["status"] != RUN_ACTIVE:
                raise SchoolError("只有进行中的轮次才能结束出分", 409)
            run_id = cur["id"]
            rows = db.execute("SELECT * FROM student_states WHERE run_id=?", (run_id,)).fetchall()
            # 空轮次：仅 force=true 时允许关闭（全班记缺交、无成绩）；不强制则明确提示
            if not rows and not force:
                raise SchoolError("本轮还没有任何学生开始经营；确认强制结束将全班记为缺交、无成绩，请再按一次强制结束", 409)
            # 预检未完成名单：不强制时先拦下来让前端弹确认
            decoded = [(r["email"], self._decode_state(r["state"])) for r in rows]
            unfinished_emails = [
                email for email, st in decoded if not ScoreCalc.is_done(st)]
            if unfinished_emails and not force:
                raise SchoolError("UNFINISHED:" + ",".join(unfinished_emails), 409)

            # 统一基准：全班（本轮）最高存活利润 -> 基准带（公式取自 config 常量）
            profits = [ScoreCalc.total_profit_of(st)
                       for _email, st in decoded
                       if st and not st.get("terminated") and ScoreCalc.is_done(st)]
            bench = ScoreCalc.bench_from_profits(profits)

            try:
                db.execute("BEGIN")
                db.execute("UPDATE submissions SET locked=1 WHERE run_id=?", (run_id,))
                scores_payload = []
                for email, st in decoded:
                    detail = None
                    if ScoreCalc.is_done(st):
                        try:
                            detail = ScoreCalc.finish_from_state(st, bench)
                        except Exception:
                            detail = None
                    completed = 1 if detail else 0
                    terminated = 1 if (st.get("terminated") if st else False) else 0
                    unfinished = 0 if completed else 1
                    final_score = float(detail.get("final_score")) if detail else None
                    db.execute(
                        "INSERT INTO scores(run_id, email, final_score, rank, completed, "
                        "unfinished, terminated, detail) VALUES(?,?,?,?,?,?,?,?) "
                        "ON CONFLICT(run_id, email) DO UPDATE SET final_score=excluded.final_score, "
                        "rank=NULL, completed=excluded.completed, unfinished=excluded.unfinished, "
                        "terminated=excluded.terminated, detail=excluded.detail",
                        (run_id, email, final_score, None, completed, unfinished,
                         terminated, json.dumps(detail, ensure_ascii=False) if detail else None))
                    scores_payload.append({
                        "email": email, "final_score": final_score,
                        "completed": completed == 1, "unfinished": unfinished == 1,
                        "terminated": terminated == 1,
                    })
                # 排名：存活完成者按分降序；未完成与出局不参与排名（rank 保持 NULL）
                ranked = [s for s in scores_payload
                          if s["completed"] and not s["terminated"] and s["final_score"] is not None]
                ranked.sort(key=lambda s: -float(s["final_score"]))
                for i, s in enumerate(ranked, 1):
                    db.execute("UPDATE scores SET rank=? WHERE run_id=? AND email=?",
                               (i, run_id, s["email"]))
                db.execute(
                    "UPDATE runs SET status='closed', closed_at=?, published=1, bench=? "
                    "WHERE id=?", (_iso(), float(bench), run_id))
                db.commit()
            except Exception:
                db.rollback()
                raise
            summary = self.settle_summary(run_id)
            summary["bench"] = round(float(bench), 2)
            return summary

    def resettle(self) -> dict:
        """重新结算：只按已固定 detail 重排名次，不改 closed 状态、不重开提交。"""
        with self._lock:
            db = self._db()
            cur = self._current_run_locked(db)
            if cur is None or cur["status"] != RUN_CLOSED:
                raise SchoolError("只有已结束出分的轮次才能重新结算", 409)
            run_id = cur["id"]
            db.execute("BEGIN")
            try:
                rows = db.execute("SELECT * FROM scores WHERE run_id=?", (run_id,)).fetchall()
                ranked = []
                for r in rows:
                    if r["completed"] and not r["terminated"] and r["final_score"] is not None:
                        ranked.append({"email": r["email"], "final_score": r["final_score"]})
                ranked.sort(key=lambda s: -float(s["final_score"]))
                db.execute("UPDATE scores SET rank=NULL WHERE run_id=?", (run_id,))
                for i, s in enumerate(ranked, 1):
                    db.execute("UPDATE scores SET rank=? WHERE run_id=? AND email=?",
                               (i, run_id, s["email"]))
                db.commit()
            except Exception:
                db.rollback()
                raise
            return self.settle_summary(run_id)

    def bootstrap_first_run(self) -> dict:
        """初始化第一条轮次（仅测试与管理员脚本使用；生产用教师「开启下一轮」流程）。"""
        with self._lock:
            db = self._db()
            cur = self._current_run_locked(db)
            if cur is not None:
                return self.run_state()
            c = db.execute("INSERT INTO runs(round_no, status, created_at) VALUES(?,?,?)",
                           (1, RUN_WAITING, _iso()))
            db.execute("UPDATE meta SET value=? WHERE key='current_run'", (str(int(c.lastrowid)),))
            db.commit()
            return self.run_state()

    def next_run(self) -> dict:
        """开启下一轮：只有 closed 轮才能开启（waiting/active 都拒绝），防止连点堆轮次。"""
        with self._lock:
            db = self._db()
            cur = self._current_run_locked(db)
            if cur is None:
                # 从零开始：允许创建第 1 轮（教师端空态按钮即此语义）
                c = db.execute("INSERT INTO runs(round_no, status, created_at) VALUES(?,?,?)",
                               (1, RUN_WAITING, _iso()))
                db.execute("UPDATE meta SET value=? WHERE key='current_run'", (str(int(c.lastrowid)),))
                db.commit()
                return self.run_state()
            if cur["status"] == RUN_ACTIVE:
                raise SchoolError("当前轮次还没结束出分，不能开启下一轮", 409)
            if cur["status"] == RUN_WAITING:
                raise SchoolError("当前轮次还没开始，无需开启下一轮；请直接点「开始本轮实训」", 409)
            next_no = (int(cur["round_no"]) if cur else 0) + 1
            c = db.execute("INSERT INTO runs(round_no, status, created_at) VALUES(?,?,?)",
                           (next_no, RUN_WAITING, _iso()))
            run_id = int(c.lastrowid)
            db.execute("UPDATE meta SET value=? WHERE key='current_run'", (str(run_id),))
            db.commit()
            return self.run_state()

    # ---------------- 学生数据（run_id + email 隔离） ----------------
    def get_student_state(self, run_id: int, email: str) -> Optional[dict]:
        with self._lock:
            row = self._db().execute(
                "SELECT state FROM student_states WHERE run_id=? AND email=?",
                (run_id, normalize_email(email))).fetchone()
        return self._decode_state(row["state"]) if row else None

    def put_student_state(self, run_id: int, email: str, state: dict) -> None:
        with self._lock:
            db = self._db()
            db.execute(
                "INSERT INTO student_states(run_id, email, state, updated_at) VALUES(?,?,?,?) "
                "ON CONFLICT(run_id, email) DO UPDATE SET state=excluded.state, "
                "updated_at=excluded.updated_at",
                (run_id, normalize_email(email),
                 json.dumps(state, ensure_ascii=False), _iso()))
            db.commit()

    def add_submission(self, run_id: int, email: str, period: int,
                       decision: dict, result: Optional[dict]) -> None:
        with self._lock:
            db = self._db()
            db.execute(
                "INSERT INTO submissions(run_id, email, period, decision, result, created_at) "
                "VALUES(?,?,?,?,?,?) ON CONFLICT(run_id, email, period) DO UPDATE SET "
                "decision=excluded.decision, result=excluded.result",
                (run_id, normalize_email(email), int(period),
                 json.dumps(decision, ensure_ascii=False),
                 json.dumps(result, ensure_ascii=False) if result else None, _iso()))
            db.commit()

    def submissions_of(self, run_id: int, email: str) -> list:
        with self._lock:
            rows = self._db().execute(
                "SELECT period, decision, result, created_at, locked FROM submissions "
                "WHERE run_id=? AND email=? ORDER BY period ASC",
                (run_id, normalize_email(email))).fetchall()
        out = []
        for r in rows:
            out.append({
                "period": int(r["period"]),
                "decision": json.loads(r["decision"]) if r["decision"] else {},
                "result": json.loads(r["result"]) if r["result"] else None,
                "created_at": r["created_at"], "locked": bool(r["locked"]),
            })
        return out

    def roster(self, run_id: int) -> list:
        """教师端花名册：姓名、邮箱、当前期次、完成/缺交。不含任何成绩数字。"""
        students = self.all_students()
        out = []
        with self._lock:
            db = self._db()
            for s in students:
                email = s["email"]
                row = db.execute(
                    "SELECT state FROM student_states WHERE run_id=? AND email=?",
                    (run_id, email)).fetchone()
                period, started, done, missing = None, False, False, False
                if row is not None:
                    st = self._decode_state(row["state"])
                    started = True
                    period = int(st.get("period", 1))
                    done = bool(st.get("finished")) or bool(st.get("terminated")) or \
                        int(st.get("period", 1)) > MONTHLY_TOTAL_PERIODS
                    missing = period <= 1 and not (st.get("history") or [])
                out.append({
                    "email": email, "name": s["name"],
                    "period": period, "started": started,
                    "completed": done, "missing": missing or not started,
                })
        return out

    # ---------------- 成绩（仅 published 后对外可见） ----------------
    def scores_visible(self, run_id: int) -> bool:
        cur = None
        with self._lock:
            r = self._db().execute("SELECT published, status FROM runs WHERE id=?",
                                   (run_id,)).fetchone()
            cur = dict(r) if r else None
        return bool(cur and cur["published"] and cur["status"] == RUN_CLOSED)

    def my_result(self, run_id: int, email: str) -> Optional[dict]:
        """学生自己的终期结果：成绩公布前一律返回 None（后端闸门，不靠前端隐藏）。"""
        if not self.scores_visible(run_id):
            return None
        with self._lock:
            r = self._db().execute(
                "SELECT * FROM scores WHERE run_id=? AND email=?",
                (run_id, normalize_email(email))).fetchone()
        if r is None:
            return None
        out = {
            "email": r["email"],
            "final_score": r["final_score"],
            "rank": r["rank"],
            "completed": bool(r["completed"]),
            "unfinished": bool(r["unfinished"]),
            "terminated": bool(r["terminated"]),
            "detail": json.loads(r["detail"]) if r["detail"] else None,
        }
        return out

    def score_table(self, run_id: int, include_emails: bool = True) -> Optional[list]:
        """教师端成绩表（导出同源）。成绩公布前返回 None。"""
        if not self.scores_visible(run_id):
            return None
        names = {s["email"]: s["name"] for s in self.all_students()}
        with self._lock:
            rows = self._db().execute(
                "SELECT * FROM scores WHERE run_id=?", (run_id,)).fetchall()
        out = []
        for r in rows:
            item = {
                "final_score": r["final_score"], "rank": r["rank"],
                "completed": bool(r["completed"]), "unfinished": bool(r["unfinished"]),
                "terminated": bool(r["terminated"]),
            }
            if include_emails:
                item["email"] = r["email"]
                item["name"] = names.get(r["email"], r["email"])
            out.append(item)
        out.sort(key=lambda x: (x["rank"] is None,
                                x["rank"] if x["rank"] is not None else 10 ** 9))
        return out

    def settle_summary(self, run_id: int) -> dict:
        """结束出分后的公布摘要（教师端确认用）。"""
        table = self.score_table(run_id) or []
        return {
            "run_id": run_id,
            "published": True,
            "ranked": sum(1 for x in table if x["rank"] is not None),
            "unfinished": [x.get("email") for x in table if x.get("unfinished")],
            "terminated": sum(1 for x in table if x.get("terminated")),
        }

    # ---------------- 教师专用：批处理基准（评分内核需要全班口径） ----------------
    def run_bench(self, run_id: int) -> float:
        """本轮最高存活利润 -> 基准带（教师预览用；正式结算在 close_run 事务内再算一次）。"""
        from game_engine import ScoreCalc
        with self._lock:
            rows = self._db().execute(
                "SELECT state FROM student_states WHERE run_id=?", (run_id,)).fetchall()
        profits = []
        for r in rows:
            st = self._decode_state(r["state"])
            if not st or st.get("terminated") or not ScoreCalc.is_done(st):
                continue
            profits.append(ScoreCalc.total_profit_of(st))
        return ScoreCalc.bench_from_profits(profits)

    @staticmethod
    def _decode_state(raw) -> Optional[dict]:
        if not raw:
            return None
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    # ---------------- 阶段一 / 三 / 四独立进度（按 email + stage_key 隔离） ----------------
    def get_stage_state(self, email: str, stage_key: str) -> Optional[dict]:
        with self._lock:
            row = self._db().execute(
                "SELECT state FROM stage_states WHERE email=? AND stage_key=?",
                (normalize_email(email), str(stage_key)),
            ).fetchone()
        return self._decode_state(row["state"]) if row else None

    def save_stage_state(self, email: str, stage_key: str, state: dict) -> None:
        with self._lock:
            db = self._db()
            db.execute(
                "INSERT INTO stage_states(email, stage_key, state, updated_at) VALUES(?,?,?,?) "
                "ON CONFLICT(email, stage_key) DO UPDATE SET state=excluded.state, "
                "updated_at=excluded.updated_at",
                (normalize_email(email), str(stage_key),
                 json.dumps(state, ensure_ascii=False), _iso()),
            )
            db.commit()

    def delete_stage_state(self, email: str, stage_key: str) -> None:
        with self._lock:
            db = self._db()
            db.execute(
                "DELETE FROM stage_states WHERE email=? AND stage_key=?",
                (normalize_email(email), str(stage_key)),
            )
            db.commit()
