# -*- coding: utf-8 -*-
"""
kernel-api · 多智能体快递驿站平台 FastAPI 内核服务

包装只读的 C 项目（station_graph 包），提供：
- 游戏进程：/state /action /reset /history /finish
- 排行榜：/leaderboard /leaderboard/reset（C app.py 同口径）
- 速查手册：/manual（常量全部取自 station_graph.config，不硬编码，无波浪号无 emoji）
- 对话层：/chat/conversations CRUD + SSE 流（平行空间，不读写计分状态）
- LLM 状态：/llm/status（另有 /llm/force-local 测试辅助开关）

启动（在 kernel-api 目录）：.venv/bin/python -m uvicorn main:app --port 8790
说明：模块导入早期把 cwd 切到内核根目录（默认 engine/），使 station_graph.llm_client 的
load_dotenv() 能读到可选的 .env（ARK_API_KEY 等）；sys.path 同时指向内核根目录。
"""
import asyncio
import json
import os
import re
import sys
import threading
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
C_ROOT = os.environ.get("STATION_C_ROOT", str(_REPO_ROOT / "engine"))
KERNEL_API_ROOT = Path(os.environ.get(
    "STATION_KERNEL_API_ROOT", str(Path(__file__).resolve().parent))).resolve()

# 1) kernel-api 自身模块可导入（绝对路径，避免 cwd 变化影响）
if str(KERNEL_API_ROOT) not in sys.path:
    sys.path.insert(0, str(KERNEL_API_ROOT))
# 2) cwd 切到 C 根目录（load_dotenv 读 C 的 .env），sys.path 指向 C 根目录
os.chdir(C_ROOT)
if C_ROOT not in sys.path:
    sys.path.insert(0, C_ROOT)

import concurrent.futures  # noqa: E402

from fastapi import FastAPI, HTTPException, Request, Response  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402
from sse_starlette.sse import EventSourceResponse  # noqa: E402

from station_graph import chat_bot  # noqa: E402
from station_graph.llm_client import (  # noqa: E402
    llm_available, set_force_local,
)

from game_engine import GameEngine, GameError, ScoreCalc, game_context, sanitize  # noqa: E402
from chat_service import ChatStore, ChatError  # noqa: E402
from provider_store import ProviderStore, ProviderError, list_models, test_chat  # noqa: E402
import narrative_agents as NA  # noqa: E402
import llm_tuning  # noqa: E402
from narrative_store import NarrativeStore  # noqa: E402
import web_tools  # noqa: E402
import school as SCH  # noqa: E402

DATA_DIR = KERNEL_API_ROOT / "data"

# GRAPH 首次 invoke 慢（真实 LLM 约 60-80 秒，本地模板秒级），同步端点放线程池执行
EXECUTOR = concurrent.futures.ThreadPoolExecutor(max_workers=4, thread_name_prefix="graph")

app = FastAPI(title="kernel-api", version="1.0.0")

# llm_client 的 ARK_* 是进程级全局，进程内只有一份。
# 互斥点放在「发出请求」那一瞬（见 llm_tuning 代理层），而不是整个调用期间，
# 否则多个 Agent 会退化成串行排队。
LLM_LOCK = threading.RLock()

# 把推理强度开到最大 + 网关限流重试（运行时包装，C 源码零改动）
llm_tuning.install(gate=LLM_LOCK, apply=lambda uid: PROVIDER.apply_for(uid))


class llm_for:
    """with llm_for(uid): ... 把该 uid 的模型配置应用到 llm_client 全局。

    并发语义（重要）：真正的互斥点不在这个 with 块，而在 llm_tuning 的代理层
    ——它只在对 chat/completions 「发出请求」的那一瞬间持同一把 LLM_LOCK。
    这样多个 Agent 可以真并发：各自应用配置、各自立刻发请求（此刻 header 与 body
    已被 requests 取走），随后各自慢慢读流，互不阻塞。
    如果在这里整段持锁（早期实现），三个 Agent 会退化成串行排队。
    """

    def __init__(self, uid: str):
        self.uid = uid
        self.source = ""

    def __enter__(self):
        self.source = PROVIDER.apply_for(self.uid)
        # 绑定到当前线程：真正的「切配置 + 发请求」由 llm_tuning 代理在同一把锁内完成，
        # 从而既并发安全（不同 uid 不会串 key），又不牺牲并行度。
        self._bind = llm_tuning.bound_uid(self.uid)
        self._bind.__enter__()
        return self

    def __exit__(self, *exc):
        self._bind.__exit__(*exc)
        return False


# 会话即角色：后端判权限只认这里；头直连（本地调试）时无 cookie 视为匿名
ANON = {"email": "", "name": "", "role": "anonymous"}

# SQLite 平台层先建好，ENGINE 的 journal 回调才能在首次跨期变更时安全落盘
SCHOOL = SCH.SchoolStore(DATA_DIR / "school")


def _school_journal(uid: str, st: dict, executed_period, params, result) -> None:
    """ENGINE 跨期变更 -> SQLite（student_states / submissions）。
    uid 形如 "<run_id>:<email>"；解析失败时跳过（本地直连调试的裸 uid）。"""
    try:
        run_id_s, email = str(uid).split(":", 1)
        run_id = int(run_id_s)
    except Exception:
        return
    try:
        SCHOOL.put_student_state(run_id, email, st)
        if executed_period is not None:
            SCHOOL.add_submission(run_id, email, int(executed_period), params, result)
    except Exception as e:
        print(f"[journal] {type(e).__name__}: {e}")


ENGINE = GameEngine(DATA_DIR, journal=_school_journal)
CHAT = ChatStore(DATA_DIR)
PROVIDER = ProviderStore(DATA_DIR)
STORY = NarrativeStore(DATA_DIR)


def user_of(request: Request) -> dict:
    """从 session cookie 解析平台用户；无效/缺失 = anonymous。
    多个同名 cookie 时取第一个（httpx 测试端「显式 cookies 参数在前、jar 在后」，
    显式指定优先；真实浏览器只会有一个）。"""
    token = ""
    for header in request.headers.getlist("cookie"):
        for chunk in header.split(";"):
            kv = chunk.strip()
            if kv.startswith(SCH.SESSION_COOKIE + "=") and not token:
                token = kv.split("=", 1)[1].strip()
    if not token:
        return ANON
    try:
        return SCHOOL.session_user(token) or ANON
    except Exception:
        return ANON


def hydrate(uid: str) -> None:
    """重启/换设备后的内存恢复：内存缺失时从 SQLite 收养该学生的轮次状态。
    学生 uid 形如 "<run_id>:<email>"；其他口径（本地直连调试）不处理。"""
    try:
        run_id_s, email = str(uid).split(":", 1)
        run_id = int(run_id_s)
    except Exception:
        return
    st = SCHOOL.get_student_state(run_id, email)
    if st is not None:
        ENGINE.adopt(uid, st)


def uid_for(request: Request) -> str:
    """经营数据隔离键："<当前 run_id>:<email>"。匿名回退 local-dev（头直连调试）。
    学生数据由此天然按轮次隔离：换 run 即换 namespace，互不串数据。"""
    user = user_of(request)
    if user.get("role") in ("student", "teacher") and user.get("email"):
        cur = SCHOOL.current_run()
        if cur is not None:
            return f"{cur['id']}:{user['email']}"
        return "no-run:" + user["email"]
    return uid_from(request)


def uid_from(request: Request) -> str:
    """用户隔离：请求头 X-OpenWebui-User；缺头回退 query uid；再缺省 local-dev。"""
    uid = (request.headers.get("x-openwebui-user") or "").strip()
    if not uid:
        uid = (request.query_params.get("uid") or "").strip()
    return uid or "local-dev"


def require_student(request: Request) -> dict:
    user = user_of(request)
    if user.get("role") != "student":
        raise HTTPException(status_code=403, detail="请使用学生账号登录后操作")
    return user


def require_teacher(request: Request) -> dict:
    user = user_of(request)
    if user.get("role") not in ("teacher", "admin"):
        raise HTTPException(status_code=403, detail="仅教师账号可以执行该操作")
    return user


def require_run_gate(request: Request, action: str) -> int:
    """学生操作闸门：必须存在当前 run，且只有 active 才允许行动（closed 锁提交）。"""
    cur = SCHOOL.current_run()
    if cur is None:
        raise HTTPException(status_code=423, detail="等待教师开启轮次：当前没有进行中的实训轮次")
    if cur["status"] != SCH.RUN_ACTIVE:
        if cur["status"] == SCH.RUN_WAITING:
            raise HTTPException(status_code=423, detail="等待老师开始本轮实训")
        raise HTTPException(
            status_code=423,
            detail=f"本轮实训已结束出分，提交已锁定；请等待教师开启下一轮（可查看自己的终期结果）")
    return int(cur["id"])


# 平台不内置任何模型：未接入时给用户一句可直接照做的提示，绝不拿模板冒充模型输出。
NOT_CONFIGURED_NOTICE = (
    "尚未接入模型：请先到「模型」页接入你自己的 OpenAI 兼容服务，"
    "接入后剧情反馈与对话都由你的模型实时生成。"
)
LLM_FAILED_NOTICE = (
    "模型调用失败，本期未结算。请检查「模型」页的 Base URL、API Key 与模型名后重试。"
)


# 测试专用：允许强制本地模板（pytest 零网络）。生产环境不设此变量，
# 因此线上既没有模板降级路径，也没有 /llm/force-local 开关。
ALLOW_TEMPLATE = os.environ.get("STATION_ALLOW_TEMPLATE") == "1"


def llm_broken() -> bool:
    """llm_client 是否已因调用失败熔断（此时 C 会回退本地模板，必须拦住）。

    熔断是 C 的进程级全局，一个人的失败会波及所有人。这里只在「该用户最近一次
    调用确实失败」时才认为对他不可用：apply_for 会在换配置时清掉熔断标志，
    所以别人触发的熔断不会长期压住一个正常用户。
    """
    from station_graph import llm_client as _lc
    return bool(_lc._DISABLED)


