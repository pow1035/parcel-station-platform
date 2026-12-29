# 多智能体快递驿站平台

面向经管类实训课程的「雨夜驿站」模拟经营平台。学生在一学期 7 期经营中完成定价、保管费、广告、设备与人手配置，获得快递商、学生、后勤三方 Agent 的实时反馈，以及 AI 教练复盘和 AI 裁判评分；教师以整轮为单位控制实训的开始与结束，系统统一结算并公布成绩；出分后学生可以查看本人成绩、七章纪事、课程复盘与知识清单。

![首页](docs/screenshots/home.jpg)

## 功能概览

### 学生端

- 学校邮箱注册（`@buct.edu.cn`），登录后进入当前课堂轮次
- 轮次等待时锁定页面，教师开始后解锁
- 7 期经营决策：分成价、保管费、广告、设备投入、员工投入
- 每期三方 Agent 反馈（快递商 / 学生 / 后勤）、AI 教练复盘、AI 裁判评分
- 满意度、投诉、利润、保本线推导、设备档棘轮（只能持平或升档）、速查手册
- 出分后展示本人终期结果：综合分 = 利润分 50% + 主观评价分 50%，含利润分、主观分、排名、满分线
- 七章纪事、课程复盘、知识清单对照表与课程附件下载
- 每 2 秒轮询轮次状态，自动响应教师开始、结束与重新开启

### 教师端

- 预置教师账号 `2024060020@buct.edu.cn`，公开注册无法创建或覆盖
- 整轮控制：开始本轮实训、结束本轮实训并出分、重新结算、开启下一轮
- 学生进度花名册（每 3 秒刷新）：姓名、邮箱、当前期次、完成/缺交
- 成绩与排名（公布后可见）、历史轮次回看、成绩 CSV 导出
- 结束出分前预检未完成名单，可选择强制结束并标记未完成

### 站点其他页面

- 首页：雨夜驿站 3D 场景与打字机文案、访客登录/注册入口
- 篇章页、模型接入页、关于页、1:1 对话页
- 模型接入支持 OpenAI 兼容协议，按用户隔离，密钥只留服务端；未接入时明确提示，不生成假内容

![篇章](docs/screenshots/chapters.jpg)

## 技术架构

```
浏览器
  │  http://127.0.0.1:8788
  ▼
server.mjs（Node：静态文件 + 反向代理 + 页面守卫）
  ├─ 静态：index / login / play / teacher / chapters / chat / models / about / scene
  ├─ /api/auth/*    ─┐
  ├─ /api/run/*     ─┼─► kernel-api（FastAPI :8790）
  └─ /api/station/* ─┘       ├─ 平台层 school.py（SQLite：users / sessions / runs / student_states / submissions / scores）
                              └─ engine/station_graph（课程内核只读副本：math_core / agents / knowledge）
```

- 前端：原生 HTML、CSS、JavaScript，无框架、无构建步骤；Three.js 雨夜场景
- 站点壳：Node 24，负责静态资源、登录态透传、教师页角色守卫、API 反向代理
- 内核：FastAPI + SQLite（WAL），负责账号、轮次、成绩、叙事与模型接入
- 经营计算与评分：全部来自 `engine/station_graph` 的 `math_core` 与平台层 `ScoreCalc`，前端不参与算分

## 快速开始

环境要求：Node.js 20 及以上、Python 3.10 及以上。

```bash
git clone https://github.com/pow1035/parcel-station-platform.git
cd parcel-station-platform

python3 -m venv .venv
./kernel-api/setup_deps.sh
./start.sh
```

打开 <http://127.0.0.1:8788>。

- 教师账号：`2024060020@buct.edu.cn`，初始密码由 `STATION_TEACHER_PASSWORD` 指定，未设置时为 `teacher-2026`（仅首次创建时写入）
- 学生账号：使用 `@buct.edu.cn` 学校邮箱在登录页注册
- 模型接入：登录后在「模型」页填写 OpenAI 兼容服务的 Base URL、API Key 与模型并保存；或用环境变量配置平台默认模型

更多运行与配置说明见 [README-run.md](README-run.md)。

## 课堂使用流程

1. 教师登录 `/teacher/`，若还没有轮次，点「开启下一轮」创建第 1 轮（`waiting`）
2. 学生用学校邮箱注册登录，页面显示等待老师开始
3. 教师点「开始本轮实训」，轮次变为 `active`
4. 学生完成 7 期经营；教师页实时查看学生进度
5. 教师点「结束本轮实训并出分」，系统在同一事务内统一结算并公布成绩
6. 学生端自动显示本人成绩、七章纪事、课程复盘、知识清单与附件；教师可重新结算、导出 CSV 或开启下一轮

## 测试

```bash
# 内核用例（9 项，零网络）
.venv/bin/python -m pytest kernel-api/tests -q

# 全生命周期 E2E（32 项断言，自起临时内核与站点）
bash tools/e2e_school.sh

# 章节叙事验收（5 项）
bash tools/e2e_chapter.sh

# 红线扫描
bash tools/redline_check.sh

# M3 数学内核对账
.venv/bin/python tools/verify_math.py M3
```

## 目录结构

```
.
├── index.html / index.js / index.css      首页与打字机
├── scene/                                 3D 雨夜驿站场景
├── login/                                 登录与注册
├── play/                                  学生端：剧情流、行动台、终期结果、知识清单
├── teacher/                               教师端：整轮控制、花名册、成绩、轮次
├── chapters/ chat/ models/ about/         篇章、对话、模型、关于
├── server.mjs                             Node 站点壳
├── kernel-api/                            FastAPI 内核（平台层 + 课程内核适配）
├── engine/station_graph/                  课程内核只读副本
├── docs/                                  设计文档、课程资料、M3 对账、截图
├── tools/                                 E2E、红线扫描、数学对账、CDP 工具
├── CONTRACT.md                            工程契约（改动前先读）
└── README-run.md                          运行与配置细节
```

## 数据与安全

- 运行时数据统一保存在 `kernel-api/data/`（SQLite、模型配置、对话记录），已在 `.gitignore` 中，不入库
- 模型 API Key、邮件配置等敏感文件不入库；接口只返回密钥掩码
- 成绩公布闸门在后端：公布之前，任何学生接口都不返回终期分与排名
- 教师接口全部后端鉴权；学生无法调用教师控制、花名册与成绩导出接口
- 学生只能看到自己的成绩；教师端可见全班成绩与排名

## 说明与已知限制

- AI 剧情、纪事与知识清单依赖外部模型服务；模型超时或失败时接口返回 502 与重试提示，不会降级为模板假数据
- 页面不依赖构建工具；静态资源通过 `?v=` 版本参数控制缓存
- 浏览器需要支持 WebGL 与 ES Modules
- 教师初始密码仅在首次建库时写入，修改环境变量不会覆盖已有数据库中的密码

## 参考文档

- [CONTRACT.md](CONTRACT.md)：工程契约、目录归属与红线
- [README-run.md](README-run.md)：安装、环境变量、测试与常见问题
- [docs/DESIGN-v4-chapter-game.md](docs/DESIGN-v4-chapter-game.md)：章节叙事设计
- [docs/m3_reconciliation.md](docs/m3_reconciliation.md)：数学内核对账报告
