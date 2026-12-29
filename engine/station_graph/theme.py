# -*- coding: utf-8 -*-
"""
驿站风云 · 星野风沉浸式重构（布局级）
参考星野（MiniMax）App 的产品形态，把页面从"Streamlit 仪表盘"重构成"剧情对话游戏"：
- 顶部：月份进度 + 经营状态 chips + 开关（sticky 状态条）
- 中部：滚动剧情流 —— 旁白条 → 结算数据条 → 角色气泡 → 教练金卡
- 底部：固定毛玻璃行动面板（决策参数 + 执行按钮，CSS 定位 stForm）
- 篇章选择：星野式剧本大卡网格
- 结算：渐变大分数卡 + 拆解玻璃卡
只动表现层与 DOM 布局，业务逻辑零改动。
"""
import base64
import functools
import html
import os

AVATAR_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")

AGENT_META = {
    "courier":   {"file": "avatar_courier.png",   "tag": "上游渠道", "color": "#5ba8ff"},
    "student":   {"file": "avatar_student.png",   "tag": "需求侧",   "color": "#ff8bc2"},
    "logistics": {"file": "avatar_logistics.png", "tag": "监管方",   "color": "#4fd1a5"},
    "coach":     {"file": "avatar_coach.png",     "tag": "复盘引导", "color": "#ffb45c"},
}


@functools.lru_cache(maxsize=8)
def _b64_avatar(role: str) -> str:
    path = os.path.join(AVATAR_DIR, AGENT_META.get(role, AGENT_META["coach"])["file"])
    try:
        with open(path, "rb") as f:
            return base64.b64encode(f.read()).decode()
    except Exception:
        return ""


def _img(role, size=52):
    img = _b64_avatar(role)
    return (f'<img src="data:image/png;base64,{img}" style="width:{size}px;height:{size}px"/>'
            if img else f'<div style="width:{size}px;height:{size}px"></div>')


def avatar_img(role: str, size: int = 36, extra_style: str = "") -> str:
    """公开头像素图（私聊/群聊 UI 用），可附加 style。"""
    img = _b64_avatar(role)
    if not img:
        return ""
    return (f'<img src="data:image/png;base64,{img}" '
            f'style="width:{size}px;height:{size}px;object-fit:cover;{extra_style}"/>')


# ---------- 组件 ----------
def agent_bubble(role: str, role_name: str, text: str) -> str:
    """星野风对话气泡：圆形立绘（角色光环）+ 名字/标签 + 毛玻璃气泡（教练为暖色渐变）。"""
    meta = AGENT_META.get(role, AGENT_META["coach"])
    body = html.escape(text or "").replace("\n", "<br>")
    bubble_cls = "xy-bubble xy-bubble-coach" if role == "coach" else "xy-bubble"
    return (
        f'<div class="xy-msg xy-{role}">'
        f'<div class="xy-avatar">{_img(role, 54)}</div>'
        f'<div class="xy-body">'
        f'<div class="xy-name">{html.escape(role_name)}<span class="xy-tag">{meta["tag"]}</span></div>'
        f'<div class="{bubble_cls}">{body or "（无反馈）"}</div>'
        f'</div></div>'
    )


def hero(compact: bool = False) -> str:
    """星野首页 Hero：徽章 + 渐变标题 + 副标题 + 四角色徽章。"""
    names = {
        "courier": ("快递商 Agent", "上游 · 结算与留存"),
        "student": ("学生用户 Agent", "需求 · 满意度"),
        "logistics": ("学校后勤 Agent", "监管 · 投诉与清退"),
        "coach": ("AI 教练", "规则讲解 · 终期复盘"),
    }
    chips = "".join(
        f'<div class="xy-chip">{_img(role, 38)}'
        f'<div><div class="n">{names.get(role, ("", ""))[0]}</div>'
        f'<div class="t">{names.get(role, ("", ""))[1]}</div></div></div>'
        for role in AGENT_META
    )
    sub = ("超拟真的经营角色，超上头的校园剧情"
           if not compact else "")
    return (
        f'<div class="xy-hero{" xy-hero-compact" if compact else ""}">'
        '<div class="xy-badge">✦ 多智能体经管虚拟仿真实训 ✦</div>'
        '<h1>驿站风云</h1>'
        f'<p class="xy-sub">{sub}<br>'
        '<span class="xy-sub2">微观经济学 × 管理学 × 消费者行为学 · 多智能体仿真</span></p>'
        f'<div class="xy-cast">{chips}</div>'
        '</div>'
    )


def progress_pills(current: int, total: int, terminated: bool = False) -> str:
    """月份进度胶囊：已结算 / 当前 / 未到。"""
    pills = ""
    for p in range(1, total + 1):
        cls = "xy-pill"
        if p < current:
            cls += " done"
        elif p == current and not terminated:
            cls += " cur"
        pills += f'<div class="{cls}">第 {p} 月</div>'
    status = "经营已结束" if terminated else f"正在经营 · 第 {min(current, total)} / {total} 月"
    return (f'<div class="xy-progress">{pills}</div>'
            f'<div class="xy-progress-note">{status}</div>')


def status_chips(profit: float, sat: float, complaint: float,
                 llm_ok: bool, terminated: bool = False) -> str:
    """状态条右侧：利润 / 满意度 / 投诉 / LLM 状态徽章。"""
    tone = "xy-chip-off" if terminated else ("xy-chip-on" if llm_ok else "xy-chip-mid")
    llm_txt = "已出局" if terminated else ("豆包已连接" if llm_ok else "本地模板")
    return (
        '<div class="xy-chips">'
        f'<div class="xy-stat">💰 累计利润 <b>{profit:,.0f}</b> 元</div>'
        f'<div class="xy-stat">😊 满意度 <b>{sat:.1f}</b></div>'
        f'<div class="xy-stat">📮 累计投诉 <b>{complaint:,.0f}</b> 起</div>'
        f'<div class="xy-stat {tone}">✦ {llm_txt}</div>'
        '</div>'
    )