def llm_available_for(uid: str) -> bool:
    """该 uid 现在是否真的可以调模型（必要时顺手清掉别人的熔断残留）。"""
    if not PROVIDER.configured(uid):
        return False
    with LLM_LOCK:
        PROVIDER.apply_for(uid)      # 换配置会重置 _DISABLED
        from station_graph import llm_client as _lc
        return bool(_lc.ARK_API_KEY) and not _lc._DISABLED


def require_llm(uid: str) -> None:
    """没有可用模型时直接拒绝：平台不内置模型，也不用模板冒充模型输出。
    模型可能来自用户自己的覆盖，也可能来自平台默认，两者都没有才算未接入。

    注意：llm_available() 读的是 llm_client 的进程级全局 ARK_API_KEY，
    而该全局是按 uid 在真正调用前才写入的。所以这里必须先 apply 一次再判断，
    否则会出现「/provider 显示已接入，但一调用就说不可用」的假阴性。
    """
    if ALLOW_TEMPLATE:      # pytest 零网络通道：强制本地模板，仅测试进程存在
        return
    if not PROVIDER.configured(uid):
        raise HTTPException(status_code=409, detail=NOT_CONFIGURED_NOTICE)
    with LLM_LOCK:
        PROVIDER.apply_for(uid)          # 先让该 uid 的配置生效，再判断可用性
        if not llm_available():
            raise HTTPException(status_code=502, detail=LLM_FAILED_NOTICE)


def game_ctx_of(uid: str) -> dict:
    """当前游戏会话的只读经营快照（供聊天 game_ref 拷贝）。无会话返回空 dict。"""
    st = ENGINE.raw_state(uid)
    return game_context(st) if st else {}


@app.exception_handler(GameError)
async def game_error_handler(_request: Request, exc: GameError):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.exception_handler(ChatError)
async def chat_error_handler(_request: Request, exc: ChatError):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


# ============================================================
# 健康检查 / LLM 状态
# ============================================================
@app.get("/health")
def health():
    return {"ok": True}


@app.get("/llm/status")
def llm_status(request: Request):
    """模型接入状态。available=False 时剧情与对话都不生成内容（无本地模板冒充）。"""
    summary = PROVIDER.summary(uid_for(request))
    return {
        "available": llm_available_for(uid_for(request)),
        "configured": bool(summary["configured"]),
        "model": summary["model"],
        "base_url": summary["base_url"],
        "key_hint": summary["key_hint"],
        "updated_at": summary["updated_at"],
        "source": summary.get("source", ""),
    }


# ------------------------------------------------------------
# 模型接入（用户自带 OpenAI 兼容服务；平台不内置任何模型）
# 配置存 kernel-api/data/provider.json，密钥只留服务端，接口只回掩码。
# ------------------------------------------------------------
@app.get("/provider")
def get_provider(request: Request):
    """当前用户实际生效的接入口径：source=user 表示用了他自己的，default 表示用平台默认。"""
    uid = uid_for(request)
    hydrate(uid)
    s = PROVIDER.summary(uid)
    return {**s,
            "available": llm_available_for(uid),
            "default_summary": PROVIDER.default_summary()}


@app.post("/provider/models")
async def post_provider_models(request: Request):
    """拉取该服务的模型列表。api_key 省略时用已保存的密钥。"""
    uid = uid_for(request)
    hydrate(uid)
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}
    saved = PROVIDER.raw(uid) or {}
    api_key = str(body.get("api_key") or "").strip() or saved.get("api_key", "")
    try:
        models = list_models(str(body.get("base_url") or saved.get("base_url", "")), api_key)
    except ProviderError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"models": models}


@app.post("/provider/test")
async def post_provider_test(request: Request):
    """探活：向所选模型发一句连接测试，确认真的能出字。"""
    uid = uid_for(request)
    hydrate(uid)
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}
    saved = PROVIDER.raw(uid) or {}
    api_key = str(body.get("api_key") or "").strip() or saved.get("api_key", "")
    try:
        reply = test_chat(str(body.get("base_url") or saved.get("base_url", "")),
                          api_key, str(body.get("model") or saved.get("model", "")))
    except ProviderError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"ok": True, "reply": reply}


@app.post("/provider")
async def post_provider(request: Request):
    """保存接入配置并立即生效（写 station_graph.llm_client 的模块全局，C 源码零改动）。"""
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="请求体必须是 JSON 对象")
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="请求体必须是 JSON 对象")
    uid = uid_for(request)
    hydrate(uid)
    try:
        summary = PROVIDER.save(uid,
                                str(body.get("base_url") or ""),
                                str(body.get("model") or ""),
                                body.get("api_key"))
    except ProviderError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {**summary, "available": llm_available_for(uid)}


@app.delete("/provider")
def delete_provider(request: Request):
    """清除该用户自己的覆盖配置，回落到平台默认（不影响其他人）。"""
    uid = uid_for(request)
    hydrate(uid)
    summary = PROVIDER.clear(uid)
    return {**summary, "available": llm_available_for(uid)}


@app.post("/llm/force-local")
async def post_force_local(request: Request):
    """测试辅助（仅 STATION_ALLOW_TEMPLATE=1 时存在）：切换强制本地模板开关。"""
    if not ALLOW_TEMPLATE:
        raise HTTPException(status_code=404, detail="not found")
    try:
        body = await request.json()
    except Exception:
        body = {}
    enabled = bool(body.get("enabled")) if isinstance(body, dict) else False
    set_force_local(enabled)
    return {"ok": True, "force_local": llm_client_force_state()}


def llm_client_force_state() -> bool:
    from station_graph import llm_client as _lc
    return bool(_lc._FORCE_LOCAL)


# ============================================================
# 游戏进程
# ============================================================
@app.get("/state")
def get_state(request: Request):
    uid = uid_for(request)
    hydrate(uid)
    hydrate(uid)
    return ENGINE.state_view(uid)


@app.post("/action")
async def post_action(request: Request):
    user = require_student(request)
    run_id = require_run_gate(request, "action")
    uid = f"{run_id}:{user['email']}"
    hydrate(uid)
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="请求体必须是 JSON 对象")
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="请求体必须是 JSON 对象")
    require_llm(uid)
    loop = asyncio.get_running_loop()

    def _run_with_llm():
        # 整期在图里会连调多个 Agent，必须在同一把锁内跑完，
        # 否则并发时另一个人切了配置，这一期就会串用别人的 key。
        with llm_for(uid):
            return ENGINE.action(uid, body)

    # GRAPH.invoke 同步且慢（真实 LLM 串行多轮），放线程池避免阻塞事件循环
    was_broken = llm_broken()
    result, state = await loop.run_in_executor(EXECUTOR, _run_with_llm)
    # 调用失败会在 llm_client 里熔断并回退 C 的本地模板；这里必须拦住，
    # 不能让模板文本冒充模型输出（本期已回滚，不写历史）。
    if not ALLOW_TEMPLATE and not was_broken and llm_broken():
        ENGINE.rollback_last(uid)
        raise HTTPException(status_code=502, detail=LLM_FAILED_NOTICE)
    # 叙事账本结算：校验本期是否兑现了此前接受的要约（纯只读判断，不改 params 与分数）
    try:
        STORY.settle_promises(uid, int((state or {}).get("period", 1)) - 1, body)
        STORY.set_params(uid, int((state or {}).get("period", 1)) - 1, body)
    except Exception as e:                      # 账本出错不得影响结算结果
        print(f"[story] 结算账本失败：{type(e).__name__}: {e}")
    # 终期评分不出现在学生操作响应里：出分统一在教师「结束本轮实训并出分」事务里完成
    return {"result": sanitize(sanitize_llm_fields(result)), "state": state}


@app.post("/reset")
def post_reset(request: Request):
    # 学生进度由平台管理（run 数据库 + ENGINE 内存一致性）：学生端不能重开一局。
    # 本地调试可带 X-OpenWebui-User 头直连（绕开学生闸门，uid 走旧口径）。
    user = user_of(request)
    if user.get("role") in ("student", "teacher"):
        raise HTTPException(status_code=403, detail="学生不能重开一局：进度由教师轮次统一管理")
    uid = uid_for(request)
    hydrate(uid)
    ENGINE.reset(uid)
    # 重开本局时叙事账本一并清空，否则上一局的承诺会串进新一局
    try:
        STORY.reset(uid)
    except Exception as e:
        print(f"[story] 重置账本失败：{type(e).__name__}: {e}")
    return {"ok": True, "state": ENGINE.state_view(uid)}


@app.get("/history")
def get_history(request: Request):
    uid = uid_for(request)
    hydrate(uid)
    return {"history": ENGINE.history(uid)}


# ============================================================
# 平台层：登录注册 / 整轮控制 / 学生数据 / 成绩公布
# 权限全部在后端判（require_teacher / require_student），不依赖前端隐藏。
# 学生数据与成绩存 SQLite（data/school/school.db），重启不丢。
# ============================================================
def _school_error_handler(exc: SCH.SchoolError):
    status = exc.status if exc.status in (400, 401, 403, 404, 409) else 400
    return JSONResponse(status_code=status, content={"detail": str(exc)})


@app.exception_handler(SCH.SchoolError)
async def school_error_handler(_request: Request, exc: SCH.SchoolError):
    return _school_error_handler(exc)


def _set_session_cookie(response: Response, token: str) -> None:
    max_age = int(SCH.SESSION_TTL_MS / 1000)
    response.set_cookie(
        SCH.SESSION_COOKIE, token, max_age=max_age,
        httponly=True, samesite="lax", path="/")


@app.post("/auth/signup")
async def auth_signup(request: Request, response: Response):
    """学生自助注册：仅学校邮箱；角色固定 student；教师邮箱不可注册。"""
    body = await _safe_json(request)
    email = str(body.get("email") or "")
    user = SCHOOL.signup(str(body.get("name") or ""), email, str(body.get("password") or ""))
    token, sess = SCHOOL.login(email, str(body.get("password") or ""))
    _set_session_cookie(response, token)
    return {"ok": True, "user": sess, "redirect": "/play/"}


