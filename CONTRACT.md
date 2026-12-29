# 多智能体快递驿站平台 · 工程契约（v2 · 2026-12-02 课堂轮次化）

唯一事实来源：交接提示词 v3 + 课堂平台化改造（2026-12-02）。本文件定义目录归属、API 契约与红线。**改契约必须先改本文件。**

## 2026-12-02 平台化改造摘要（只改账号/教师控制/状态存储/成绩公布，经营模型与评分公式不变）

- 账号：平台内核 SQLite（`kernel-api/data/school/school.db`）。注册仅限学校邮箱
  `@buct.edu.cn`，角色固定 student；教师账号固定 `2024060020@buct.edu.cn`（role=teacher，
  后台预置，公开注册不可创建或覆盖）。密码 scrypt 哈希。同一邮箱一份进度。
- 整轮控制：`runs` 表只有 waiting/active/closed 三态；同一时间至多一个 active；
  结束出分在一个事务里完成（锁提交 -> 读全班数据 -> B=min(18万,max(16万,最高存活利润))
  统一算分 -> 写 scores -> closed+published -> 公布）；closed 可重新结算（只重排名）
  与开启下一轮（新 run，按 run_id+邮箱 隔离，不复用旧数据）。
- 成绩公布闸门在后端：published 前任何接口不返回终期分/排名；学生只看得到自己的结果。
- 学生端 2 秒轮询 `/run/overview`；waiting 锁页、active 经营、closed 显示本人终期结果。
- 终期评分内核 `ScoreCalc`（公式 = 原 GameEngine.finish，逐式一致）；旧全局排行榜
  （leaderboard.json / /finish / __final 自动出分）移除。

## 目录与归属（写前看这张表，避免踩线）

| 路径 | 归属 | 内容 |
|---|---|---|
| `station/` | 重构站根 | 本契约、site.css、base.css、site.js、tomato.png |
| `station/scene/` | 场景 A | 雨夜驿站 3D 场景（iframe 目标，禁止改动其内部逻辑） |
| `station/fonts/` `station/images/` | 静态资源 | 从快照拷贝的字体与图片 |
| `station/index.html` | ui-web | 首页（骨架照快照，场景换 A） |
| `station/login/` | ui-web | 登录注册页（学校邮箱注册 + 登录双视图） |
| `station/teacher/` | ui-web | 教师端控制台（轮次控制 / 花名册 / 成绩导出） |
| `station/chapters/` | ui-web | 篇章卡片页（四卡格式保留，新配色） |
| `station/models/` | ui-web | 模型配置页 |
| `station/about/` | ui-web | 关于页 |
| `station/play/` | ui-web | 剧情主流层（逐期剧情 + 行动台 + 速查手册 + 课堂轮询） |
| `station/chat/` | chat-ui | PiBot 1:1 对话层 |
| `station/kernel-api/` | kernel-api | FastAPI 内核服务（代理 C + 平台层 school.py，不得改 C 源码） |
| `station/server.mjs` | ui-web | Node 服务器：静态 + 平台层/业务 API 透明代理 + /teacher 页面守卫 |
| `engine/station_graph/` | C 内核副本 | 只读，禁止修改（课程计算与 Agent 内核） |
| `/tmp/PiBot/web/src/gbot-ui/` | PiBot 参考 | 只读参考 |

## 运行拓扑（本地开发）

```
浏览器 → :8788 (server.mjs, Node)
             ├─ 静态文件 = station/（/teacher 有角色守卫：非教师跳转）
             ├─ /api/auth/* → 127.0.0.1:8790 /auth/*（平台层：注册/登录/会话，cookie 透传）
             ├─ /api/run/*  → 127.0.0.1:8790 /run/*（整轮控制/花名册/成绩，cookie 透传）
             └─ /api/station/* → 127.0.0.1:8790（游戏/叙事/对话内核，cookie 透传，未登录 401）
FastAPI 内核 → import C 的 station_graph（sys.path 指向 C 根目录，cwd=C 根目录使 .env 生效）
             └─ school.py：SQLite 平台层（users/sessions/runs/student_states/submissions/scores）
```