def scene_card(title: str, periods: str, desc: str, enabled: bool,
               role: str = "coach") -> str:
    """星野式剧本大卡（配合其下的进入按钮使用）。"""
    ring = {"courier": "#5ba8ff", "student": "#ff8bc2",
            "logistics": "#4fd1a5", "coach": "#ffb45c"}.get(role, "#8b6cff")
    lock = "" if enabled else '<div class="xy-scene-lock">敬请期待</div>'
    return (
        f'<div class="xy-scene {" xy-scene-off" if not enabled else ""}" style="--ring:{ring}">'
        f'<div class="xy-scene-art">{_img(role, 84)}</div>{lock}'
        f'<div class="xy-scene-name">{html.escape(title)}</div>'
        f'<div class="xy-scene-meta">{html.escape(periods)}</div>'
        f'<div class="xy-scene-desc">{html.escape(desc)}</div>'
        '</div>'
    )


def narrate(title: str, subtitle: str = "") -> str:
    """剧情旁白条：每期结算的分隔剧情卡。"""
    sub = f'<span class="xy-narr-sub">{html.escape(subtitle)}</span>' if subtitle else ""
    return (f'<div class="xy-narr"><span class="xy-narr-bar"></span>'
            f'<span class="xy-narr-txt">{html.escape(title)}</span>{sub}</div>')


def stat_chips_row(items: list[tuple[str, str]]) -> str:
    """结算数据条：一排迷你玻璃数据 chip。"""
    cells = "".join(f'<div class="xy-dstat"><span>{html.escape(k)}</span><b>{html.escape(v)}</b></div>'
                    for k, v in items)
    return f'<div class="xy-dstats">{cells}</div>'


def drama_alert(kind: str, text: str) -> str:
    """剧情警示卡（监管预警 / 口碑崩塌 / 约谈 / 出局）。"""
    icon = {"warn": "⚠️", "danger": "💥", "critical": "🚨", "over": "🚪"}.get(kind, "⚠️")
    return (f'<div class="xy-alert xy-alert-{kind}"><span class="xy-alert-ico">{icon}</span>'
            f'<span>{html.escape(text)}</span></div>')


def score_hero(score: float, label: str, sub: str, terminated: bool) -> str:
    """终期结算：渐变大分数卡。"""
    return (
        f'<div class="xy-score{" xy-score-out" if terminated else ""}">'
        f'<div class="xy-score-label">{html.escape(label)}</div>'
        f'<div class="xy-score-num">{score:.1f}</div>'
        f'<div class="xy-score-sub">{html.escape(sub)}</div>'
        '</div>'
    )


def section(title: str) -> str:
    """渐变章节标题条。"""
    return (f'<div class="xy-section"><span class="xy-section-bar"></span>'
            f'{html.escape(title)}</div>')