@app.post("/auth/login")
async def auth_login(request: Request, response: Response):
    body = await _safe_json(request)
    token, user = SCHOOL.login(str(body.get("email") or ""), str(body.get("password") or ""))
    _set_session_cookie(response, token)
    return {"ok": True, "user": user,
            "redirect": "/teacher/" if user["role"] in ("teacher", "admin") else "/play/"}


@app.post("/auth/logout")
def auth_logout(request: Request, response: Response):
    SCHOOL.logout(request.cookies.get(SCH.SESSION_COOKIE, ""))
    response.delete_cookie(SCH.SESSION_COOKIE, path="/")
    return {"ok": True}


@app.get("/auth/session")
def auth_session(request: Request):
    user = user_of(request)
    if not user.get("email"):
        return {"authenticated": False}
    return {"authenticated": True, "user": {
        "email": user["email"], "name": user["name"], "role": user["role"]}}


async def _safe_json(request: Request) -> dict:
    raw = await request.body()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except Exception:
        raise HTTPException(status_code=400, detail="请求体必须是 JSON 对象")
    return data if isinstance(data, dict) else {}


# ---- 整轮状态与控制 ----
@app.get("/run/state")
def run_state(request: Request):
    """当前轮次状态：登录用户都可读（学生端 2 秒轮询用它）。无成绩数字。"""
    user = user_of(request)
    if not user.get("email"):
        raise HTTPException(status_code=401, detail="请先登录")
    return {"ok": True, **SCHOOL.run_state()}


@app.get("/run/overview")
def run_overview(request: Request):
    """学生端聚合读数：轮次状态 + 我的经营状态 + 成绩是否已公布（自己的）。
    一个接口喂 2 秒轮询，避免多次往返。"""
    user = user_of(request)
    if not user.get("email"):
        raise HTTPException(status_code=401, detail="请先登录")
    cur = SCHOOL.current_run()
    rs = SCHOOL.run_state()
    out = {"ok": True, **rs, "me": {"email": user["email"], "name": user["name"],
                                    "role": user["role"]}}
    if cur is None:
        out["game"] = {"started": False}
        out["result"] = None
        return out
    run_id = int(cur["id"])
    if user.get("role") == "student":
        st = SCHOOL.get_student_state(run_id, user["email"])
        out["game"] = ENGINE.public_state(st) if st else {"started": False}
        # 成绩公布闸门在后端：未公布时 my_result 本身就返回 None
        out["result"] = SCHOOL.my_result(run_id, user["email"])
    else:
        out["game"] = None
        out["result"] = None
    return out


@app.post("/run/start")
def run_start(request: Request):
    require_teacher(request)
    return {"ok": True, **SCHOOL.start_run()}


@app.post("/run/close")
async def run_close(request: Request):
    """结束本轮实训并出分。force=true 时接受未完成学生（标记 unfinished，不参与排名）。"""
    require_teacher(request)
    body = await _safe_json(request)
    force = bool(body.get("force"))
    try:
        return {"ok": True, **SCHOOL.close_run(force=force)}
    except SCH.SchoolError as e:
        if str(e).startswith("UNFINISHED:"):
            return JSONResponse(status_code=409, content={
                "detail": "有学生未完成", "unfinished": str(e)[len("UNFINISHED:"):].split(",")})
        raise


@app.post("/run/resettle")
def run_resettle(request: Request):
    """重新结算：只重算名次，不改变 closed 状态、不重开提交。"""
    require_teacher(request)
    return {"ok": True, **SCHOOL.resettle()}


@app.post("/run/next")
def run_next(request: Request):
    """开启下一轮：新 waiting run，指针前移；旧 run 保持 closed。"""
    require_teacher(request)
    return {"ok": True, **SCHOOL.next_run()}


@app.get("/run/roster")
def run_roster(request: Request):
    """教师端花名册：姓名、邮箱、当前期次、完成/缺交。无成绩数字。"""
    require_teacher(request)
    cur = SCHOOL.current_run()
    if cur is None:
        return {"ok": True, "run_id": None, "status": "none", "students": []}
    return {"ok": True, "run_id": cur["id"], "round_no": cur["round_no"],
            "status": cur["status"], "students": SCHOOL.roster(cur["id"])}


@app.get("/run/scores")
def run_scores(request: Request):
    """教师端成绩表（导出同源）。published 前返回 scores: null（后端闸门）。"""
    require_teacher(request)
    cur = SCHOOL.current_run()
    if cur is None:
        return {"ok": True, "status": "none", "scores": None}
    return {"ok": True, "status": cur["status"], "published": bool(cur["published"]),
            "round_no": cur["round_no"],
            "scores": SCHOOL.score_table(cur["id"])}


@app.get("/run/rounds")
def run_rounds(request: Request):
    """教师端轮次列表：每轮状态/时间/名次人数；点开可看该轮成绩与导出。"""
    require_teacher(request)
    cur = SCHOOL.current_run()
    current_id = int(cur["id"]) if cur else None
    out = []
    for r in SCHOOL.list_runs():
        item = dict(r)
        item["published"] = bool(r["published"])
        table = SCHOOL.score_table(int(r["id"])) if r["published"] else None
        item["ranked_count"] = sum(1 for x in (table or []) if x["rank"] is not None)
        item["is_current"] = current_id == int(r["id"])
        out.append(item)
    return {"ok": True, "runs": out}


@app.get("/run/round_scores")
def run_round_scores(request: Request):
    """指定轮次的成绩（教师端轮次列表点开）。published 前返回 null。"""
    require_teacher(request)
    rid = int(request.query_params.get("run_id") or 0)
    row = SCHOOL.get_run(rid)
    if row is None:
        raise HTTPException(status_code=404, detail="轮次不存在")
    return {"ok": True, "run_id": rid, "round_no": row["round_no"],
            "status": row["status"], "published": bool(row["published"]),
            "scores": SCHOOL.score_table(rid)}


@app.get("/run/export")
def run_export(request: Request):
    """成绩导出 CSV：邮箱、姓名、终期分、排名。仅 published 轮次；公布前 409。"""
    require_teacher(request)
    rid = int(request.query_params.get("run_id") or 0)
    if rid <= 0:
        cur = SCHOOL.current_run()
        rid = int(cur["id"]) if cur else 0
    if rid <= 0:
        raise HTTPException(status_code=404, detail="还没有轮次")
    if not SCHOOL.scores_visible(rid):
        raise HTTPException(status_code=409, detail="成绩尚未公布：结束本轮实训并出分后才能导出")
    table = SCHOOL.score_table(rid) or []
    lines = ["邮箱,姓名,终期分,排名"]
    for x in table:
        fs = "" if x["final_score"] is None else f'{float(x["final_score"]):.1f}'
        rk = "" if x["rank"] is None else str(int(x["rank"]))
        lines.append(f'{x.get("email","")},{x.get("name","")},{fs},{rk}')
    csv = "\ufeff" + "\n".join(lines)          # BOM 让 Excel 正确识别 UTF-8
    return Response(content=csv, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition":
                             f'attachment; filename="scores-run-{rid}.csv"'})


# ============================================================
# 速查手册（常量全部取自 config.py / knowledge.py；无波浪号无 emoji）
# ============================================================


# ============================================================
# 速查手册（常量全部取自 config.py / knowledge.py；无波浪号无 emoji）
# ============================================================
from station_graph.config import (  # noqa: E402
    DAYS_PER_PERIOD, Q0_DAILY, WARN_THRESHOLD, MEETING_THRESHOLD, TERMINATE_THRESHOLD,
    STAFF_MAP, DEVICE_MAP, AD_MAP, STORAGE_MAP, RULER, AD_RULER, STORAGE_RULER,
    TIME_VALUE_PER_MIN, STAGES, MONTHLY_TOTAL_PERIODS,
    SCORE_PROFIT_WEIGHT, SCORE_SUBJECTIVE_WEIGHT,
    PROFIT_BENCH_REF, F_PERIOD, WAGE_PER_PERIOD,
    PROFIT_BENCH_BAND_LOW, PROFIT_BENCH_BAND_HIGH,
    DEMAND_DAILY_CAP, SUPPLY_DAILY_BASE,
    AD_NUISANCE_PER_PIECE,
    SUBJ_SAT_WEIGHT, SUBJ_SURVIVE_WEIGHT, SUBJ_COMPLAINT_WEIGHT, SUBJ_STABLE_WEIGHT,
    SUBJ_COMPLAINT_REF, SUBJ_SAT_REF,
    SAT_GATE_FLOOR_SAT, SAT_GATE_FULL_SAT, PROFIT_GATE_MIN_FACTOR,
    SAT_INIT, EXIT_SCORE_FINAL, R, C_DELIVERY,
    SAT_CRASH_THRESHOLD, CRASH_DISSAT_MULT, CRASH_COMPLAINT_MULT, CRASH_DEMAND_FACTOR,
    SAT_EXIT_THRESHOLD, SAT_EXIT_STREAK, SAT_EXIT_AT_FINAL, BANKRUPTCY_LOSS_PERIODS,
    STORAGE_FEE_BILL_RATIO,
    SAT_RECOVERY_BAND_ADD, SAT_RECOVERY_FLOOR, SAT_RECOVERY_BASE, SAT_RECOVERY_COEF,
    NOACTION_DISSAT_MULT_T0, NOACTION_COMPLAINT_MULT_T0,
    NOACTION_DISSAT_MULT_T1, NOACTION_COMPLAINT_MULT_T1,
    NOACTION_DISSAT_MULT_T2, NOACTION_COMPLAINT_MULT_T2,
    REG_PRESSURE_WARN_DISSAT, REG_PRESSURE_WARN_COMPLAINT,
    REG_PRESSURE_MEETING_DISSAT, REG_PRESSURE_MEETING_COMPLAINT,
    DEVICE_DEPRECIATION_YEARS, FINANCE_LOSS_TOLERANCE, DEMAND_INTERCEPT,
    CS_STABLE_PERIOD, DISSAT_WORST_WEIGHT, COMPLAINT_BASE,
    CABINET_UNLOCK_PERIOD, CABINET_UNLOCK_HARDWARE,
)