## 内核 API 契约（kernel-api 实现，ui-web / chat-ui 消费）

身份：浏览器带 HttpOnly cookie `station_session`（内核 /auth/login 签发，7 天）。
数据隔离键 = `"<run_id>:<email>"`（学生经营数据）；教师接口一律后端 `require_teacher`。
统一 JSON 错误：`{"detail": "中文原因"}`。

### 平台层（school.py，前缀 /auth /run）
- `POST /auth/signup` `{name?, email, password}` → 仅学校邮箱；角色固定 student；
  教师邮箱拒绝；非学校邮箱 400「请使用学校邮箱注册，否则无法记录成绩」
- `POST /auth/login` `{email, password}` → `{user:{email,name,role}, redirect}`；
  teacher → `/teacher/`，student → `/play/`
- `POST /auth/logout`；`GET /auth/session` → `{authenticated, user}`
- `GET /run/state` → 当前轮次 `{run_id, round_no, status, published}`（登录可读）
- `GET /run/overview` → 学生端聚合：轮次状态 + 自己的 game 状态 + `result`（公布前恒 null）
- `POST /run/start`（教师）waiting → active；仅一个 active
- `POST /run/close` `{force?}`（教师）出分事务；未完成学生时 409
  `{detail:"有学生未完成", unfinished:[邮箱]}`；force=true 标记 unfinished 不参与排名
- `POST /run/resettle`（教师）只重排名，不改 closed、不重开提交
- `POST /run/next`（教师）closed → 新 waiting run，round_no+1；active 时 409
- `GET /run/roster`（教师）花名册 `{students:[{email,name,period,started,completed,missing}]}`（无成绩数字）
- `GET /run/scores`（教师）published 前 `scores:null`
- `GET /run/rounds` / `GET /run/round_scores?run_id=`（教师）轮次列表与历史成绩（仅 published）
- `GET /run/export[?run_id=]`（教师）CSV `邮箱,姓名,终期分,排名`；未公布 409

### 游戏进程（学生经营；数据按 run_id+email 隔离并即时落盘 SQLite）
- `GET /state` → `{started, period, sat, cum_complaint, total_profit, consec_loss, sat_low_streak,
  device_floor, terminated, final_round, history:[...]}`；重启/换设备由 SQLite 自动恢复
- `POST /action`（仅 student + run active；waiting/closed 423）body
  `{"merchant_price, storage_level, station_ad, cabinet_hardware, staff_budget"}` →
  `{result:<graph完整结果>, state:<更新后状态>}`；本期结果（件量/利润/满意度/投诉）可见，
  **不含任何终期评分**；每期写 submissions、状态写 student_states（同一事务语义）
- `POST /reset` → 学生禁用（403）；仅头直连本地调试可用
- `GET /history` → `{history:[...]}`

### 终期评分内核 ScoreCalc（game_engine.py）
- `ScoreCalc.finish_from_state(state, bench)`：公式与 app.py L648-769 一致
  （利润分 = min(100, 利润/B×100) × sat_gate；主观 20/10/10/5；出局 0 分）
- `ScoreCalc.bench_from_profits([...])` = min(18万, max(16万, 最高存活利润))
- 评分只在教师 close_run 事务里批量调用并写 `scores` 表（detail 存完整明细）

### 定稿口径备忘（前端必须与此一致，来源 config.py）
- 总期数 `MONTHLY_TOTAL_PERIODS = 7`（每生独立完成第 1 到第 7 期；前 6 期练习不评分，第 7 期计分）
- 投诉三线：`WARN_THRESHOLD=50` 预警 / `MEETING_THRESHOLD=100` 约谈 / `TERMINATE_THRESHOLD=140` 清退
- 满意度出局：连续 2 期 ≤20 或第 7 期 ≤20；连续 3 期亏损破产