# ---------- 全局样式 ----------
_CSS = """
<style>
/* ===== 星空底色 ===== */
.stApp{
  background:
    radial-gradient(2px 2px at 12% 18%, rgba(255,255,255,.35) 50%, transparent 51%),
    radial-gradient(1.5px 1.5px at 68% 8%,  rgba(255,255,255,.28) 50%, transparent 51%),
    radial-gradient(2px 2px at 84% 32%, rgba(214,200,255,.30) 50%, transparent 51%),
    radial-gradient(1.5px 1.5px at 32% 55%, rgba(255,255,255,.22) 50%, transparent 51%),
    radial-gradient(2px 2px at 55% 74%, rgba(255,190,230,.20) 50%, transparent 51%),
    radial-gradient(1.5px 1.5px at 8% 82%,  rgba(255,255,255,.20) 50%, transparent 51%),
    radial-gradient(1200px 620px at 82% -12%, rgba(124,92,255,.30), transparent 62%),
    radial-gradient(900px 540px at -12% 34%, rgba(255,139,194,.17), transparent 62%),
    radial-gradient(760px 420px at 52% 112%, rgba(255,180,92,.10), transparent 62%),
    linear-gradient(180deg,#110d2b 0%,#181141 55%,#221253 100%) !important;
  background-attachment: fixed;
  color:#e9e6fb;
}
.stApp [data-testid="stHeader"]{ background:transparent; height:0px; }
#MainMenu, footer, [data-testid="stStatusWidget"], [data-testid="stToolbar"]{ visibility:hidden; }
[data-testid="stToolbar"]{ display:none; }

/* ===== 沉浸式舞台：无侧边栏，剧情列居中 ===== */
[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"]{ display:none !important; }
[data-testid="stAppViewContainer"] > section[data-testid="stMain"] > .stApp{ margin-left:0; }
section[data-testid="stMain"]{ padding-left:0 !important; }
[data-testid="stMainBlockContainer"]{
  max-width:1080px; margin:0 auto; padding:12px 20px 400px !important;
  font-family:"PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;
}
h1,h2,h3,h4,p,span,li,label{ font-family:"PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif; }

/* ===== Hero ===== */
.xy-hero{ text-align:center; padding:30px 10px 6px; }
.xy-hero-compact{ padding:10px 0 0; }
.xy-hero-compact h1{ font-size:34px; margin:8px 0 2px; letter-spacing:7px; }
.xy-hero-compact .xy-cast{ margin-top:8px; }
.xy-badge{
  display:inline-block; font-size:13px; letter-spacing:4px; color:#d3c8ff;
  border:1px solid rgba(167,139,250,.55); border-radius:999px; padding:5px 18px;
  background:rgba(124,92,255,.14); box-shadow:0 0 18px rgba(124,92,255,.25) inset;
}
.xy-hero h1{
  margin:14px 0 6px; font-size:52px; font-weight:900; letter-spacing:10px;
  background:linear-gradient(94deg,#a78bfa 0%,#e39bff 42%,#ffb8d9 72%,#ffd9a8 100%);
  -webkit-background-clip:text; background-clip:text; color:transparent;
  filter:drop-shadow(0 0 22px rgba(167,139,250,.45));
}
.xy-sub{ color:#cfc7f2; font-size:15px; line-height:1.9; margin:0; }
.xy-sub2{ color:#9a92c9; font-size:12px; letter-spacing:.5px; }
.xy-cast{ display:flex; gap:12px; justify-content:center; flex-wrap:wrap; margin-top:16px; }
.xy-chip{
  display:flex; align-items:center; gap:9px; padding:5px 16px 5px 6px;
  background:rgba(255,255,255,.07); border:1px solid rgba(255,255,255,.14);
  border-radius:999px; backdrop-filter:blur(10px);
}
.xy-chip img{ border-radius:50%; object-fit:cover; border:2px solid rgba(167,139,250,.7); }
.xy-chip .n{ font-size:13px; font-weight:700; color:#f0ecff; line-height:1.2; }
.xy-chip .t{ font-size:11px; color:#a49fd0; line-height:1.2; }

/* ===== 顶部状态条 ===== */
.xy-topbar{
  position:sticky; top:0; z-index:60; margin:14px -20px 16px; padding:12px 22px 14px;
  background:linear-gradient(180deg,rgba(15,11,40,.92) 70%,rgba(15,11,40,.55) 92%,transparent);
  backdrop-filter:blur(14px);
  border-bottom:1px solid rgba(139,108,255,.22);
}
.xy-progress{ display:flex; gap:8px; margin:0 0 8px; }
.xy-pill{
  flex:1; text-align:center; padding:7px 0; border-radius:999px; font-size:12.5px;
  border:1px solid rgba(255,255,255,.13); background:rgba(255,255,255,.045); color:#8f89bd;
}
.xy-pill.done{ background:rgba(139,108,255,.20); border-color:rgba(139,108,255,.45); color:#d9d0ff; }
.xy-pill.cur{
  background:linear-gradient(135deg,rgba(124,92,255,.60),rgba(255,139,194,.45));
  border-color:rgba(198,158,255,.85); color:#fff; font-weight:800;
  box-shadow:0 0 20px rgba(139,108,255,.55);
}
.xy-progress-note{ display:none; }
.xy-chips{ display:flex; gap:8px; flex-wrap:wrap; margin-top:4px; }
.xy-stat{
  font-size:12.5px; color:#cfc9f2; padding:5px 13px; border-radius:999px;
  background:rgba(255,255,255,.06); border:1px solid rgba(255,255,255,.14);
  backdrop-filter:blur(10px);
}
.xy-stat b{ color:#fff; font-weight:800; margin-left:3px; }
.xy-stat.xy-chip-on{ border-color:rgba(79,209,165,.5); color:#bfe9d9; }
.xy-stat.xy-chip-mid{ border-color:rgba(255,180,92,.5); color:#ffe1b8; }
.xy-stat.xy-chip-off{ border-color:rgba(255,107,107,.55); color:#ffc2c2; }

/* ===== 剧本卡（篇章选择） ===== */
.xy-scene{
  position:relative; text-align:center; padding:18px 12px 14px;
  background:linear-gradient(170deg,rgba(255,255,255,.09),rgba(255,255,255,.04));
  border:1px solid var(--ring); border-radius:20px; overflow:hidden;
  box-shadow:0 8px 32px rgba(0,0,0,.3);
}
.xy-scene::before{
  content:""; position:absolute; inset:0;
  background:radial-gradient(140px 90px at 50% 0%, color-mix(in srgb, var(--ring) 26%, transparent), transparent 75%);
}
.xy-scene-art img{
  width:84px !important; height:84px !important; object-fit:cover; border-radius:50%;
  border:2px solid var(--ring); box-shadow:0 0 18px color-mix(in srgb, var(--ring) 60%, transparent);
}
.xy-scene-off{ filter:grayscale(.85) brightness(.7); }
.xy-scene-lock{
  position:absolute; top:10px; right:-30px; transform:rotate(38deg);
  font-size:11px; letter-spacing:2px; padding:3px 34px; color:#fff;
  background:rgba(90,80,140,.85);
}
.xy-scene-name{ font-size:16px; font-weight:800; color:#f4f0ff; margin-top:10px; letter-spacing:1px; }
.xy-scene-meta{ font-size:12px; color:#b7aee8; margin-top:3px; }
.xy-scene-desc{ font-size:12px; color:#9a92c9; margin-top:7px; line-height:1.6; min-height:38px; }

/* ===== 剧情旁白条 ===== */
.xy-narr{ display:flex; align-items:center; gap:10px; margin:30px 0 12px; }
.xy-narr-bar{
  width:6px; height:22px; border-radius:4px; flex:0 0 6px;
  background:linear-gradient(180deg,#8b6cff,#ff8bc2);
  box-shadow:0 0 12px rgba(139,108,255,.7);
}
.xy-narr-txt{ font-size:19px; font-weight:800; color:#f2eeff; letter-spacing:2px; }
.xy-narr-sub{ font-size:12px; color:#9a92c9; font-weight:400; letter-spacing:.5px; margin-left:4px; }
.xy-section{ display:flex; align-items:center; gap:10px; margin:26px 0 12px;
  font-size:20px; font-weight:800; color:#f2eeff; letter-spacing:2px; }
.xy-section-bar{ width:6px; height:22px; border-radius:4px;
  background:linear-gradient(180deg,#8b6cff,#ff8bc2);
  box-shadow:0 0 12px rgba(139,108,255,.7); }
h2{ color:#f0ecff !important; letter-spacing:1px; }
h3{ color:#e6e0ff !important; }

/* ===== 结算数据条 ===== */
.xy-dstats{ display:flex; gap:8px; flex-wrap:wrap; margin:2px 0 6px; }
.xy-dstat{
  display:flex; flex-direction:column; gap:2px; padding:8px 14px; min-width:104px;
  background:rgba(255,255,255,.06); border:1px solid rgba(255,255,255,.13);
  border-radius:14px; backdrop-filter:blur(10px);
}
.xy-dstat span{ font-size:11px; color:#9a92c9; }
.xy-dstat b{ font-size:15px; color:#f6f2ff; font-weight:800; }

/* ===== 剧情警示卡 ===== */
.xy-alert{
  display:flex; gap:11px; align-items:flex-start; margin:12px 0; padding:13px 17px;
  border-radius:14px; font-size:14px; line-height:1.7; backdrop-filter:blur(10px);
}
.xy-alert-ico{ font-size:17px; }
.xy-alert-warn{ background:rgba(255,180,92,.12); border:1px solid rgba(255,180,92,.45); color:#ffdcae; }
.xy-alert-danger{ background:rgba(255,107,107,.12); border:1px solid rgba(255,107,107,.5); color:#ffc9c9; }
.xy-alert-critical{ background:rgba(255,60,80,.16); border:1px solid rgba(255,60,80,.6); color:#ffb3b3; }
.xy-alert-over{ background:rgba(120,60,255,.14); border:1px solid rgba(160,90,255,.55); color:#e0ccff; }

/* ===== 对话气泡 ===== */
.xy-msg{ display:flex; gap:13px; margin:16px 0; align-items:flex-start; }
.xy-avatar{
  flex:0 0 54px; width:54px; height:54px; border-radius:50%; overflow:hidden;
  border:2px solid #8b6cff; background:#1c1544; box-shadow:0 0 16px rgba(139,108,255,.5);
}
.xy-avatar img{ width:100%; height:100%; object-fit:cover; border-radius:50%; }
.xy-msg.xy-courier .xy-avatar{ border-color:#5ba8ff; box-shadow:0 0 16px rgba(91,168,255,.55); }
.xy-msg.xy-student .xy-avatar{ border-color:#ff8bc2; box-shadow:0 0 16px rgba(255,139,194,.5); }
.xy-msg.xy-logistics .xy-avatar{ border-color:#4fd1a5; box-shadow:0 0 16px rgba(79,209,165,.5); }
.xy-msg.xy-coach .xy-avatar{ border-color:#ffb45c; box-shadow:0 0 16px rgba(255,180,92,.55); }
.xy-name{ font-size:14px; font-weight:700; color:#f0ecff; margin-bottom:7px; }
.xy-tag{
  font-size:11px; font-weight:500; color:#d9d0ff; margin-left:8px; padding:1px 9px;
  border-radius:999px; background:rgba(139,108,255,.18); border:1px solid rgba(139,108,255,.4);
}
.xy-msg.xy-courier .xy-tag{ background:rgba(91,168,255,.16); border-color:rgba(91,168,255,.45); color:#bfe0ff; }
.xy-msg.xy-student .xy-tag{ background:rgba(255,139,194,.15); border-color:rgba(255,139,194,.45); color:#ffd3e8; }
.xy-msg.xy-logistics .xy-tag{ background:rgba(79,209,165,.15); border-color:rgba(79,209,165,.45); color:#c4f2e0; }
.xy-msg.xy-coach .xy-tag{ background:rgba(255,180,92,.15); border-color:rgba(255,180,92,.45); color:#ffe1b8; }
.xy-bubble{
  background:rgba(255,255,255,.07); border:1px solid rgba(255,255,255,.13);
  border-radius:4px 18px 18px 18px; padding:12px 17px; line-height:1.75;
  color:#e8e4fb; max-width:880px; backdrop-filter:blur(12px);
  box-shadow:0 4px 22px rgba(0,0,0,.20); font-size:14.5px;
}
.xy-bubble-coach{
  background:linear-gradient(135deg,rgba(255,180,92,.13),rgba(255,139,194,.07));
  border-color:rgba(255,180,92,.38);
}
[data-testid="stAudio"]{
  max-width:300px; margin:-4px 0 6px 67px;
  background:rgba(29,23,71,.55); border:1px solid rgba(139,108,255,.22);
  border-radius:14px; padding:4px 10px;
}
[data-testid="stAudio"] audio{ filter:hue-rotate(180deg) saturate(.8) brightness(1.1); width:100%; }

/* ===== 底部固定行动面板 ===== */
[data-testid="stForm"]{
  position:fixed; left:50%; transform:translateX(-50%); bottom:12px; z-index:80;
  width:min(1040px, calc(100vw - 28px));
  height:auto !important; max-height:calc(100vh - 60px); overflow-y:auto;
  background:linear-gradient(160deg,rgba(30,22,72,.88),rgba(18,13,52,.92));
  border:1px solid rgba(139,108,255,.4); border-radius:24px;
  padding:14px 20px 14px !important;
  backdrop-filter:blur(18px);
  box-shadow:0 18px 60px rgba(0,0,0,.55), 0 0 34px rgba(124,92,255,.18);
}
[data-testid="stForm"] > form, [data-testid="stForm"] div[data-testid="stVerticalBlockBorderWrapper"]{
  height:max-content !important; background:transparent !important; border:none !important;
  box-shadow:none !important; padding:0 !important;
}
[data-testid="stForm"] [data-testid="stFormSubmitButton"]{ margin-top:2px; }
.xy-form-title{
  font-size:13px; font-weight:700; letter-spacing:2px; color:#b7aee8; margin-bottom:8px;
}
.xy-form-title b{ color:#e6ddff; }

/* ===== 毛玻璃容器 ===== */
[data-testid="stExpander"]{
  background:rgba(255,255,255,.05); border:1px solid rgba(255,255,255,.13);
  border-radius:16px; backdrop-filter:blur(12px); overflow:hidden;
}
[data-testid="stExpander"] details{ border:none !important; background:transparent !important; }
[data-testid="stExpander"] summary{ color:#e2dcff !important; font-weight:600; letter-spacing:.5px; }
[data-testid="stVerticalBlockBorderWrapper"]{
  background:linear-gradient(135deg,rgba(255,180,92,.10),rgba(255,139,194,.06));
  border:1px solid rgba(255,180,92,.35) !important; border-radius:18px;
  backdrop-filter:blur(12px); padding:6px 4px;
}

/* ===== 指标卡 / 结算 ===== */
[data-testid="stMetric"]{
  background:rgba(255,255,255,.055); border:1px solid rgba(255,255,255,.13);
  border-radius:16px; padding:14px 16px; backdrop-filter:blur(12px);
  box-shadow:0 4px 20px rgba(0,0,0,.16);
}
[data-testid="stMetricValue"]{ color:#f6f3ff !important; font-weight:800 !important; }
[data-testid="stMetricLabel"]{ color:#a89fce !important; font-size:12.5px !important; }
.xy-score{ text-align:center; padding:30px 20px 26px; margin:14px 0 18px;
  background:linear-gradient(160deg,rgba(124,92,255,.22),rgba(255,139,194,.10));
  border:1px solid rgba(167,139,250,.5); border-radius:26px;
  box-shadow:0 14px 50px rgba(0,0,0,.35), 0 0 40px rgba(124,92,255,.22);
}
.xy-score-label{ font-size:14px; letter-spacing:5px; color:#cfc4f7; }
.xy-score-num{
  font-size:76px; font-weight:900; line-height:1.15; margin:6px 0 4px;
  background:linear-gradient(94deg,#a78bfa,#e39bff 45%,#ffd9a8);
  -webkit-background-clip:text; background-clip:text; color:transparent;
  filter:drop-shadow(0 0 26px rgba(167,139,250,.5));
}
.xy-score-out .xy-score-num{
  background:linear-gradient(94deg,#ff6b6b,#ffb3b3);
  -webkit-background-clip:text; background-clip:text;
}
.xy-score-sub{ font-size:13px; color:#9a92c9; letter-spacing:1px; }

/* ===== 按钮 ===== */
.stButton > button{
  border-radius:14px; border:1px solid rgba(139,108,255,.5);
  background:rgba(139,108,255,.13); color:#e9e3ff; font-weight:600;
  transition:all .18s ease;
}
.stButton > button:hover{
  background:rgba(139,108,255,.26); border-color:#9f85ff; color:#fff;
  box-shadow:0 0 18px rgba(139,108,255,.4);
}
.stButton > button[kind="primary"], [data-testid="stFormSubmitButton"] button{
  background:linear-gradient(135deg,#7c5cff 0%,#c05cff 55%,#ff8bc2 100%) !important;
  border:none !important; color:#fff !important; font-weight:800 !important;
  box-shadow:0 6px 26px rgba(124,92,255,.5); letter-spacing:1px;
}
.stButton > button[kind="primary"]:hover, [data-testid="stFormSubmitButton"] button:hover{
  filter:brightness(1.12) !important; box-shadow:0 8px 34px rgba(192,92,255,.65);
}
.stButton > button[kind="secondary"]{
  background:rgba(255,255,255,.05); border-color:rgba(255,255,255,.18); color:#d9d4f5;
}

/* ===== 输入控件 ===== */
[data-testid="stSelectbox"] div[data-baseweb="select"] > div,
[data-testid="stNumberInput"] input, [data-testid="stTextInput"] input{
  background:rgba(255,255,255,.07) !important; border:1px solid rgba(255,255,255,.16) !important;
  border-radius:12px !important; color:#ece8ff !important;
}
[data-testid="stSelectbox"] div[data-baseweb="select"] > div:hover{
  border-color:rgba(139,108,255,.6) !important;
}
[data-testid="stSlider"] [role="slider"]{
  background:linear-gradient(135deg,#8b6cff,#ff8bc2) !important;
  border:2px solid rgba(255,255,255,.9) !important;
  box-shadow:0 0 12px rgba(139,108,255,.75) !important;
}
[data-testid="stWidgetLabel"] p{ color:#cfc9f2 !important; }

/* ===== 提示条 / 分割线 / 表格 / 代码 ===== */
[data-testid="stAlert"]{
  border-radius:14px; border:1px solid rgba(255,255,255,.14);
  backdrop-filter:blur(10px); background:rgba(255,255,255,.06);
}
[data-testid="stAlert"] p{ color:#e6e2fb; }
hr{ border:none !important; height:1px !important;
  background:linear-gradient(90deg,transparent,rgba(139,108,255,.55),transparent) !important; }
table{ border-collapse:collapse; }
th{ color:#d9d0ff !important; background:rgba(139,108,255,.16); }
td{ color:#dcd7f5; border-color:rgba(255,255,255,.12) !important; }
[data-testid="stCodeBlock"], .stCode pre{ background:rgba(10,8,30,.55) !important; border-radius:12px; }

/* ===== 滚动条 ===== */
::-webkit-scrollbar{ width:10px; height:10px; }
::-webkit-scrollbar-thumb{ background:rgba(139,108,255,.35); border-radius:8px; }
::-webkit-scrollbar-thumb:hover{ background:rgba(139,108,255,.55); }
::-webkit-scrollbar-track{ background:transparent; }

/* ================================================================
   星野动效 · keyframes 与官网 xingyeai.com 逐字一致（float 系 7s /
   bounce 系 3s / hover 金色光晕），映射规则也按官网层级：
   大立绘卡=3s bounce，聊天气泡=7s float，按钮/进度=呼吸光
   ================================================================ */
@keyframes float{20%{transform:translate(-4px)}40%{transform:translate(0)}60%{transform:translate(4px)}80%{transform:translateY(4px)}to{transform:translate(0)}}
@keyframes float-2{20%{transform:translate(-4px)}40%{transform:translate(0)}60%{transform:translate(-4px)}80%{transform:translateY(-4px)}to{transform:translate(0)}}
@keyframes float-3{20%{transform:translateY(4px)}40%{transform:translateY(0)}60%{transform:translateY(-4px)}80%{transform:translate(-4px)}to{transform:translate(0)}}
@keyframes bounce-down{25%{transform:translateY(-10px)}50%,to{transform:translateY(0)}75%{transform:translateY(10px)}}
@keyframes bounce-up{25%{transform:translateY(10px)}50%,to{transform:translateY(0)}75%{transform:translateY(-10px)}}
@keyframes xy-in{from{opacity:0;transform:translateY(12px)}to{opacity:1;transform:translateY(0)}}
@keyframes xy-shine{0%,100%{background-position:0% 50%}50%{background-position:100% 50%}}
@keyframes xy-breathe{0%,100%{box-shadow:0 6px 26px rgba(124,92,255,.5)}50%{box-shadow:0 6px 42px rgba(192,92,255,.9)}}
@keyframes xy-pill-glow{0%,100%{box-shadow:0 0 20px rgba(139,108,255,.55)}50%{box-shadow:0 0 34px rgba(255,139,194,.8)}}
@keyframes xy-bar-glow{0%,100%{box-shadow:0 0 12px rgba(139,108,255,.7)}50%{box-shadow:0 0 24px rgba(255,139,194,.95)}}
@keyframes xy-twinkle{0%,100%{opacity:.8}50%{opacity:.3}}
@keyframes xy-orb{0%,100%{transform:translate(0,0) scale(1)}50%{transform:translate(-90px,60px) scale(1.15)}}

/* 内容抬到星空动画层之上（动画层 z-0 不挡点击） */
[data-testid="stAppViewContainer"], section[data-testid="stMain"],
[data-testid="stMainBlockContainer"]{ position:relative; z-index:1; }

/* —— 漂浮（官网 float 系，7s ease-in-out infinite） —— */
.xy-badge{ animation:float-3 7s ease-in-out infinite; }
.xy-msg.xy-courier .xy-bubble{ animation:float 7s ease-in-out infinite; }
.xy-msg.xy-student .xy-bubble{ animation:float-2 7s ease-in-out infinite; }
.xy-msg.xy-logistics .xy-bubble{ animation:float-3 7s ease-in-out infinite; }
.xy-msg.xy-coach .xy-bubble{ animation:float 7s ease-in-out infinite; }
.xy-alert{ animation:float-2 7s ease-in-out infinite; }
.xy-cast .xy-chip:nth-child(4n+1){ animation:float 7s ease-in-out infinite; }
.xy-cast .xy-chip:nth-child(4n+2){ animation:float-2 7s ease-in-out infinite; }
.xy-cast .xy-chip:nth-child(4n+3){ animation:float-3 7s ease-in-out infinite; }
.xy-cast .xy-chip:nth-child(4n+0){ animation:float-2 7s ease-in-out infinite; }

/* —— 弹跳（官网 bounce 系，3s linear infinite）：剧本大卡立绘 —— */
.xy-scene:not(.xy-scene-off) .xy-scene-art img{ animation:bounce-up 3s linear infinite; }

/* —— 入场：新剧情元素淡入上浮 —— */
.xy-msg{ animation:xy-in .38s ease-out both; }
.xy-narr, .xy-dstats, .xy-score{ animation:xy-in .38s ease-out both; }
.xy-alert{ animation:float-2 7s ease-in-out infinite, xy-in .38s ease-out both; }

/* —— 标题流光 / 进度呼吸 / 旁白呼吸 —— */
.xy-hero h1{ background-size:220% auto; animation:xy-shine 6s ease-in-out infinite; }
.xy-pill.cur{ animation:xy-pill-glow 2.6s ease-in-out infinite; }
.xy-narr-bar, .xy-section-bar{ animation:xy-bar-glow 2.6s ease-in-out infinite; }

/* —— 主按钮呼吸光 —— */
.stButton > button[kind="primary"], [data-testid="stFormSubmitButton"] button{
  background-size:200% auto !important;
  animation:xy-breathe 2.8s ease-in-out infinite;
}

/* —— hover 金色光晕（官网 .ugc-btn:hover 原样） —— */
.xy-scene{ transition:transform .2s ease-in-out, box-shadow .2s ease-in-out, border-color .2s ease-in-out; }
.xy-scene:hover{
  transform:translateY(-6px); border-color:rgba(255,217,128,.6);
  box-shadow:4px 4px 20px rgba(255,217,128,.2), 0 14px 44px rgba(0,0,0,.4);
}
.xy-chip{ transition:box-shadow .2s ease-in-out, border-color .2s ease-in-out; }
.xy-chip:hover{ border-color:rgba(255,217,128,.55); box-shadow:4px 4px 20px rgba(255,217,128,.2); }

/* —— 加载指示：星野金色 spinner —— */
[data-testid="stSpinner"]{ color:#ffd980 !important; }
[data-testid="stSpinner"] svg{ filter:drop-shadow(0 0 8px rgba(255,217,128,.85)); }

/* —— 星空微动：闪烁星层 + 漂移星云层（fixed z-0，pointer-events:none） —— */
.stApp::before{
  content:""; position:fixed; inset:0; z-index:0; pointer-events:none;
  background-image:
    radial-gradient(1.5px 1.5px at 22% 30%, rgba(255,255,255,.9) 50%, transparent 51%),
    radial-gradient(1.5px 1.5px at 74% 60%, rgba(214,200,255,.85) 50%, transparent 51%),
    radial-gradient(2px 2px at 46% 12%, rgba(255,190,230,.8) 50%, transparent 51%),
    radial-gradient(1.5px 1.5px at 88% 82%, rgba(255,255,255,.8) 50%, transparent 51%),
    radial-gradient(1.5px 1.5px at 12% 66%, rgba(190,220,255,.8) 50%, transparent 51%);
  animation:xy-twinkle 4s ease-in-out infinite;
}
.stApp::after{
  content:""; position:fixed; inset:-10%; z-index:0; pointer-events:none;
  background:
    radial-gradient(560px 420px at 18% 78%, rgba(124,92,255,.16), transparent 65%),
    radial-gradient(520px 380px at 82% 22%, rgba(255,139,194,.13), transparent 65%);
  animation:xy-orb 22s ease-in-out infinite;
}

@media (prefers-reduced-motion: reduce){
  *, *::before, *::after{ animation:none !important; transition:none !important; }
}
</style>
"""