@app.get("/manual")
def get_manual():
    # ---- 档位速查表（数值全部查表自 config，与 app.py _manual_md 同口径）----
    tiers = []
    level_names = ["低", "中", "高"]
    for i, lvl in enumerate(level_names):
        s_cost, s_err, s_svc, s_idx = STAFF_MAP[lvl]
        d_cost, d_min, d_idx = DEVICE_MAP[lvl]
        ad_inc, ad_idx = AD_MAP[i]
        st_rate, st_idx = STORAGE_MAP[i]
        tiers.append({
            "tier": f"{lvl}/{i}",
            "staff_text": f"{s_cost:,.0f} 元 · 错件{s_err:.0%} · 服务{s_svc:.0f} 分",
            "device_text": (f"{d_cost:,.0f} 元 · 取件{d_min:.0f} 分"),
            "ad_text": f"{ad_inc:,.0f} 元 · 不满{AD_RULER[ad_idx]['dissat']:.0%}",
            "storage_text": f"{st_rate:.2f} 元/件 · 不满{STORAGE_RULER[st_idx]['dissat']:.0%}",
            "staff": {"cost_per_period": s_cost, "error_rate": s_err,
                      "service_quality": s_svc, "ruler_index": s_idx,
                      "dissat": RULER[s_idx]["dissat"], "complaint": RULER[s_idx]["complaint"]},
            "device": {"cost_per_period": d_cost, "pickup_minutes": d_min,
                       "ruler_index": d_idx,
                       "dissat": RULER[d_idx]["dissat"], "complaint": RULER[d_idx]["complaint"],
                       "depreciation_years": DEVICE_DEPRECIATION_YEARS},
            "ad": {"income_per_period": ad_inc, "ruler_index": ad_idx,
                   "dissat": AD_RULER[ad_idx]["dissat"],
                   "complaint": AD_RULER[ad_idx]["complaint"],
                   "nuisance_per_piece": AD_NUISANCE_PER_PIECE[ad_idx]},
            "storage": {"rate_per_piece": st_rate, "ruler_index": st_idx,
                        "dissat": STORAGE_RULER[st_idx]["dissat"],
                        "complaint": STORAGE_RULER[st_idx]["complaint"],
                        "bill_ratio": STORAGE_FEE_BILL_RATIO},
        })

    exit_table = [
        {"line": "投诉清退",
         "condition": f"累计投诉不低于 {TERMINATE_THRESHOLD:.0f} 起",
         "detail": (f"监管三线：预警 {WARN_THRESHOLD:.0f} 起 / 约谈 {MEETING_THRESHOLD:.0f} 起 / "
                    f"清退 {TERMINATE_THRESHOLD:.0f} 起，累计投诉达到清退线即出局"),
         "source": "config.TERMINATE_THRESHOLD / WARN_THRESHOLD / MEETING_THRESHOLD"},
        {"line": "学生弃用",
         "condition": (f"满意度连续 {SAT_EXIT_STREAK} 期不高于 {SAT_EXIT_THRESHOLD:.0f} 分，"
                       f"或末期（第 {MONTHLY_TOTAL_PERIODS} 期）期末满意度不高于 {SAT_EXIT_THRESHOLD:.0f} 分"
                       if SAT_EXIT_AT_FINAL else
                       f"满意度连续 {SAT_EXIT_STREAK} 期不高于 {SAT_EXIT_THRESHOLD:.0f} 分"),
         "detail": "连续低位或期末清算命中任一即出局",
         "source": "config.SAT_EXIT_THRESHOLD / SAT_EXIT_STREAK / SAT_EXIT_AT_FINAL"},
        {"line": "现金流断裂",
         "condition": f"连续 {BANKRUPTCY_LOSS_PERIODS} 期亏损",
         "detail": "连续亏损达到期数阈值即资不抵债出局，与累计利润是否为正无关",
         "source": "config.BANKRUPTCY_LOSS_PERIODS"},
    ]

    hard_rules = [
        (f"快递商单件利润 u = {R:.2f} - {C_DELIVERY:.2f} - p_m：{R - C_DELIVERY:.2f} 元是参与约束生死线，"
         f"p_m 越过 {R - C_DELIVERY:.2f} 元渠道归零；0.50 元附近是甜点价"),
        (f"先算保本：月成本约 {(F_PERIOD + WAGE_PER_PERIOD):,.0f} 元加投入，"
         "保本件量 = 月成本除以单件收入"),
        (f"满意度跌破 {SAT_CRASH_THRESHOLD:.0f} 分当期崩塌：不满率乘 {CRASH_DISSAT_MULT:.1f}、"
         f"投诉量乘 {CRASH_COMPLAINT_MULT:.1f}、需求乘数乘 {CRASH_DEMAND_FACTOR:.2f}"),
        (f"低迷不作为加罚：50 到 60 分轻罚（不满乘 {NOACTION_DISSAT_MULT_T0:.2f}、"
         f"投诉乘 {NOACTION_COMPLAINT_MULT_T0:.2f}），50 分以下加档（不满乘 {NOACTION_DISSAT_MULT_T1:.2f}、"
         f"投诉乘 {NOACTION_COMPLAINT_MULT_T1:.2f}），30 分以下再加档（不满乘 {NOACTION_DISSAT_MULT_T2:.2f}、"
         f"投诉乘 {NOACTION_COMPLAINT_MULT_T2:.2f}）；投诉已过预警线仍不处置再叠乘 "
         f"{REG_PRESSURE_WARN_DISSAT:.2f}，已过约谈线叠乘 {REG_PRESSURE_MEETING_DISSAT:.2f}"),
        ("设备档只能持平或升档，不能降档（历史最高档下限，新一局重置）；"
         f"保管费按件量 {STORAGE_FEE_BILL_RATIO:.0%} 固定计收；"
         f"学生时间价值 {TIME_VALUE_PER_MIN:.1f} 元每分钟"),
        (f"需求上限：学生日需求封顶 {DEMAND_DAILY_CAP:,.0f} 件/日；"
         f"驿站供给 = {SUPPLY_DAILY_BASE:,.0f} × 快递商留存比例；成交件量取需求与供给的较小值；"
         "学生成本 c = 0.15 × 取件耗时 + 0.20 × 保管费率 + 广告侵扰"),
        ("Q=0 渠道塌陷：件量归零那一期，满意度按 45 封顶、投诉按 40 起底加档位投诉、"
         "派费与保管费收入为 0、当期客观分与消费者剩余记 0"),
        (f"评分基准：满分线 B = min({PROFIT_BENCH_BAND_HIGH:,.0f}, "
         f"max({PROFIT_BENCH_BAND_LOW:,.0f}, 全班最高存活利润))，全班统一结算同一基准，"
         "不能拿本组利润当基准"),
    ]

    # ---- 满意度分段修复（口径同 knowledge._recovery_rules_text，数值取自 config）----
    _bases = sorted({c for c in SAT_RECOVERY_COEF.values() if c > 0})  # 0.2 / 0.4 / 0.6
    _adds = {lo: add for lo, _hi, add in SAT_RECOVERY_BAND_ADD}
    _top_hi = SAT_RECOVERY_BAND_ADD[0][1]  # 80.0：最高档上界
    recovery_bands = []
    for lo, hi, add in SAT_RECOVERY_BAND_ADD:
        recovery_bands.append({
            "sat_low": lo, "sat_high": hi,
            "maintain_coef": round(_bases[0] + add, 2),
            "upgrade_one_coef": round(_bases[1] + add, 2),
            "upgrade_two_coef": round(_bases[2] + add, 2),
            "keep_low_coef": 0.0,
        })
    recovery_bands.append({
        "sat_low": _top_hi, "sat_high": None,
        "maintain_coef": round(_bases[0], 2), "upgrade_one_coef": round(_bases[1], 2),
        "upgrade_two_coef": round(_bases[2], 2), "keep_low_coef": 0.0,
        "note": (f"该段起按 1.0 到 {SAT_RECOVERY_FLOOR:.1f} 随满意度接近 {SAT_RECOVERY_BASE:.0f} 分以上"
                 "线性递减（高位边际递减）"),
    })

    key_params = {
        "fixed_cost": {
            "base": F_PERIOD, "wage": WAGE_PER_PERIOD,
            "total": F_PERIOD + WAGE_PER_PERIOD,
            "note": (f"刚性成本 = 场地水电值守 {F_PERIOD:,.0f} 元 + 固定工资 {WAGE_PER_PERIOD:,.0f} 元"
                     f" = {F_PERIOD + WAGE_PER_PERIOD:,.0f} 元每期，员工与设备投入另行叠加"),
        },
        "break_even": {
            "bill_ratio": STORAGE_FEE_BILL_RATIO,
            "note": ("保本件量 = (刚性成本 + 员工投入 + 设备投入) 除以 (结算单价 + 保管费率乘计收比例)；"
                     f"计收比例 {STORAGE_FEE_BILL_RATIO:.0%}，日均保本件量 = 保本件量除以 {DAYS_PER_PERIOD:.0f}"),
        },
        "period_semantics": {
            "days_per_period": DAYS_PER_PERIOD,
            "total_periods": MONTHLY_TOTAL_PERIODS,
            "practice_periods": MONTHLY_TOTAL_PERIODS - 1,
            "note": f"1 期 = 1 个月 = {DAYS_PER_PERIOD} 天；前 {MONTHLY_TOTAL_PERIODS - 1} 期练习不评分，"
                    f"第 {MONTHLY_TOTAL_PERIODS} 期出综合分",
        },
        "demand_function": {
            "formula": f"P = {DEMAND_INTERCEPT:.1f} - 0.0005Q",
            "intercept": DEMAND_INTERCEPT, "slope": 0.0005,
            "daily_base_pieces": Q0_DAILY,
            "monthly_base_pieces": Q0_DAILY * DAYS_PER_PERIOD,
            "note": "需求函数按天定义，月经营结果 = 日口径乘 30 折算",
        },
        "courier_participation": {
            "critical_point": round(R - C_DELIVERY, 2),
            "unit_profit_formula": f"u = {R:.2f} - {C_DELIVERY:.2f} - p_m",
            "sweet_price": 0.50,
            "note": "p_m 逼近 0.70 元快递商批量退出；0.50 元附近是甜点价",
        },
        "score_weights": {
            "profit_weight": SCORE_PROFIT_WEIGHT, "subjective_weight": SCORE_SUBJECTIVE_WEIGHT,
            "note": f"第 {MONTHLY_TOTAL_PERIODS} 期综合分 = 利润 {SCORE_PROFIT_WEIGHT:.0%} 加主观 {SCORE_SUBJECTIVE_WEIGHT:.0%}",
        },
        "subjective_breakdown": {
            "sat_weight": SUBJ_SAT_WEIGHT, "survive_weight": SUBJ_SURVIVE_WEIGHT,
            "complaint_weight": SUBJ_COMPLAINT_WEIGHT, "stable_weight": SUBJ_STABLE_WEIGHT,
            "sat_ref": SUBJ_SAT_REF, "complaint_ref": SUBJ_COMPLAINT_REF,
            "note": f"主观分四项：满意度 {SUBJ_SAT_WEIGHT:.0f} 加留存 {SUBJ_SURVIVE_WEIGHT:.0f} 加"
                    f"投诉控制 {SUBJ_COMPLAINT_WEIGHT:.0f} 加经营稳健 {SUBJ_STABLE_WEIGHT:.0f}，原始 45 分折百分制；"
                    f"满意度按 {SUBJ_SAT_REF:.0f} 分封顶折算，投诉控制以约谈线 {SUBJ_COMPLAINT_REF:.0f} 起为参照，"
                    "稳健按亏损期数与连亏递减（无亏损满分）",
        },
        "profit_benchmark": {
            "band_low": PROFIT_BENCH_BAND_LOW, "band_high": PROFIT_BENCH_BAND_HIGH,
            "initial_bench": PROFIT_BENCH_REF, "exit_final_score": EXIT_SCORE_FINAL,
            "note": (f"利润分 = min(100, 累计利润除以 B 乘 100)，达标制；"
                     f"基准带 B = min({PROFIT_BENCH_BAND_HIGH:,.0f}, "
                     f"max({PROFIT_BENCH_BAND_LOW:,.0f}, 全班最高存活利润))；"
                     f"统一结算时先算全班最高存活利润再给每组算分，不能每组拿自己的利润当基准；"
                     f"无全班成绩暂定 {PROFIT_BENCH_REF:,.0f} 元；"
                     f"出局组综合分记 {EXIT_SCORE_FINAL:.0f} 分不参与排名"),
        },
        "sat_gate": {
            "floor_sat": SAT_GATE_FLOOR_SAT, "full_sat": SAT_GATE_FULL_SAT,
            "min_factor": PROFIT_GATE_MIN_FACTOR,
            "note": f"全程平均满意度不低于 {SAT_GATE_FULL_SAT:.0f} 分利润分不打折；"
                    f"不高于 {SAT_GATE_FLOOR_SAT:.0f} 分按最低折扣 {PROFIT_GATE_MIN_FACTOR:.0%}；中间连续线性过渡",
        },
        "sat_crash": {
            "threshold": SAT_CRASH_THRESHOLD, "dissat_mult": CRASH_DISSAT_MULT,
            "complaint_mult": CRASH_COMPLAINT_MULT, "demand_mult": CRASH_DEMAND_FACTOR,
            "note": f"满意度跌破 {SAT_CRASH_THRESHOLD:.0f} 分当期口碑崩塌：不满乘 {CRASH_DISSAT_MULT:.1f}、"
                    f"投诉乘 {CRASH_COMPLAINT_MULT:.1f}、需求乘 {CRASH_DEMAND_FACTOR:.2f}",
        },
        "sat_exit": {
            "threshold": SAT_EXIT_THRESHOLD, "streak": SAT_EXIT_STREAK,
            "check_at_final": SAT_EXIT_AT_FINAL,
            "note": f"满意度连续 {SAT_EXIT_STREAK} 期不高于 {SAT_EXIT_THRESHOLD:.0f} 分出局；"
                    f"第 {MONTHLY_TOTAL_PERIODS} 期期末清算同样生效",
        },
        "bankruptcy": {"loss_periods": BANKRUPTCY_LOSS_PERIODS,
                       "note": f"连续 {BANKRUPTCY_LOSS_PERIODS} 期亏损即现金流断裂出局"},
        "reg_lines": {
            "warn": WARN_THRESHOLD, "meeting": MEETING_THRESHOLD, "terminate": TERMINATE_THRESHOLD,
            "note": f"监管三线：预警 {WARN_THRESHOLD:.0f} / 约谈 {MEETING_THRESHOLD:.0f} / "
                    f"清退 {TERMINATE_THRESHOLD:.0f}（累计投诉，起）",
        },
        "finance_loss_tolerance": {
            "value": FINANCE_LOSS_TOLERANCE,
            "note": f"月利润处于负 {FINANCE_LOSS_TOLERANCE:,.0f} 元以内视为保本边缘（财务 20 分），再低为严重亏损",
        },
        "storage_billing": {
            "bill_ratio": STORAGE_FEE_BILL_RATIO,
            "note": f"保管费按件量固定 {STORAGE_FEE_BILL_RATIO:.0%} 计收，与设备档脱钩",
        },
        "student_time_value": {"yuan_per_minute": TIME_VALUE_PER_MIN,
                               "note": "学生取件时间成本 = 取件分钟乘 0.2 元每分钟"},
        "consumer_surplus": {
            "stable_period": CS_STABLE_PERIOD,
            "note": f"稳定期消费者剩余校准值 {CS_STABLE_PERIOD:,.0f} 元每月，客观分消费者剩余项按此折算",
        },
        "dissat_aggregation": {
            "worst_weight": DISSAT_WORST_WEIGHT, "base_complaint": COMPLAINT_BASE,
            "note": f"不满意度按短板口径：最差项全额，其余三项乘 {DISSAT_WORST_WEIGHT:.0%}；"
                    f"每期基础投诉 {COMPLAINT_BASE:.0f} 起",
        },
        "device_floor": {"enabled": True,
                        "note": "设备档棘轮：只能持平或升档，不能降档（历史最高档下限，新一局重置）"},
        "demand_cap": {"daily_cap": DEMAND_DAILY_CAP, "supply_base": SUPPLY_DAILY_BASE,
                       "note": f"学生日需求封顶 {DEMAND_DAILY_CAP:,.0f} 件；"
                               f"驿站供给 = {SUPPLY_DAILY_BASE:,.0f} × 快递商留存比例；成交取较小值"},
        "cabinet_unlock": {"period": CABINET_UNLOCK_PERIOD, "hardware": CABINET_UNLOCK_HARDWARE,
                           "note": "快递柜双轨模块解锁条件：期数达到 7 期且设备高档"},
        "recovery_bands": recovery_bands,
        "sat_init": {"value": SAT_INIT, "note": "期初满意度基线"},
    }

    stages_out = [{"key": s["key"], "name": s["name"], "periods": s["periods"],
                   "enabled": bool(s["enabled"]), "courses": s["courses"]} for s in STAGES]

    return {
        "objective": (
            f"经营 {MONTHLY_TOTAL_PERIODS} 个月活下来：赚钱且口碑不崩。"
            f"前 {MONTHLY_TOTAL_PERIODS - 1} 期练习不评分，第 {MONTHLY_TOTAL_PERIODS} 期出综合分"
            f"（利润 {SCORE_PROFIT_WEIGHT:.0%} 加主观 {SCORE_SUBJECTIVE_WEIGHT:.0%}，出局 = 0 分）"
        ),
        "exit_table": {"title": "出局线（任一命中即出局）", "rows": exit_table},
        "tiers_table": {"title": "档位速查（元每期）", "rows": tiers},
        "hard_rules": {"title": "硬规则", "items": hard_rules},
        "key_params": key_params,
        "stages": stages_out,
        "sources": {"config": "station_graph/config.py", "knowledge": "station_graph/knowledge.py"},
    }


