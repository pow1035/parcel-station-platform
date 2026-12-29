/* 篇章总览 · 四阶段成长旅程条 & 结业战报卡（零构建原生 ES Module） */
import { initRainAmbiance, setMood } from "/stages-fx.js?v=20261229d";

const STAGE_META = [
  { key: "stage1", num: "01", short: "选址开店", title: "创业投资选址", href: "/stage1/", ring: "#f5b96b" },
  { key: "stage2", num: "02", short: "月度经营", title: "月度运营仿真", href: "/play/", ring: "#ffb494" },
  { key: "stage3", num: "03", short: "服务竞争", title: "服务与竞争优化", href: "/stage3/", ring: "#ff8bc2" },
  { key: "stage4", num: "04", short: "长期战略", title: "长期战略评估", href: "/stage4/", ring: "#4fd1a5" },
];

let JOURNEY = null;

function esc(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function statusLabel(st) {
  if (st === "done") return "已通关";
  if (st === "in_progress") return "进行中";
  return "待开启";
}

function stationRank(done) {
  if (done >= 4) return "雨夜金冠掌柜";
  if (done === 3) return "资深驿站领航员";
  if (done === 2) return "进阶经营站长";
  if (done === 1) return "启航新锐站长";
  return "见习驿站掌柜";
}

function renderJourneyBar(data) {
  const host = document.getElementById("journey-bar");
  if (!host) return;
  const done = Number(data.completed_count || 0);
  const total = Number(data.total_stages || 4);
  const pct = Math.round((done / total) * 100);
  const stages = data.stages || {};

  if (done >= 2) setMood("warm");
  else setMood("calm");

  const nodesHtml = STAGE_META.map((m) => {
    const info = stages[m.key] || { status: "todo", highlight: "尚未开始" };
    const st = info.status || "todo";
    return '<a class="journey-node is-' + esc(st) + '" href="' + m.href + '" style="--node-ring:' + m.ring + '">'
      + '<div class="journey-node-top">'
      + '<span class="journey-badge">' + m.num + '</span>'
      + '<span class="journey-state">' + statusLabel(st) + '</span>'
      + '</div>'
      + '<div class="journey-node-name">' + esc(m.short) + '</div>'
      + '<div class="journey-node-hl">' + esc(info.highlight || "待开启") + '</div>'
      + '</a>';
  }).join("");

  const userHint = data.authenticated && data.user
    ? esc(data.user.name) + " · 已点亮 " + done + " / " + total + " 枚经营徽章"
    : "登录后自动同步 4 个阶段的真实经营进度与结业战报";

  host.innerHTML = ''
    + '<div class="journey-head">'
    + '  <div>'
    + '    <div class="journey-kicker">Station Growth Journey</div>'
    + '    <div class="journey-title">驿站成长旅程 · ' + esc(stationRank(done)) + '</div>'
    + '    <div class="journey-sub">' + userHint + '</div>'
    + '  </div>'
    + '  <div class="journey-actions">'
    + '    <div class="journey-meter"><span>总进度</span><strong>' + done + ' / ' + total + '</strong></div>'
    + '    <button type="button" class="journey-report-btn" id="btn-open-report">生成结业战报卡</button>'
    + '  </div>'
    + '</div>'
    + '<div class="journey-rail"><div class="journey-rail-fill" style="width:' + Math.max(6, pct) + '%"></div></div>'
    + '<div class="journey-nodes">' + nodesHtml + '</div>';

  const openBtn = document.getElementById("btn-open-report");
  if (openBtn) openBtn.addEventListener("click", openReportModal);
}

function openReportModal() {
  const modal = document.getElementById("report-modal");
  if (!modal || !JOURNEY) return;
  const done = Number(JOURNEY.completed_count || 0);
  const user = JOURNEY.user || { name: "雨夜驿站体验者", email: "未登录访客" };
  const stages = JOURNEY.stages || {};
  const today = new Date().toLocaleDateString("zh-CN", { year: "numeric", month: "2-digit", day: "2-digit" });

  const tiles = STAGE_META.map((m) => {
    const info = stages[m.key] || { status: "todo", highlight: "待开启", detail: {} };
    const st = info.status || "todo";
    let sub = "点击对应篇章即可开始推演";
    if (m.key === "stage1" && info.detail && info.detail.point_name) {
      sub = "选定：" + info.detail.point_name;
    } else if (m.key === "stage2" && info.detail && info.detail.months) {
      sub = "已完成 " + info.detail.months + " 期" + (info.detail.satisfaction ? " · 满意度 " + Number(info.detail.satisfaction).toFixed(1) : "");
    } else if (m.key === "stage3" && info.detail && info.detail.grade) {
      sub = "综合评级 " + info.detail.grade + " 档" + (info.detail.r2_satisfaction ? " · 期末满意度 " + info.detail.r2_satisfaction : "");
    } else if (m.key === "stage4" && info.detail && info.detail.scenario) {
      const w = info.detail.weights || {};
      const mix = Object.entries(w).map(([k, v]) => k + v + "%").join(" / ");
      sub = info.detail.scenario + "情景" + (mix ? " · " + mix : "");
    }
    return '<div class="report-tile is-' + esc(st) + '" style="--tile-ring:' + m.ring + '">'
      + '<div class="report-tile-top"><span>' + m.num + ' · ' + esc(m.title) + '</span><span class="report-tile-st">' + statusLabel(st) + '</span></div>'
      + '<div class="report-tile-main">' + esc(info.highlight || "尚未开始") + '</div>'
      + '<div class="report-tile-sub">' + esc(sub) + '</div>'
      + '</div>';
  }).join("");

  modal.innerHTML = ''
    + '<div class="report-backdrop" data-close-report></div>'
    + '<div class="report-dialog" role="dialog" aria-modal="true" aria-label="雨夜驿站经营结业战报卡">'
    + '  <div class="report-card">'
    + '    <div class="report-card-head">'
    + '      <div>'
    + '        <div class="report-kicker">Rainy Night Station · Completion Dossier</div>'
    + '        <h2>雨夜驿站 · 四阶段经营结业战报卡</h2>'
    + '        <p class="report-owner">站长：<strong>' + esc(user.name) + '</strong> · ' + esc(user.email) + ' · 生成日期 ' + esc(today) + '</p>'
    + '      </div>'
    + '      <div class="report-seal">'
    + '        <div class="report-seal-num">' + done + '/4</div>'
    + '        <div class="report-seal-sub">' + esc(stationRank(done)) + '</div>'
    + '      </div>'
    + '    </div>'
    + '    <div class="report-grid">' + tiles + '</div>'
    + '    <div class="report-foot-note">涵盖创业投资选址、7 期月度经营、服务与竞争博弈、3 年长期战略全周期经营档案</div>'
    + '  </div>'
    + '  <div class="report-modal-actions">'
    + '    <button type="button" class="report-btn-primary" id="btn-export-png">导出 PNG 战报图</button>'
    + '    <button type="button" class="report-btn-ghost" data-close-report>关闭</button>'
    + '  </div>'
    + '</div>';

  modal.hidden = false;
  modal.querySelectorAll("[data-close-report]").forEach((el) => {
    el.addEventListener("click", () => { modal.hidden = true; });
  });
  const expBtn = document.getElementById("btn-export-png");
  if (expBtn) expBtn.addEventListener("click", exportReportPng);
}

function drawRoundedRect(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

function exportReportPng() {
  if (!JOURNEY) return;
  const W = 1200, H = 760;
  const canvas = document.createElement("canvas");
  canvas.width = W;
  canvas.height = H;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;

  // 背景：雨夜深蓝黑渐变 + 琥珀暖光
  const bg = ctx.createLinearGradient(0, 0, W, H);
  bg.addColorStop(0, "#0b1118");
  bg.addColorStop(0.55, "#101924");
  bg.addColorStop(1, "#0b1016");
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, W, H);

  const glow1 = ctx.createRadialGradient(180, 90, 20, 180, 90, 460);
  glow1.addColorStop(0, "rgba(245, 185, 107, 0.22)");
  glow1.addColorStop(1, "rgba(245, 185, 107, 0)");
  ctx.fillStyle = glow1;
  ctx.fillRect(0, 0, W, H);

  const glow2 = ctx.createRadialGradient(1040, 620, 20, 1040, 620, 420);
  glow2.addColorStop(0, "rgba(79, 209, 165, 0.16)");
  glow2.addColorStop(1, "rgba(79, 209, 165, 0)");
  ctx.fillStyle = glow2;
  ctx.fillRect(0, 0, W, H);

  // 细雨装饰线
  ctx.strokeStyle = "rgba(180, 210, 236, 0.08)";
  ctx.lineWidth = 1;
  for (let i = 0; i < 42; i++) {
    const rx = (i * 37) % W;
    const ry = (i * 83) % H;
    ctx.beginPath();
    ctx.moveTo(rx, ry);
    ctx.lineTo(rx - 8, ry + 26);
    ctx.stroke();
  }

  // 外边框
  drawRoundedRect(ctx, 32, 32, W - 64, H - 64, 22);
  ctx.strokeStyle = "rgba(245, 185, 107, 0.28)";
  ctx.lineWidth = 1.5;
  ctx.stroke();

  const done = Number(JOURNEY.completed_count || 0);
  const user = JOURNEY.user || { name: "雨夜驿站体验者", email: "未登录访客" };
  const stages = JOURNEY.stages || {};
  const today = new Date().toLocaleDateString("zh-CN", { year: "numeric", month: "2-digit", day: "2-digit" });

  // 顶部标题
  ctx.fillStyle = "#f5b96b";
  ctx.font = "600 15px sans-serif";
  ctx.fillText("RAINY NIGHT STATION · COMPLETION DOSSIER", 72, 92);

  ctx.fillStyle = "#f3f8f9";
  ctx.font = "700 36px sans-serif";
  ctx.fillText("雨夜驿站 · 四阶段经营结业战报卡", 72, 142);

  ctx.fillStyle = "#9fb0bd";
  ctx.font = "400 17px sans-serif";
  ctx.fillText("站长：" + user.name + "   ·   " + user.email + "   ·   " + today, 72, 178);

  // 右上角印章
  ctx.save();
  ctx.translate(1038, 128);
  ctx.rotate(-0.14);
  ctx.beginPath();
  ctx.arc(0, 0, 62, 0, Math.PI * 2);
  ctx.fillStyle = "rgba(245, 185, 107, 0.12)";
  ctx.fill();
  ctx.strokeStyle = "#f5b96b";
  ctx.lineWidth = 3;
  ctx.stroke();
  ctx.beginPath();
  ctx.arc(0, 0, 54, 0, Math.PI * 2);
  ctx.lineWidth = 1.2;
  ctx.stroke();
  ctx.fillStyle = "#f5b96b";
  ctx.textAlign = "center";
  ctx.font = "800 30px sans-serif";
  ctx.fillText(done + " / 4", 0, 4);
  ctx.font = "600 13px sans-serif";
  ctx.fillText(stationRank(done), 0, 26);
  ctx.restore();

  // 2x2 阶段卡片
  const cardW = 512, cardH = 196, gapX = 32, gapY = 26, startX = 72, startY = 224;
  STAGE_META.forEach((m, idx) => {
    const col = idx % 2;
    const row = Math.floor(idx / 2);
    const x = startX + col * (cardW + gapX);
    const y = startY + row * (cardH + gapY);
    const info = stages[m.key] || { status: "todo", highlight: "待开启" };

    drawRoundedRect(ctx, x, y, cardW, cardH, 16);
    ctx.fillStyle = "rgba(18, 26, 36, 0.9)";
    ctx.fill();
    ctx.strokeStyle = info.status === "done" ? m.ring : "rgba(255,255,255,0.12)";
    ctx.lineWidth = info.status === "done" ? 2 : 1;
    ctx.stroke();

    // 顶部细色条
    ctx.fillStyle = m.ring;
    drawRoundedRect(ctx, x + 22, y + 22, 34, 4, 2);
    ctx.fill();

    ctx.fillStyle = "#c8d6df";
    ctx.font = "600 16px sans-serif";
    ctx.fillText(m.num + " · " + m.title, x + 22, y + 54);

    ctx.fillStyle = info.status === "done" ? m.ring : "#8fa2b0";
    ctx.font = "600 14px sans-serif";
    ctx.textAlign = "right";
    ctx.fillText(statusLabel(info.status), x + cardW - 22, y + 54);
    ctx.textAlign = "left";

    ctx.fillStyle = "#f3f8f9";
    ctx.font = "700 24px sans-serif";
    ctx.fillText(String(info.highlight || "尚未开始").slice(0, 24), x + 22, y + 106);

    ctx.fillStyle = "#8fa2b0";
    ctx.font = "400 14px sans-serif";
    const sub = info.status === "done" ? "已完成该阶段核心推演与评审归档" : (info.status === "in_progress" ? "已保存阶段推演进度，可随时继续完善" : "尚未进入该阶段");
    ctx.fillText(sub, x + 22, y + 148);
  });

  // 底部说明
  ctx.fillStyle = "#7f92a0";
  ctx.font = "400 14px sans-serif";
  ctx.fillText("多智能体快递驿站模拟经营平台 · 经管实训全周期战报", 72, 700);
  ctx.textAlign = "right";
  ctx.fillStyle = "#f5b96b";
  ctx.fillText("parcel-station-platform", W - 72, 700);

  const a = document.createElement("a");
  a.href = canvas.toDataURL("image/png");
  a.download = "rainy-station-report.png";
  a.click();
}

async function init() {
  initRainAmbiance("calm");
  const fallback = { authenticated: false, user: null, completed_count: 0, total_stages: 4, stages: {} };
  try {
    const sess = await fetch("/api/auth/session", { credentials: "include" }).then((r) => r.json()).catch(() => ({}));
    if (sess && sess.authenticated) {
      const r = await fetch("/api/station/journey", { credentials: "include" });
      JOURNEY = r.ok ? await r.json() : fallback;
    } else {
      JOURNEY = fallback;
    }
  } catch {
    JOURNEY = fallback;
  }
  renderJourneyBar(JOURNEY);
}

init();