### 速查手册 / 配置数据
- `GET /manual` → 一次性返回前端渲染手册所需静态数据：出局线表、档位速查表（STAFF/DEVICE/AD/STORAGE_MAP、
  各 RULER）、硬规则五条文案、关键参数（需求函数、0.70 约束、权重 50/50、主观 20/10/15、满分线口径、
  前 6 期不评分、MONTHLY_TOTAL_PERIODS）。来源：config.py + knowledge.py，**文案禁用波浪号**。

### 对话层（平行空间：不读写任何计分状态）
- `GET /chat/conversations?uid=` → `[{id, title, updated_at, unread, messages:[{who, text, ts}]}]`
  （存储：`data/users/<uid>/chats.json`；群聊固定一条种子会话「经营群聊」+ 私聊按需建）
- `POST /chat/conversations` body `{kind:"group"|"private", role?}` → 新会话
- `DELETE /chat/conversations/{id}`
- `POST /chat/conversations/{id}/messages` body `{text}` →
  `{"planner":["courier","student"]?, "replies":[{role, name}]}`；**HTTP 立即返回，回复走 SSE**：
- `GET /chat/conversations/{id}/stream?ticket=<id>` → SSE 流：
  `event: start` `{role,name}` → 多个 `event: delta` `{role, text}` → `event: end` `{role}`。
  私聊单回复无 planner；群聊先 `/planner` 一次 LLM JSON 调度（route_group），随后按序各角色流式。
  LLM 不可用：每个角色回 `OFFLINE_NOTICE`（chat_bot 原文），对话线程不崩。
- 会话内 `game` 快照来源：该会话创建/最近一次刷新时从游戏会话复制的只读副本（`game_ref` 字段），
  提供显式 `POST /chat/conversations/{id}/refresh-game` 把当前游戏状态只读拷贝进会话。
  **除该拷贝外，聊天读写任何计分/进度状态 = 严重 bug。**

### LLM 状态
- `GET /llm/status` → `{available, configured}`（透传 llm_client）
- `POST /llm/force-local` body `{"enabled": bool}` → 测试辅助开关（kernel-api 扩展端点）

### LLM 输出校验（2026-11-28 增补）
C 的 `agents.py` 拿到非空文本就当角色反馈使用，不做格式校验。kernel-api 在 `/action` 出口
统一检查 `feedback_courier / feedback_student / feedback_logistics / coach_report /
coach_advice / coach_recommend / judge_reason`：命中 JSON 残片、占位符（ok/true/null）
或纯标点时，替换为一句如实告知并在 `result.llm_text_invalid` 里列出字段名。
**只改展示文案，不碰任何数字字段，不改变计分。**

### 章节叙事层（2026-11-28 新增，设计见 docs/DESIGN-v4-chapter-game.md）
叙事层与计分层的界线：**只读计分快照，只写叙事账本，绝不回写任何计分/进度状态。**
账本落 `data/users/<uid>/narrative.json`，与 `chats.json`、`leaderboard.json` 相互独立。

- `GET /story/state` → 当前章、章首幕、会诊、要约、插曲、约谈、质询配额、
  三方关系、章节标题表、`model_ready`。**纯读，不触发生成。**
- `POST /story/scene` → 导演 Agent 生成章首幕 `{title, opening[], conflict, warning, anchor, course}`
- `POST /story/briefing` → 执行前三方会诊 `{lines:{courier,student,logistics}}`
- `POST /story/stance` body `{"stance"}` → 记录选边（纯叙事，不改数字）
- `POST /story/offer` → 一则带条件的要约
  `{from, ask, condition:{param,op,value}, condition_text, give, reason}`
- `POST /story/offer/respond` body `{"action":"accept|reject|counter"}` → 回应
- `POST /story/ask` body `{"role","question"}` → 质询，每章 2 次配额
  `{intel:{text, topic, direction, direction_ok, confidence}}`
- `POST /story/interview` / `POST /story/interview/choose` body `{"key":"own_up|deflect|bet"}`
- `POST /story/incident` / `POST /story/incident/choose` body `{"label"}`
- `GET /story/recap` → 终局纪事 `{recap:{chronicle[],endings{},concepts[]}, review, error}`