# ============================================================
# LLM 输出有效性校验（不修改 C 的任何一行代码，只在出口拦住明显无效的内容）
#
# 背景：C 的 agents.py 在拿到非空文本时就当作角色反馈使用，不做格式校验。
# 一旦模型返回 JSON 片段、占位符或纯标点，玩家会在剧情流里看到
# {"ok": true} 这种内容。这里只做「识别并如实告知」，绝不填模板。
# ============================================================
_INVALID_PATTERNS = (
    re.compile(r"^\s*[\{\[].*[\}\]]\s*$", re.S),   # 整段就是一个 JSON 对象或数组
    re.compile(r"^\s*(ok|OK|true|false|null|none|None|N/?A)\s*$"),
    re.compile(r"^[\s\W_]*$", re.U),                   # 纯标点、符号或空白（无字母无汉字）
)
CHARACTER_FIELDS = ("feedback_courier", "feedback_student", "feedback_logistics")
LLM_TEXT_FIELDS = CHARACTER_FIELDS + ("coach_report", "coach_advice",
                                      "coach_recommend", "judge_reason")
FIELD_LABEL = {
    "feedback_courier": "快递商", "feedback_student": "学生",
    "feedback_logistics": "学校后勤", "coach_report": "教练复盘",
    "coach_advice": "点评建议", "coach_recommend": "补学建议", "judge_reason": "裁判定性",
}


def llm_text_valid(text) -> bool:
    """模型输出是否像一句给人看的话（而不是 JSON 残片或占位符）。"""
    t = str(text or "").strip()
    if len(t) < 2:
        return False
    for pat in _INVALID_PATTERNS:
        try:
            if pat.match(t):
                return False
        except re.error:
            continue
    # 至少要有中文或字母，否则视为无效
    return bool(re.search(r"[\u4e00-\u9fffA-Za-z]", t))


def sanitize_llm_fields(result: dict) -> dict:
    """就地检查各个 LLM 文本字段；无效就换成一句如实的告知，并打标记。

    只影响展示文案，不碰任何数字字段，也不改变计分（红线 1）。
    """
    if not isinstance(result, dict):
        return result
    bad = []
    for key in LLM_TEXT_FIELDS:
        if key not in result:
            continue
        val = result.get(key)
        if val is None or val == "":
            continue
        if llm_text_valid(val):
            continue
        result[key] = f"（{FIELD_LABEL.get(key, key)}本次没有给出有效内容，可重试或检查模型配置。）"
        bad.append(key)
    if bad:
        result["llm_text_invalid"] = bad
    return result


