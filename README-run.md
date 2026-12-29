# 运行与配置

## 环境要求

- Node.js 20 及以上（开发验证使用 Node 24）
- Python 3.10 及以上
- 可用的现代浏览器（WebGL + ES Modules）

## 安装与启动

```bash
# 在仓库根目录
python3 -m venv .venv
./kernel-api/setup_deps.sh     # 安装 fastapi / uvicorn / sse-starlette / requests / python-dotenv / langgraph
./start.sh                     # 启动内核 :8790 与站点壳 :8788
```

- 站点：<http://127.0.0.1:8788>
- 内核文档：<http://127.0.0.1:8790/docs>

`start.sh` 会先后启动 `kernel-api`（FastAPI，:8790）与 `server.mjs`（Node 站点壳，:8788）。
解释器查找顺序：环境变量 `STATION_VENV_PYTHON`，其次仓库根 `.venv/bin/python`，最后系统 `python3`。
没有 `.venv` 时也可以直接用系统 Python 启动，但需自行保证 `kernel-api/requirements.txt` 的依赖已安装。

内核的课程计算包（`station_graph`）已随仓库放在 `engine/`，无需额外准备旧的 C 项目目录。
如需指向其他副本，设置 `STATION_C_ROOT` 即可。

## 教师账号与密码

- 教师邮箱固定为 `2024060020@buct.edu.cn`，角色 `teacher`，公开注册无法创建或覆盖。
- 初始密码取环境变量 `STATION_TEACHER_PASSWORD`；未设置时为 `teacher-2026`。
- 该密码只在首次建库、创建教师账号时写入；已有数据库不会因环境变量变化而改密。

## 模型接入（必做，平台不内置模型）

登录后进入「模型」页，填 Base URL 与 API Key，点「获取模型列表」，选一个模型，
「保存并启用」。配置按用户隔离保存在 `kernel-api/data/users/<uid>/provider.json`，
密钥只在服务端，接口只回掩码。

也可以配置平台默认模型（所有未单独设置的用户生效）：

```bash
export STATION_DEFAULT_BASE_URL="https://api.example.com/v1"
export STATION_DEFAULT_MODEL="your-model-name"
export STATION_DEFAULT_API_KEY="your-key"
```

兼容任何 OpenAI 协议服务：火山方舟、DeepSeek、OpenAI、DashScope、one-api 中转、
本机 vLLM / Ollama / LM Studio 都可以。Base URL 形如 `https://api.xxx.com/v1`。

没有接入模型时：剧情页、纪事、知识清单都不会生成内容，只给接入提示。
平台没有本地模板回退，也不会用假数据冒充模型输出；模型超时或失败时接口返回 502 与重试提示。

## 注册与登录

- 仅允许 `@buct.edu.cn` 学校邮箱注册；其他邮箱会提示「请使用学校邮箱注册，否则无法记录成绩」。
- 注册成功后自动登录并跳转学生端 `/play/`；教师登录后跳转 `/teacher/`。
- 登录态通过 HttpOnly Cookie（`station_session`，7 天有效）维持。
- 邮箱验证码通道已下线，注册不需要验证码。

## 课堂轮次与数据

- 轮次状态机：`waiting`（等待教师开始）→ `active`（学生经营）→ `closed`（已结束出分）。
- 同一时间至多一个 `active`；结束出分在一个事务内完成并公布成绩。
- 成绩公布闸门在后端：`published` 之前，任何学生接口都不返回终期分与排名。
- 学生端每 2 秒轮询 `/api/station/run/overview`；教师端每 3 秒刷新花名册与状态。
- 运行时数据保存在 `kernel-api/data/`（SQLite、模型配置、对话记录），已在 `.gitignore` 中。
- 需要清空开发环境数据时，删除 `kernel-api/data/school/school.db` 后重启内核即可重建账号与轮次。

## 测试

```bash
# 内核用例（9 项，零网络，模板模式）
.venv/bin/python -m pytest kernel-api/tests -q

# 全生命周期 E2E（32 项断言；自起 :8791 / :8920 与临时数据）
bash tools/e2e_school.sh

# 章节叙事验收（5 项；自起 :8792 / :8921 与临时数据）
bash tools/e2e_chapter.sh

# 红线扫描（emoji / 波浪号文案 / 废弃视觉 / 全局排行榜不得回归）
bash tools/redline_check.sh

# M3 数学内核对账
.venv/bin/python tools/verify_math.py M3
```

E2E 脚本会优先用仓库根 `.venv`；没有时回退系统 `python3`。也可用 `STATION_VENV_PYTHON` 指定解释器。
`tools/e2e_chapter.sh` 中的 A2 到 A5 需要真实模型，默认跳过；接入模型后可设 `STATION_E2E_MODEL=1`
与 `STATION_SITE` 手动运行 `node tools/e2e_chapter.mjs`。

## 环境变量

| 变量 | 默认值 | 说明 |
|---|---|---|
| `PORT` | `8788` | 站点壳端口 |
| `HOST` | `0.0.0.0` | 站点壳监听地址 |
| `STATION_KERNEL_BASE_URL` | `http://127.0.0.1:8790` | 站点壳代理的内核地址 |
| `STATION_C_ROOT` | `<repo>/engine` | 课程内核 `station_graph` 所在目录 |
| `STATION_KERNEL_API_ROOT` | `<repo>/kernel-api` | 内核数据目录与模块根 |
| `STATION_TEACHER_PASSWORD` | `teacher-2026` | 教师账号首次创建时的密码 |
| `STATION_DEFAULT_BASE_URL` | 空 | 平台默认模型 Base URL |
| `STATION_DEFAULT_MODEL` | 空 | 平台默认模型名 |
| `STATION_DEFAULT_API_KEY` | 空 | 平台默认模型密钥（仅服务端） |
| `STATION_ALLOW_TEMPLATE` | 未设置 | 仅测试用：允许模板回退 |
| `STATION_VENV_PYTHON` | 空 | 指定内核解释器路径 |
| `CHROME_PATH` | macOS 默认 Chrome 路径 | E2E 无头浏览器路径（Linux 等环境需指定） |

## 常见问题

- **启动后页面空白或接口 502**：内核未起来，先看 `/tmp/station-kernel.log`；确认依赖已安装、端口 8790 未被占用。
- **剧情/纪事不生成**：尚未接入模型，或模型服务不可用；到「模型」页检查配置后重试。
- **教师端显示等待开始**：教师需先在教师端点「开始本轮实训」，学生端才会解锁。
- **学生收不到成绩**：成绩在教师点「结束本轮实训并出分」后统一公布；公布前学生端只显示等待。
- **更换端口**：站点壳用 `PORT`；内核端口在 `kernel-api/run.sh` 与 `start.sh` 中，修改时同步更新 `STATION_KERNEL_BASE_URL`。