# ================================================================
# 私聊 / 群聊 · PiBot(GrokBot) UI 1:1 映射
# 哲学：Agent 回复是开放阅读面（无气泡容器），只有用户消息和 composer 有容器
# 仅聊天模式注入（apply_chat_css），避免影响剧情模式的表单/按钮
# ================================================================
_CHAT_CSS = """
<style>
:root{
  --xy-surface-1:rgba(255,255,255,.055);
  --xy-surface-raised:rgba(255,255,255,.08);
  --xy-border-subtle:rgba(255,255,255,.10);
  --xy-border-default:rgba(255,255,255,.16);
  --xy-ink:#ecebff; --xy-ink-muted:#9a92c9; --xy-ink-subtle:#76709f;
  --xy-primary:#8b6cff; --xy-primary-soft:rgba(139,108,255,.16);
}

/* ===== 左侧会话栏（聊天模式恢复侧栏，PiBot sidebar 样式） ===== */
[data-testid="stSidebar"]{
  display:flex !important; width:300px; min-width:300px;
  background:rgba(15,11,40,.82) !important;
  border-right:1px solid var(--xy-border-subtle) !important;
  backdrop-filter:blur(18px);
}
[data-testid="stSidebar"] .xy-sb-title{ font-size:15px; font-weight:700; color:var(--xy-ink);
  letter-spacing:1px; padding:6px 2px 0; }
[data-testid="stSidebar"] [data-testid="stButton"] > button{
  display:flex; width:100%; min-height:44px; align-items:center; text-align:left;
  background:transparent !important; border:1px solid transparent !important; border-radius:12px;
  padding:6px 10px; color:var(--xy-ink) !important; font-weight:600; font-size:.9rem;
  box-shadow:none !important; background-image:none !important; letter-spacing:.2px;
  transition:background-color .15s cubic-bezier(.23,1,.32,1), transform .12s ease-out;
}
[data-testid="stSidebar"] [data-testid="stButton"] > button:hover{ background:var(--xy-primary-soft) !important; }
[data-testid="stSidebar"] [data-testid="stButton"] > button:active{ transform:scale(.985); }
[data-testid="stSidebar"] [data-testid="stButton"] > button[kind="primary"]{
  background:var(--xy-primary-soft) !important;
  border:1px solid rgba(139,108,255,.35) !important; color:#d9d0ff !important;
}
.xy-sb-av{ text-align:center; padding-top:2px; }
.xy-sb-av img{ width:44px; height:44px; border-radius:999px; object-fit:cover;
  border:1.5px solid rgba(255,255,255,.22); }
.xy-crow-prev{ display:flex; align-items:center; justify-content:space-between; gap:8px;
  font-size:.72rem; color:var(--xy-ink-muted); margin:-9px 2px 8px 2px; line-height:1.3; }
.xy-crow-prev .xy-crow-t{ min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.xy-crow-dot{ color:var(--xy-primary); margin-right:4px; }
.xy-crow-time{ flex:none; font-size:.66rem; color:var(--xy-ink-subtle); font-variant-numeric:tabular-nums; }

/* ===== 主聊天区 ===== */
[data-testid="stMainBlockContainer"]{ max-width:960px !important; padding:12px 24px 130px !important; }
.xy-chead{
  display:flex; align-items:center; justify-content:space-between; gap:10px;
  margin:0 0 10px;
}
.xy-chead .l{ display:flex; align-items:center; gap:10px; min-height:48px;
  padding:6px 16px 6px 8px; border-radius:999px;
  background:var(--xy-surface-raised); border:1px solid var(--xy-border-default);
  box-shadow:0 4px 18px rgba(0,0,0,.25); }
.xy-chead .t{ font-size:.95rem; font-weight:600; color:var(--xy-ink); line-height:1.3; }
.xy-chead .d{ font-size:.72rem; color:var(--xy-ink-muted); line-height:1.3; }
.xy-gavatar{ position:relative; flex:none; width:38px; height:38px; border-radius:999px;
  border:1px solid var(--xy-border-default); background:rgba(20,15,50,.6); overflow:hidden; }
.xy-gavatar img{ position:absolute; object-fit:cover; border-radius:999px; }
.xy-chead button{ min-height:34px; padding:2px 14px; border-radius:999px; font-size:.8rem; }

/* —— 时间分隔线 —— */
.xy-ctime{ text-align:center; font-size:.72rem; font-weight:500; color:var(--xy-ink-subtle);
  padding:12px 0 2px; user-select:none; letter-spacing:.3px; }

/* —— Agent 消息：深色卡（图3 助手气泡） —— */
.xy-cmsg{ margin:12px 0 6px; min-width:0; }
.xy-cmsg .xy-cname{ display:flex; align-items:center; gap:6px;
  font-size:.72rem; font-weight:600; color:var(--xy-ink-muted); padding:0 4px 5px; }
.xy-cmsg .xy-cname img{ width:18px; height:18px; border-radius:999px; object-fit:cover; }
.xy-cmsg .xy-ccard{
  background:var(--xy-surface-1); border:1px solid var(--xy-border-subtle);
  border-radius:16px; padding:13px 18px; line-height:1.65; color:var(--xy-ink);
  font-size:.9375rem; white-space:pre-wrap; overflow-wrap:anywhere;
}
.xy-cmsg .xy-ccard.xy-typing::after{ content:"▍"; color:var(--xy-primary);
  animation:xy-twinkle 1s ease-in-out infinite; }

/* —— 用户消息：右对齐小药丸（图3 用户气泡） —— */
.xy-cme{ display:flex; flex-direction:column; align-items:flex-end; margin:12px 0 6px; }
.xy-cme .xy-cbubble{
  max-width:min(520px,80%); padding:9px 16px; border-radius:20px;
  background:var(--xy-surface-raised); border:1px solid var(--xy-border-default);
  color:var(--xy-ink); font-size:.9375rem; line-height:1.6;
  white-space:pre-wrap; overflow-wrap:anywhere;
}

/* —— Composer（图3 底部药丸输入条） —— */
[data-testid="stBottom"]{
  position:fixed; left:50%; transform:translateX(-50%); bottom:14px; z-index:80;
  width:min(920px, calc(100vw - 340px));
  background:transparent; border:none; box-shadow:none; padding:0 !important;
}
[data-testid="stBottom"] > div{ max-width:none; background:transparent; }
[data-testid="stBottomBlockContainer"]{ background:transparent; }
[data-testid="stChatInput"] > div, [data-testid="stChatInput"]{
  background:transparent !important; border:none !important; box-shadow:none !important;
}
[data-testid="stChatInput"] textarea{
  background:var(--xy-surface-1) !important; color:var(--xy-ink) !important;
  border:1px solid var(--xy-border-default) !important; border-radius:22px !important;
  min-height:46px !important; padding:12px 18px !important; font-size:.9375rem !important;
  box-shadow:0 4px 18px rgba(0,0,0,.25);
  transition:border-color .15s ease-out, box-shadow .15s ease-out;
}
[data-testid="stChatInput"] textarea::placeholder{ color:var(--xy-ink-muted) !important; }
[data-testid="stChatInput"]:focus-within textarea{
  border-color:var(--xy-primary) !important;
  box-shadow:0 0 0 2px var(--xy-primary-soft), 0 4px 18px rgba(0,0,0,.25) !important;
}
[data-testid="stChatInput"] button{
  background:var(--xy-primary) !important; border:none !important;
  border-radius:999px !important; color:#fff !important; width:40px; height:40px; min-height:40px;
  margin-left:8px;
  box-shadow:0 4px 14px rgba(139,108,255,.4); transition:transform .12s ease-out;
}
[data-testid="stChatInput"] button:hover{ filter:brightness(1.12); transform:scale(1.04); }
[data-testid="stChatInput"] button:active{ transform:scale(.96); }

/* —— @chips：主区唯一 border 容器 → quiet pill —— */
section[data-testid="stMain"] [data-testid="stVerticalBlockBorderWrapper"]{
  background:transparent !important; border:none !important; box-shadow:none !important;
  padding:2px 0 !important; height:auto !important;
}
section[data-testid="stMain"] [data-testid="stVerticalBlockBorderWrapper"] [data-testid="stButton"] > button{
  min-height:30px; padding:2px 12px; border-radius:999px; font-size:.75rem; font-weight:500;
  background:transparent !important; border:1px solid var(--xy-border-default) !important;
  color:var(--xy-ink-muted) !important;
  box-shadow:none !important; letter-spacing:.2px; animation:none !important; background-image:none !important;
}
section[data-testid="stMain"] [data-testid="stVerticalBlockBorderWrapper"] [data-testid="stButton"] > button:hover{
  background:var(--xy-surface-1) !important; color:var(--xy-ink) !important;
}
section[data-testid="stMain"] [data-testid="stVerticalBlockBorderWrapper"] [data-testid="stButton"] > button[kind="primary"]{
  background:var(--xy-primary-soft) !important; border-color:rgba(139,108,255,.45) !important;
  color:#d9d0ff !important;
}
</style>
"""


def apply_theme() -> None:
    """注入全局主题样式（需在页面渲染前调用）。"""
    import streamlit as st
    st.markdown(_CSS, unsafe_allow_html=True)


def apply_chat_css() -> None:
    """注入聊天模式专属样式（PiBot GrokBot UI 映射；仅聊天模式调用）。"""
    import streamlit as st
    st.markdown(_CHAT_CSS, unsafe_allow_html=True)