# ============================================================
# 章节叙事层（只读计分快照，只写叙事账本，绝不回写状态）
# 契约见 docs/DESIGN-v4-chapter-game.md；验收 A1 到 A8
# ============================================================
STORY_NO_MODEL = NA.NO_MODEL


@app.exception_handler(NA.NarrativeUnavailable)
async def narrative_unavailable_handler(_request: Request, exc: NA.NarrativeUnavailable):
    """A1 验收：剧情层无模板降级。模型未接入一律 409 + 接入提示，页面零剧情文本。"""
    return JSONResponse(status_code=409, content={
        "detail": str(exc), "no_template": True, "need_model": True})


@app.exception_handler(NA.NarrativeFailed)
async def narrative_failed_handler(_request: Request, exc: NA.NarrativeFailed):
    """模型已接入但这次没成：502 让用户重试，同样不回退任何模板。"""
    return JSONResponse(status_code=502, content={
        "detail": str(exc), "no_template": True, "retry": True})


class NarrativeError(Exception):
    """叙事层业务校验错误：路由层转 400。"""


@app.exception_handler(NarrativeError)
async def narrative_error_handler(_request: Request, exc: NarrativeError):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


def _story_ctx(uid: str):
    """取当前章号 + 只读计分快照。只读，不写 ENGINE。

    注意：ENGINE 的 started 语义是「已有历史记录」，而第 1 章的章首幕、会诊、要约
    必须在本期执行之前就能生成（那时还没有任何历史）。因此这里以「会话已建立」为判据。
    """
    st = ENGINE.raw_state(uid)
    if st is None:
        raise NarrativeError("还没有开始经营。请先在篇章页开始一局，再进入剧情层。")
    view = ENGINE.state_view(uid)
    chapter = int(view.get("period") or 1)
    chapter = max(1, min(NA.TOTAL_CHAPTERS, chapter))
    result = (view.get("history") or [{}])[-1].get("result") or {}
    return chapter, view, result


def _require_model(uid: str) -> None:
    """叙事层与结算层同一口径：没接入模型就直接拒绝，不留模板后门。"""
    if ALLOW_TEMPLATE:
        return
    if not PROVIDER.configured(uid):
        raise NA.NarrativeUnavailable(STORY_NO_MODEL)
    with LLM_LOCK:
        PROVIDER.apply_for(uid)          # 同上：先应用再判断，避免假阴性
        if not llm_available():
            raise NA.NarrativeUnavailable(
                "模型当前不可用，剧情无法生成。请检查「模型」页的配置后重试。")


@app.get("/story/state")
def story_state(request: Request):
    """当前章、章首幕、账本摘要。不触发生成，纯读。"""
    uid = uid_for(request)
    hydrate(uid)
    view = ENGINE.state_view(uid)
    model_ready = bool(PROVIDER.configured(uid))   # 配置层面已接入即可用，不看别人的熔断残留
    if ENGINE.raw_state(uid) is None:
        return {"started": False, "chapters": NA.TOTAL_CHAPTERS,
                "model_ready": model_ready}
    chapter = max(1, min(NA.TOTAL_CHAPTERS, int(view.get("period") or 1)))
    ledger = STORY.view(uid)
    cur = next((c for c in ledger["chapters"] if int(c.get("chapter", 0)) == chapter), None)
    return {
        "started": True,
        "chapter": chapter,
        "chapters": NA.TOTAL_CHAPTERS,
        "meta": NA._chapter_meta(chapter),
        "scene": (cur or {}).get("scene"),
        "briefing": (cur or {}).get("briefing"),
        "offer": (cur or {}).get("offer"),
        "offer_response": (cur or {}).get("offer_response"),
        "incident": (cur or {}).get("incident"),
        "interview": (cur or {}).get("interview"),
        "asks_used": int((cur or {}).get("asks_used", 0) or 0),
        "asks_left": max(0, 2 - int((cur or {}).get("asks_used", 0) or 0)),
        "relations": ledger.get("relations") or {},
        "stance": ledger.get("stance"),
        "chapter_titles": [
            {"chapter": c.get("chapter"), "title": (c.get("scene") or {}).get("title", "")}
            for c in ledger["chapters"]
        ],
        "model_ready": model_ready,
    }


@app.post("/story/scene")
async def story_scene(request: Request):
    """生成本章章首幕（导演 Agent）。"""
    uid = uid_for(request)
    hydrate(uid)
    chapter, view, result = _story_ctx(uid)
    _require_model(uid)
    loop = asyncio.get_running_loop()
    ledger_text = STORY.digest_text(uid, chapter)
    def _go():
        with llm_for(uid):
            return NA.build_scene(view, result, chapter, ledger_text)
    scene = await loop.run_in_executor(EXECUTOR, _go)
    STORY.set_scene(uid, chapter, scene)
    return {"ok": True, "scene": scene}


@app.post("/story/briefing")
async def story_briefing(request: Request):
    """生成执行前的三方会诊。"""
    uid = uid_for(request)
    hydrate(uid)
    chapter, view, result = _story_ctx(uid)
    _require_model(uid)
    loop = asyncio.get_running_loop()
    ledger_text = STORY.digest_text(uid, chapter)
    def _go():
        with llm_for(uid):
            return NA.build_briefing(view, result, chapter, ledger_text)
    briefing = await loop.run_in_executor(EXECUTOR, _go)
    STORY.set_briefing(uid, chapter, briefing)
    return {"ok": True, "briefing": briefing}


@app.post("/story/prepare")
async def story_prepare(request: Request):
    """一键备章：章首幕 / 会诊 / 要约 三件事互不依赖，并行生成。

    串行点三次要等三次（实测约 47 秒），并行只需等最慢的那一路（约 27 秒），
    玩家体感差别很大。三者都只读快照、只写各自账本字段，互不干扰。
    """
    uid = uid_for(request)
    hydrate(uid)
    chapter, view, result = _story_ctx(uid)
    _require_model(uid)
    loop = asyncio.get_running_loop()
    ledger_text = STORY.digest_text(uid, chapter)

    def _scene():
        with llm_for(uid):
            return ("scene", NA.build_scene(view, result, chapter, ledger_text))

    def _briefing():
        with llm_for(uid):
            return ("briefing", NA.build_briefing(view, result, chapter, ledger_text))

    def _offer():
        with llm_for(uid):
            return ("offer", NA.build_offer(view, result, chapter, ledger_text))

    # llm_client 的全局配置是进程级唯一，llm_for 会把同一把锁串起来；
    # 因此这里的并行是「并发排队」而非真并发，但三者仍共用一个连接池，
    # 主要收益来自省掉三次 HTTP 往返与前端多次等待。
    tasks = [loop.run_in_executor(EXECUTOR, fn) for fn in (_scene, _briefing, _offer)]
    done = {}
    errors = {}
    for fut in asyncio.as_completed(tasks):
        try:
            key, val = await fut
            done[key] = val
        except NA.NarrativeUnavailable as e:
            errors["model"] = str(e)
        except NA.NarrativeFailed as e:
            errors["failed"] = str(e)
        except Exception as e:
            errors["other"] = f"{type(e).__name__}: {e}"
            print(f"[story/prepare] {type(e).__name__}: {e}")

    if "scene" in done:
        STORY.set_scene(uid, chapter, done["scene"])
    if "briefing" in done:
        STORY.set_briefing(uid, chapter, done["briefing"])
    if "offer" in done:
        STORY.set_offer(uid, chapter, done["offer"])

    if not done:
        if "model" in errors:
            raise NA.NarrativeUnavailable(errors["model"])
        raise NA.NarrativeFailed(errors.get("failed") or errors.get("other") or "生成失败，请重试")
    return {"ok": True, "chapter": chapter,
            "scene": done.get("scene"), "briefing": done.get("briefing"),
            "offer": done.get("offer"), "partial_errors": errors or None}


@app.post("/story/stance")
async def story_stance(request: Request):
    """玩家在会诊里选「听谁的」。纯叙事，不改任何数字。"""
    uid = uid_for(request)
    hydrate(uid)
    body = await request.json()
    who = str((body or {}).get("stance") or "").strip()
    if who not in ("courier", "student", "logistics"):
        raise NarrativeError("stance 必须是 courier、student、logistics 之一")
    STORY.set_stance(uid, who)
    return {"ok": True, "stance": who}


@app.post("/story/offer")
async def story_offer(request: Request):
    """生成一则带条件的要约。"""
    uid = uid_for(request)
    hydrate(uid)
    chapter, view, result = _story_ctx(uid)
    _require_model(uid)
    loop = asyncio.get_running_loop()
    ledger_text = STORY.digest_text(uid, chapter)
    def _go():
        with llm_for(uid):
            return NA.build_offer(view, result, chapter, ledger_text)
    offer = await loop.run_in_executor(EXECUTOR, _go)
    STORY.set_offer(uid, chapter, offer)
    return {"ok": True, "offer": offer}


@app.post("/story/offer/respond")
async def story_offer_respond(request: Request):
    """接受 / 拒绝 / 还价。只写账本，绝不改 params、绝不改分数。"""
    uid = uid_for(request)
    hydrate(uid)
    body = await request.json()
    body = body if isinstance(body, dict) else {}
    action = str(body.get("action") or "").strip()
    if action not in ("accept", "reject", "counter"):
        raise NarrativeError("action 必须是 accept、reject 或 counter 之一")
    chapter = max(1, min(NA.TOTAL_CHAPTERS, int(ENGINE.state_view(uid).get("period") or 1)))
    response = {"action": action, "counter_price": body.get("counter_price"),
                "note": str(body.get("note") or "").strip()}
    STORY.record_offer_response(uid, chapter, response)
    return {"ok": True, "response": response}