**要约条件的取值域由服务端夹取**（`_sanitize_condition`），保证模型给出的条件玩家一定做得到：
`merchant_price` 0.30 到 0.90、`storage_level` 与 `station_ad` 0 到 2、
`cabinet_hardware` 与 `staff_budget` 低/中/高。条件只针对玩家自己要提交的参数，
`give` 只能是叙事或情报，**绝不承诺改变任何结算数字**。

**剧情层不设模板降级（验收 A1）**：模型未接入 → 409 `{detail, no_template:true, need_model:true}`；
已接入但本次调用失败或输出不可用 → 502 `{detail, no_template:true, retry:true}`。
任何情况下页面都不得出现替代文案。

**情报方向校验（验收 A5）**：Agent 必须回结构化 `direction`，服务端用 `math_core` 口径算出
真实走向（`compute_truth`）并逐条比对，结果写入 `direction_ok`。

**插曲可复现（验收 A7）**：候选池由状态确定性判定（`incident_candidates`），
模型只能在候选池内选材与展开，越界选题退回首项。

## 登录代理契约（server.mjs，2026-12-02 起为内核平台层透明代理）

- **账号与会话全部在内核 SQLite**（school.py）：server.mjs 不再保存任何用户资料或会话。
  `/api/auth/*` → 内核 `/auth/*`；`/api/run/*` → 内核 `/run/*`；cookie 原样透传。
- `GET /api/auth/config` → `{signup_url: null, local: true}`（注册在登录页内完成）
- `GET|POST /api/station/*` → 反向代理 `127.0.0.1:8790`（cookie 透传，未登录 401）；
  `/api/station/run/*` 的教师端点在壳层再拦一次非 teacher（内核同样校验，双保险）
- 页面守卫：`/teacher` 未登录 → `/login/?next=/teacher/`；学生 → `/play/`（后端校验才是安全边界）
- 静态：`station/` 下按路径服务，`/` → index.html；找不到 → 404 页（骨架风格）

### 前端推导值（2026-11-28 增补）
除接口返回的结算数字外，前端允许展示由 `GET /manual` 常量推导的结构性数值（如保本件量、
档位不满率读数、快递商单件利润）。约束三条：
1. 必须带 `data-kind="derived"` 标记与「推导值」字样；
2. 不得用于替代任何接口返回的结算数字，两者冲突时以结算为准；
3. 推导公式只能取自 manual 里的常量，禁止在前端硬编码任何业务常数。

## 红线（违反 = 返工）

1. 分数 100% 由 math_core 公式算出；LLM 只解释不改分。
2. 文档定稿项不可动：周期口径、需求函数 P=2.0−0.0005Q、50/50 权重、主观 20/10/10/5、
   基准带 B=min(18万,max(16万,全班最高存活利润))。
3. C 源码零改动；kernel-api 只能 import 与包装。
4. 聊天与章节叙事层都不读写计分状态（隔离测试进验收 A6）。
5. 全站禁 emoji（含 OFFLINE_NOTICE 与 C 侧产出文本里的既有 emoji 场景：内核照原文返回，
   **前端渲染时过滤 emoji**；验收 A8 自动扫描页面全文）。
6. 区间文案禁用波浪号（Markdown 删除线坑）。
7. **成绩公布闸门在后端**：published 前，任何学生可达接口不得返回终期分或排名；
   学生只能看到自己的结果与进度，不得看到他人邮箱/成绩/排名。
8. 已废弃视觉不得出现：星野紫渐变、玻璃拟态气泡、渐变发光按钮。
9. 对话层 UI 1:1 对齐 PiBot（gbot-ui tokens + conversation-chat 结构）；其余页面以快照底座为准。
10. 学生经营数据、提交、成绩全部按 `run_id + email` 存 SQLite；禁止用 session/localStorage
    保存整轮状态与成绩；重启、换设备、断网重连都以数据库为准。
11. 学生不可调用开始/结束/结算接口；教师控制接口一律后端 `require_teacher` 校验。