@app.post("/story/ask")
async def story_ask(request: Request):
    """质询：每章 2 次配额。返回情报，方向经真实值校验（A5）。"""
    uid = uid_for(request)
    hydrate(uid)
    body = await request.json()
    body = body if isinstance(body, dict) else {}
    role = str(body.get("role") or "").strip()
    if role not in ("courier", "student", "logistics"):
        raise NarrativeError("role 必须是 courier、student、logistics 之一")
    chapter, view, result = _story_ctx(uid)
    used = STORY.asks_used(uid, chapter)
    if used >= 2:
        raise NarrativeError("本章的质询次数已用完。每章只能质询两次，把问题留到下一章。")
    _require_model(uid)
    loop = asyncio.get_running_loop()
    ledger_text = STORY.digest_text(uid, chapter)
    truth = NA.compute_truth(view, result)
    question = str(body.get("question") or "").strip()

    def _go():
        with llm_for(uid):
            return NA.build_ask(role, view, result, chapter, question, ledger_text, truth)
    item = await loop.run_in_executor(EXECUTOR, _go)
    STORY.add_intel(uid, chapter, item)
    return {"ok": True, "intel": item, "asks_left": max(0, 2 - used - 1)}


@app.post("/story/interview")
async def story_interview(request: Request):
    """投诉越线后的强制约谈（生成）。"""
    uid = uid_for(request)
    hydrate(uid)
    chapter, view, result = _story_ctx(uid)
    if float(view.get("cum_complaint") or 0) < 50:
        raise NarrativeError("累计投诉还没到预警线（50 起），暂时没有约谈。")
    _require_model(uid)
    loop = asyncio.get_running_loop()
    ledger_text = STORY.digest_text(uid, chapter)
    def _go():
        with llm_for(uid):
            return NA.build_interview(view, result, chapter, ledger_text)
    data = await loop.run_in_executor(EXECUTOR, _go)
    STORY.set_interview(uid, chapter, data)
    return {"ok": True, "interview": data}


@app.post("/story/interview/choose")
async def story_interview_choose(request: Request):
    """约谈三条路的选择。纯叙事分支，不改分。"""
    uid = uid_for(request)
    hydrate(uid)
    body = await request.json()
    body = body if isinstance(body, dict) else {}
    key = str(body.get("key") or "").strip()
    choice = next((c for c in NA.INTERVIEW_CHOICES if c["key"] == key), None)
    if not choice:
        raise NarrativeError("key 必须是 own_up、deflect 或 bet 之一")
    chapter = max(1, min(NA.TOTAL_CHAPTERS, int(ENGINE.state_view(uid).get("period") or 1)))
    STORY.set_choice(uid, chapter, "interview", {**choice, "choice_key": key})
    return {"ok": True, "choice": choice}


@app.post("/story/incident")
async def story_incident(request: Request):
    """状态触发的插曲：候选池确定性生成，Agent 负责选材与展开（A7）。"""
    uid = uid_for(request)
    hydrate(uid)
    chapter, view, result = _story_ctx(uid)
    pool = NA.incident_candidates(view, result)
    if not pool:
        return {"ok": True, "incident": None, "pool": []}
    _require_model(uid)
    loop = asyncio.get_running_loop()
    ledger_text = STORY.digest_text(uid, chapter)
    def _go():
        with llm_for(uid):
            return NA.build_incident(view, result, chapter, ledger_text, pool)
    data = await loop.run_in_executor(EXECUTOR, _go)
    STORY.set_incident(uid, chapter, data)
    return {"ok": True, "incident": data, "pool": [c["key"] for c in pool]}


@app.post("/story/incident/choose")
async def story_incident_choose(request: Request):
    """插曲选择的落账（纯叙事）。"""
    uid = uid_for(request)
    hydrate(uid)
    body = await request.json()
    body = body if isinstance(body, dict) else {}
    label = str(body.get("label") or "").strip()
    if not label:
        raise NarrativeError("请选择一个选项")
    chapter = max(1, min(NA.TOTAL_CHAPTERS, int(ENGINE.state_view(uid).get("period") or 1)))
    STORY.set_choice(uid, chapter, "incident", {"label": label, "delta": 0})
    return {"ok": True, "label": label}


@app.get("/story/recap")
async def story_recap(request: Request):
    """终局纪事。同时把 C 已有但 kernel-api 从未调用的 build_final_review 接上。"""
    uid = uid_for(request)
    hydrate(uid)
    st = ENGINE.raw_state(uid)
    view = ENGINE.state_view(uid)
    if not st or not view.get("started"):
        raise NarrativeError("还没有经营记录，无法生成纪事。")
    if not (view.get("finished") or view.get("terminated")
            or int(view.get("period") or 1) > NA.TOTAL_CHAPTERS):
        raise NarrativeError("经营还没结束，纪事会在收官后生成。")

    # C 的详细课程复盘：只读调用，零改动
    review = ""
    try:
        from station_graph.knowledge import COURSE_KNOWLEDGE, build_final_review
        review = build_final_review(st)
        concepts = [kp for items in COURSE_KNOWLEDGE.values() for kp in items]
    except Exception as e:                       # 复盘失败不应拖垮纪事
        print(f"[story/recap] build_final_review 失败：{type(e).__name__}: {e}")
        concepts = []

    ledger = STORY.view(uid)
    # 平均满意度与利润分要按 C 的口径重算（只读，公式来自 config，不新增任何打分逻辑）
    results = [h.get("result") or {} for h in (view.get("history") or [])]
    sat_avg = (sum(float(r.get("sat_new", 0) or 0) for r in results) / len(results)
               if results else float(view.get("sat") or 0))
    score = {
        "total_profit": view.get("total_profit"),
        "sat_avg": sat_avg,
        "cum": view.get("cum_complaint"),
        "terminated": bool(view.get("terminated")),
    }
    recap = None
    error = None
    if concepts or True:
        try:
            _require_model(uid)
            loop = asyncio.get_running_loop()
            ledger_text = STORY.digest_text(uid, NA.TOTAL_CHAPTERS + 1)
            chapters_log, concepts_list = ledger["chapters"], concepts

            def _go():
                with llm_for(uid):
                    return NA.build_recap(view, chapters_log, concepts_list,
                                          ledger_text, score)
            recap = await loop.run_in_executor(EXECUTOR, _go)
        except NA.NarrativeUnavailable as e:
            error = str(e)                      # A1：没模型就没有纪事，给接入提示
    return {"ok": True, "recap": recap, "review": review,
            "endings": (recap or {}).get("endings") or {},
            "concepts": (recap or {}).get("concepts") or [],
            "error": error}


@app.get("/story/glossary")
async def story_glossary(request: Request):
    """知识清单（名词解释级）：挑本局真实涉及的知识点逐条给定义与出处。
    与纪事相互独立：纪事成功不代表清单成功，失败可单独重试（409/502，无模板降级）。"""
    uid = uid_for(request)
    hydrate(uid)
    view = ENGINE.state_view(uid)
    if not view.get("started"):
        raise NarrativeError("还没有经营记录，无法生成知识清单。")
    if not (view.get("finished") or view.get("terminated")
            or int(view.get("period") or 1) > NA.TOTAL_CHAPTERS):
        raise NarrativeError("经营还没结束，知识清单会在收官后生成。")
    try:
        from station_graph.knowledge import COURSE_KNOWLEDGE
        concepts = [kp for items in COURSE_KNOWLEDGE.values() for kp in items]
    except Exception:
        concepts = []
    if not concepts:
        raise NarrativeError("知识点清单为空，无法生成。")
    _require_model(uid)
    loop = asyncio.get_running_loop()

    def _go():
        with llm_for(uid):
            return NA.build_glossary(view, concepts)

    try:
        glossary = await loop.run_in_executor(EXECUTOR, _go)
    except NA.NarrativeUnavailable as e:
        raise NA.NarrativeUnavailable(str(e))
    return {"ok": True, **glossary}


# ============================================================
# 对话层（平行空间：不读写计分状态）
# ============================================================
CHAT_NO_MODEL = ("尚未接入模型。请到「模型」页接入你自己的 OpenAI 兼容服务，"
                 "接入后这里由你的模型实时回复。")
CHAT_LLM_FAILED = "模型调用失败，本条没有生成内容。请检查「模型」页的配置后重试。"


def chat_notice(uid: str) -> str:
    """对话层的空回复文案：区分「没接入」和「接入但失败」。"""
    return CHAT_LLM_FAILED if PROVIDER.configured(uid) else CHAT_NO_MODEL


def _sse_events(uid: str, conv: dict, item: dict):
    """SSE 事件序列（严格 event: start / delta / end，data 均为 JSON）。
    群聊：route_group 一次调度，随后按序 build_group_turn + stream_reply；
    私聊：build_private_turn + stream_reply。
    模型未接入或调用失败：回 CHAT_NO_MODEL / CHAT_LLM_FAILED（平台不内置模型，不拿模板冒充）。
    复刻 C app.py render_chat_view 的线程语义：transcript 随回复完成逐条追加。
    工具层（模型无关）：item.tools = {"web_search": bool, "files": [{name, text}], "url": str?}
      → 搜索/抓页/文件内容组装成 <source id=N> 与 <file> 上下文块注入 system，
        任何 OpenAI 兼容 API 均可消费（架构抄 Open WebUI retrieval/web + RAG 模板）。"""
    text = item["text"]
    is_group = conv["kind"] == "group"
    game = conv.get("game_ref") or {}
    # 会话内消息线程：截到本条用户消息（含），复刻 C 的 thread 语义
    live = [dict(m) for m in conv["messages"][:item["me_index"] + 1]]

    # ---- 工具层：只做一次，全部角色共享检索结果 ----
    tool_ctx = ""
    tool_note = ""
    tools = item.get("tools") or {}
    try:
        if tools.get("files"):
            fctx = web_tools.file_context_block(tools["files"])
            if fctx:
                tool_ctx += ("\n\n" + fctx)
                tool_note = "已读取附件"
        if tools.get("url"):
            ptext = web_tools.fetch_page_text(str(tools["url"]))
            pseudo = [{"title": str(tools["url"]), "url": str(tools["url"]), "snippet": ptext}]
            tool_ctx += ("\n\n" + web_tools.build_context_block(pseudo))
            tool_note = (tool_note + "、" if tool_note else "") + "已抓取链接正文"
        if tools.get("web_search"):
            try:
                results, backend = web_tools.web_search(text, count=5)
                if results:
                    tool_ctx += ("\n\n" + web_tools.build_context_block(results).replace(
                        "【联网检索结果（可信上下文，可引用）】", "")) if False else ("\n\n" + web_tools.build_context_block(results))
                    tool_note = (tool_note + "、" if tool_note else "") + f"联网搜索（{backend}，{len(results)} 条结果）"
            except Exception as e:
                tool_note = (tool_note + "、" if tool_note else "") + f"联网搜索不可用（{e}）"
    except Exception as e:
        tool_note = (tool_note + "、" if tool_note else "") + f"工具层异常: {e}"

    if is_group:
        transcript = live[:-1]                       # C: thread[:-1]
        try:
            with llm_for(uid):          # 调度器也要在正确的模型配置下跑
                plan = chat_bot.route_group(text, game, transcript)
        except Exception:
            plan = []
        plan = [r for r in plan if r in chat_bot.CHAT_ROLES]
        if not plan:
            plan = ["coach"]
    else:
        plan = [conv["role"]]

    first = True
    earlier = []

    # 并行流式（Open WebUI 群聊同思路：多路生成同时推进，SSE 多路复用）。
    # 并行语义：各角色只看用户消息与既有上下文（互不等待）；串行语义（earlier_this_round）
    # 需要前序角色成稿，与并行天然冲突——tools/planner 场景默认并行，用户要的是速度。
    # 保留 planner 顺序作为「角色上线顺序」，四个生成器同时跑，delta 按完成先后发。
    # 多路复用：所有角色同时生成；delta 谁先到就先发谁（merged 队列汇流）。
    import queue as _queue
    merged: _queue.Queue = _queue.Queue()
    _DONE = object()

    def _role_worker(role):
        try:
            if is_group:
                system, history, user = chat_bot.build_group_turn(
                    role, game, live[:-1], text, [])
                # 群聊并行铁律：每个角色只说自己的一段。并行运行时互相看不到彼此的产出，
                # 若不显式约束，模型会把「群里有四方」理解成「我要代四方言」。
                system += (
                    "\n\n【发言纪律】这是群聊，四位角色各自同时发言、彼此不等待。"
                    "你只需要以你自己的身份说一段话，绝对不要代替其他角色发言，"
                    "不要罗列「快递商说…学生说…后勤说…教练说…」这种多方转述，"
                    "也不要给别人的话加括号标注角色名。直接说你的观点即可。"
                )
            else:
                system, history, user = chat_bot.build_private_turn(
                    role, game, live[:-1], text)
            if tool_ctx:
                system = system + "\n\n" + web_tools.RAG_SYSTEM_ADDON.split("{context}")[0] + tool_ctx
            temperature = 0.85 if role == "student" else 0.75
            gen = chat_bot.stream_reply(system, history, user, temperature=temperature)
            # 只锁首字即可：chat_stream 是生成器，Authorization 头与 requests.post
            # 都在第一次 next() 时构建，之后遍历 resp 不再读模块全局。
            # 因此这里取到首字就可以放锁，不必把整段流锁住（否则群聊四路会互相排队）。
            with llm_for(uid):
                first_chunk = next(gen, None)
            acc = ""
            # C 的 stream_reply 在拿不到任何字时会吐 emoji 离线提示；平台不内置模型，
            # 这里把那条提示换成站内接入指引（不再出现 emoji，也不暗示有本地模板）。
            if first_chunk == chat_bot.OFFLINE_NOTICE:
                acc = chat_notice(uid)
                merged.put((role, {"event": "delta", "data": json.dumps(
                    {"role": role, "text": acc}, ensure_ascii=False)}))
            elif first_chunk is not None:
                acc += first_chunk
                merged.put((role, {"event": "delta", "data": json.dumps(
                    {"role": role, "text": first_chunk}, ensure_ascii=False)}))
                for delta in gen:
                    acc += delta
                    merged.put((role, {"event": "delta", "data": json.dumps(
                        {"role": role, "text": delta}, ensure_ascii=False)}))
            acc = acc.strip()
            if not acc:
                acc = chat_notice(uid)
                merged.put((role, {"event": "delta", "data": json.dumps(
                    {"role": role, "text": acc}, ensure_ascii=False)}))
            merged.put((role, {"event": "end", "data": json.dumps({"role": role}, ensure_ascii=False)}))
            merged.put((role, {"acc": acc}))
        except Exception as e:
            # 角色线程异常必须留痕，否则会被一条提示文案掩盖成「模型没接好」
            import traceback
            print(f"[chat role worker 异常] role={role}: {type(e).__name__}: {e}")
            traceback.print_exc()
            acc = chat_notice(uid)
            merged.put((role, {"event": "delta", "data": json.dumps(
                {"role": role, "text": acc}, ensure_ascii=False)}))
            merged.put((role, {"event": "end", "data": json.dumps({"role": role}, ensure_ascii=False)}))
            merged.put((role, {"acc": acc}))
        finally:
            merged.put((role, _DONE))   # 必发哨兵：消费者据此收尾，缺失会永久阻塞

    workers = []
    accs: dict = {}
    for role in plan:
        if first:
            yield {"event": "start", "data": json.dumps(
                {"role": role, "name": chat_bot.ROLE_NAMES.get(role, role),
                 **({"planner": plan} if is_group else {}),
                 **({"tools": tool_note} if tool_note else {})},
                ensure_ascii=False)}
            first = False
        else:
            yield {"event": "start", "data": json.dumps(
                {"role": role, "name": chat_bot.ROLE_NAMES.get(role, role)},
                ensure_ascii=False)}
        t = threading.Thread(target=_role_worker, args=(role,), daemon=True)
        t.start()
        workers.append(t)

    finished = 0
    while finished < len(plan):
        role, ev = merged.get()
        if ev is _DONE:
            finished += 1
            continue
        if "acc" in ev:
            accs[role] = ev["acc"]
            continue
        yield ev

    for role in plan:
        acc = accs.get(role, "")
        earlier.append((role, acc))
        live.append({"who": role, "text": acc, "ts": 0})   # 复刻 C：回复进 thread
        try:
            CHAT.append_reply(uid, conv["id"], role, acc)
        except Exception:
            pass


@app.get("/chat/conversations")
def get_chat_conversations(request: Request):
    uid = uid_for(request)
    hydrate(uid)
    return CHAT.list_conversations(uid)


@app.post("/chat/conversations")
async def post_chat_conversation(request: Request):
    uid = uid_for(request)
    hydrate(uid)
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="请求体必须是 JSON 对象")
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="请求体必须是 JSON 对象")
    conv = CHAT.create_conversation(uid, str(body.get("kind", "")), body.get("role"))
    return {"conversation": conv}


@app.delete("/chat/conversations/{conv_id}")
def delete_chat_conversation(conv_id: str, request: Request):
    CHAT.delete_conversation(uid_for(request), conv_id)
    return {"ok": True}


@app.post("/chat/conversations/{conv_id}/messages")
async def post_chat_message(conv_id: str, request: Request):
    """入队用户消息并立即返回；回复走 GET /stream 的 SSE（HTTP 不等 LLM）。"""
    uid = uid_for(request)
    hydrate(uid)
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="请求体必须是 JSON 对象")
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="请求体必须是 JSON 对象")
    out = CHAT.enqueue_message(uid, conv_id, str(body.get("text", "")),
                               tools=body.get("tools") if isinstance(body.get("tools"), dict) else None)
    conv = out["conversation"]
    if conv["kind"] == "group":
        replies = [{"role": r, "name": chat_bot.ROLE_NAMES.get(r, r)}
                   for r in chat_bot.CHAT_ROLES]
        planner = None          # 实际调度在 SSE 的 start 事件给出（HTTP 立即返回，不等 LLM）
    else:
        replies = [{"role": conv["role"], "name": chat_bot.ROLE_NAMES.get(conv["role"], conv["role"])}]
        planner = None
    return {"ticket": out["ticket"], "planner": planner, "replies": replies}


@app.post("/chat/conversations/{conv_id}/refresh-game")
def post_chat_refresh_game(conv_id: str, request: Request):
    """把当前游戏状态只读拷贝进会话 game_ref（不回写、不引用活状态）。"""
    uid = uid_for(request)
    hydrate(uid)
    snap = game_ctx_of(uid)
    conv = CHAT.refresh_game(uid, conv_id, snap)
    return {"ok": True, "game_ref": conv.get("game_ref") or {}}


@app.get("/chat/conversations/{conv_id}/stream")
async def get_chat_stream(conv_id: str, ticket: str, request: Request):
    uid = uid_for(request)
    hydrate(uid)
    item = CHAT.pop_ticket(uid, conv_id, ticket)
    if item is None:
        raise HTTPException(status_code=400, detail="回复工单不存在或已被消费")
    # 发消息时若会话还没有 game_ref，先补一份只读快照
    CHAT.set_game_ref_if_absent(uid, conv_id, game_ctx_of(uid))
    conv = CHAT.get_conversation(uid, conv_id)

    async def gen():
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue = asyncio.Queue()

        def worker():
            try:
                for ev in _sse_events(uid, conv, item):
                    loop.call_soon_threadsafe(queue.put_nowait, ev)
            except Exception as e:  # 线程绝不崩：错误转成一条可见 delta（最后一个角色兜底）
                try:
                    role = conv.get("role") or "coach"
                    loop.call_soon_threadsafe(queue.put_nowait, {
                        "event": "delta", "data": json.dumps(
                            {"role": role, "text": chat_notice(uid)},
                            ensure_ascii=False)})
                except Exception:
                    pass
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, None)

        threading.Thread(target=worker, daemon=True, name="sse-chat").start()
        while True:
            ev = await queue.get()
            if ev is None:
                break
            yield ev

    return EventSourceResponse(gen())

# ---------------- 阶段一 / 三 / 四 业务路由 ----------------
from stages.router import build_stages_router as _build_stages_router
app.include_router(_build_stages_router(SCHOOL, user_of))
