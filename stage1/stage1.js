/* 阶段一 · 创业投资选址 自研暗色交互工作台 */
import { initRainAmbiance, setMood, renderIntercomFeed, choiceCheck } from "/stages-fx.js?v=20261229g";
const API = "/api/station/stage1";
let CFG = null;
let ST = null;
let STEP = 1;
let COMPARE_PT = "A";
let HOVER_PT = null;
let JUST_SIM = false;

function syncMood() {
  const eff = ST && ST.effect;
  if (!eff) { setMood("calm"); return; }
  if (Number(eff.profit) <= 0 || eff.risk === "高") setMood("alert");
  else if (Number(eff.profit) > 0 && eff.risk === "低") setMood("warm");
  else setMood("calm");
}

const $ = (id) => document.getElementById(id);

function esc(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function fmtMoney(n) {
  if (n === null || n === undefined || Number.isNaN(Number(n))) return "-";
  return Number(n).toLocaleString("zh-CN", { maximumFractionDigits: 0 }) + " 元";
}

function toast(msg, isErr = false) {
  const el = $("s1-toast");
  el.textContent = msg;
  el.classList.toggle("is-error", isErr);
  el.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => { el.hidden = true; }, 3200);
}

async function api(path, method = "GET", body = null) {
  const opts = { method, credentials: "include", headers: {} };
  if (body !== null) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const r = await fetch(API + path, opts);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || "请求失败（" + r.status + "）");
  return data;
}

function renderTabs() {
  const steps = CFG.steps || ["看情境", "找信息", "定模式", "做组合", "写方案", "评分复盘"];
  $("s1-tabs").innerHTML = steps.map((name, i) => {
    const num = i + 1;
    return `<button type="button" class="stage-tab ${STEP === num ? "is-active" : ""}" data-step="${num}">
      <span class="stage-tab-num">${num}</span><span>${esc(name)}</span>
    </button>`;
  }).join("");
  $("s1-tabs").querySelectorAll("[data-step]").forEach((btn) => {
    btn.addEventListener("click", () => {
      STEP = Number(btn.dataset.step);
      ST.step = STEP;
      render();
    });
  });
}

function campusRadarScores(key) {
  const p = CFG.points[key] || CFG.points.D;
  const effVol = Number(p.students) * Number(p.per_capita) * (1 - Number(p.diversion));
  // 5 维指标（0-100 标准化，基于四校真实参数）
  const traffic = Math.min(96, Math.max(38, Math.round(35 + (effVol / 56000) * 60)));
  const rentAdv = Math.min(96, Math.max(25, Math.round(118 - (Number(p.rent) / 75))));
  const compEase = Math.min(95, Math.max(22, Math.round((1 - Number(p.diversion)) * 105)));
  const complianceMap = { A: 54, B: 66, C: 78, D: 88 };
  const expandMap = { A: 42, B: 58, C: 76, D: 92 };
  return [
    { label: "人流规模", val: traffic },
    { label: "租金优势", val: rentAdv },
    { label: "竞争宽松度", val: compEase },
    { label: "合规稳健度", val: complianceMap[key] || 70 },
    { label: "扩张潜力", val: expandMap[key] || 70 },
  ];
}

function renderSandboxCallout(key) {
  const p = CFG.points[key] || CFG.points.D;
  const effVol = Math.round(Number(p.students) * Number(p.per_capita) * (1 - Number(p.diversion)));
  return '<span class="sandbox-callout-title">' + esc(key) + ' · ' + esc(p.name) + '</span>'
    + '<div class="sandbox-callout-metrics">'
    + '<span>在校<strong>' + Number(p.students).toLocaleString() + ' 人</strong></span>'
    + '<span>月租<strong>' + Number(p.rent).toLocaleString() + ' 元</strong></span>'
    + '<span>分流<strong>' + Math.round(Number(p.diversion) * 100) + '%</strong></span>'
    + '<span>临界派费<strong>' + p.critical_fee + ' 元</strong></span>'
    + '<span>参考有效件<strong>' + effVol.toLocaleString() + ' 件/月</strong></span>'
    + '</div>';
}

function renderCampusSvg() {
  const W = 1000, H = 380;
  const coords = {
    A: { x: 145, y: 278, tag: "A 北大 · 市区核心", above: false, r: 40 },
    B: { x: 370, y: 252, tag: "B 民大 · 海淀城区", above: true, r: 40 },
    C: { x: 630, y: 166, tag: "C 政法 · 昌平近郊", above: false, r: 40 },
    D: { x: 852, y: 94, tag: "D 北化 · 远郊南口", above: false, r: 40 },
  };
  const focusKey = HOVER_PT || ST.point || "D";
  const nodes = Object.entries(coords).map(([k, c]) => {
    const sel = ST.point === k;
    const cmp = COMPARE_PT === k && COMPARE_PT !== ST.point;
    const p = CFG.points[k];
    const t1 = c.above ? c.y - 72 : c.y + 58;
    const t2 = c.above ? c.y - 44 : c.y + 85;
    const strokeCol = sel ? "#f5b96b" : (cmp ? "#4fd1a5" : "#9aafc2");
    return '<g class="map-node" data-pick-point="' + k + '" data-hover-point="' + k + '" style="cursor:pointer">'
      + (sel ? '<circle class="map-pulse" cx="' + c.x + '" cy="' + c.y + '" r="24" fill="rgba(245,185,107,0.14)" stroke="#f5b96b" stroke-opacity="0.55" stroke-width="1.6"/>' : "")
      + (sel ? '<circle cx="' + c.x + '" cy="' + c.y + '" r="' + c.r + '" fill="rgba(245,185,107,0.06)" stroke="#f5b96b" stroke-opacity="0.30" stroke-dasharray="4 4"/>' : "")
      + (cmp ? '<circle cx="' + c.x + '" cy="' + c.y + '" r="30" fill="rgba(79,209,165,0.07)" stroke="#4fd1a5" stroke-opacity="0.45" stroke-dasharray="3 3"/>' : "")
      + '<circle class="map-center" cx="' + c.x + '" cy="' + c.y + '" r="' + (sel ? 20 : 17) + '" fill="' + (sel ? "#f5b96b" : (cmp ? "#122b26" : "#16212d")) + '" stroke="' + strokeCol + '" stroke-width="' + (sel ? 3 : 2) + '"/>'
      + '<text x="' + c.x + '" y="' + (c.y + 6) + '" text-anchor="middle" fill="' + (sel ? "#101418" : (cmp ? "#4fd1a5" : "#f3f8f9")) + '" font-size="17" font-weight="700">' + k + '</text>'
      + '<text class="map-label" x="' + c.x + '" y="' + t1 + '" text-anchor="middle" fill="' + (sel ? "#f5b96b" : (cmp ? "#6fe3ba" : "#f3f8f9")) + '" font-size="23" font-weight="600">' + esc(c.tag) + '</text>'
      + '<text class="map-label" x="' + c.x + '" y="' + t2 + '" text-anchor="middle" fill="#cbd6dd" font-size="18">月租 ' + p.rent + ' · 临界派费 ' + p.critical_fee + '</text>'
      + '</g>';
  }).join("");

  return '<div class="sandbox-map-wrap">'
    + '<svg viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="四校交互式选址沙盘">'
    + '<defs>'
    + '<linearGradient id="gradLine" x1="0" x2="1" y1="1" y2="0">'
    + '<stop offset="0%" stop-color="#4A6580" stop-opacity="0.55"/>'
    + '<stop offset="100%" stop-color="#f5b96b" stop-opacity="0.88"/>'
    + '</linearGradient>'
    + '<pattern id="mapGrid" width="44" height="44" patternUnits="userSpaceOnUse">'
    + '<path d="M 44 0 L 0 0 0 44" fill="none" stroke="#ffffff" stroke-opacity="0.035" stroke-width="1"/>'
    + '</pattern>'
    + '</defs>'
    + '<rect x="-1000" y="-1000" width="3000" height="2400" fill="#0b1016"/>'
    + '<rect x="-1000" y="-1000" width="3000" height="2400" fill="url(#mapGrid)"/>'
    + '<text x="24" y="34" fill="#cbd6dd" font-size="17">市区核心（竞争密、租金高、临界派费高）</text>'
    + '<text x="976" y="362" text-anchor="end" fill="#f5b96b" font-size="17">远郊南口（竞争少、租金低、派费临界 0.70）</text>'
    + '<path d="M 145 278 C 235 270, 280 264, 370 252 S 535 190, 630 166 S 760 126, 852 94" fill="none" stroke="url(#gradLine)" stroke-width="3" stroke-dasharray="7 6"/>'
    + nodes
    + '</svg>'
    + '<div class="sandbox-callout" id="s1-sandbox-callout">' + renderSandboxCallout(focusKey) + '</div>'
    + '</div>';
}

function renderRadarPanel() {
  const primaryKey = ST.point || "D";
  const cmpKey = COMPARE_PT && COMPARE_PT !== primaryKey ? COMPARE_PT : null;
  const pScores = campusRadarScores(primaryKey);
  const cScores = cmpKey ? campusRadarScores(cmpKey) : null;

  const cx = 160, cy = 128, R = 86;
  const N = pScores.length;
  const ptAt = (idx, ratio) => {
    const ang = -Math.PI / 2 + (idx * 2 * Math.PI) / N;
    return [cx + Math.cos(ang) * R * ratio, cy + Math.sin(ang) * R * ratio];
  };

  const rings = [0.25, 0.5, 0.75, 1].map((r) => {
    const pts = pScores.map((_, i) => ptAt(i, r).map((v) => v.toFixed(1)).join(",")).join(" ");
    return '<polygon points="' + pts + '" fill="none" stroke="rgba(255,255,255,0.09)" stroke-width="1"/>';
  }).join("");

  const spokes = pScores.map((ax, i) => {
    const [x2, y2] = ptAt(i, 1);
    const [lx, ly] = ptAt(i, 1.24);
    return '<line x1="' + cx + '" y1="' + cy + '" x2="' + x2.toFixed(1) + '" y2="' + y2.toFixed(1) + '" stroke="rgba(255,255,255,0.09)" stroke-width="1"/>'
      + '<text x="' + lx.toFixed(1) + '" y="' + (ly + 4).toFixed(1) + '" text-anchor="middle" fill="#c7d5de" font-size="11.5" font-weight="500">' + esc(ax.label) + '</text>';
  }).join("");

  const polyOf = (scores) => scores.map((ax, i) => (i === 0 ? "M " : "L ") + ptAt(i, ax.val / 100).map((v) => v.toFixed(1)).join(" ")).join(" ") + " Z";
  const pPoly = '<path class="radar-poly" data-radar="primary" d="' + polyOf(pScores) + '" fill="rgba(245,185,107,0.24)" stroke="#f5b96b" stroke-width="2.2"/>';
  const cPoly = cScores ? '<path class="radar-poly" data-radar="compare" d="' + polyOf(cScores) + '" fill="rgba(79,209,165,0.18)" stroke="#4fd1a5" stroke-width="2" stroke-dasharray="4 3"/>' : "";

  const dots = pScores.map((ax, i) => {
    const [x, y] = ptAt(i, ax.val / 100);
    return '<circle class="radar-dot" data-radar="dot-' + i + '" cx="' + x.toFixed(1) + '" cy="' + y.toFixed(1) + '" r="3.4" fill="#f5b96b"/>';
  }).join("");

  const pills = Object.keys(CFG.points).map((k) => {
    const isP = k === primaryKey;
    const isC = k === cmpKey;
    const cls = isP ? "is-primary" : (isC ? "is-compare" : "");
    const shortName = { A: "A 北大", B: "B 民大", C: "C 政法", D: "D 北化" }[k] || k;
    return '<button type="button" class="radar-pill ' + cls + '" data-radar-cmp="' + k + '">'
      + esc(shortName) + (isP ? " · 主攻" : (isC ? " · 对比" : "")) + '</button>';
  }).join("");

  let takeaway = '已锁定主攻点位 <strong>' + esc(primaryKey) + '</strong>，点击上方任一其他校区即可叠加五维对比。';
  if (cScores && cmpKey) {
    const diffs = pScores.map((ax, i) => ({ label: ax.label, d: ax.val - cScores[i].val }));
    const best = diffs.slice().sort((a, b) => b.d - a.d)[0];
    const weak = diffs.slice().sort((a, b) => a.d - b.d)[0];
    const avgP = Math.round(pScores.reduce((s, x) => s + x.val, 0) / N);
    const avgC = Math.round(cScores.reduce((s, x) => s + x.val, 0) / N);
    takeaway = '<strong>' + primaryKey + ' vs ' + cmpKey + '</strong>：综合指数 ' + avgP + ' 对比 ' + avgC
      + '；突出优势在 <strong>' + best.label + '（' + (best.d >= 0 ? "+" : "") + best.d + '）</strong>'
      + (weak.d < 0 ? '，短板在 ' + weak.label + '（' + weak.d + '）。' : '，五维全面占优。');
  }

  return '<div class="radar-card">'
    + '<div>'
    + '<div class="radar-head"><h3>五维选址雷达对比</h3><span class="s-panel-note">支持双校叠加</span></div>'
    + '<div class="radar-pills">' + pills + '</div>'
    + '</div>'
    + '<div class="radar-svg-box">'
    + '<svg viewBox="0 0 320 256" role="img" aria-label="五维选址雷达对比图">'
    + rings + spokes + cPoly + pPoly + dots
    + '</svg>'
    + '</div>'
    + '<div class="radar-takeaway">' + takeaway + '</div>'
    + '</div>';
}

function renderStep1() {
  const cur = CFG.points[ST.point] || CFG.points.D;
  const cards = Object.values(CFG.points).map((p) => {
    const sel = ST.point === p.key;
    return `<button type="button" class="choice-card campus-card ${sel ? "is-selected" : ""}" data-pick-point="${p.key}" aria-pressed="${sel}">
      <div class="campus-card-top"><span class="campus-letter">${esc(p.key)}</span><span class="campus-top-right"><span class="s-tag s-tag-accent">${esc(p.area)}</span>${choiceCheck(sel)}</span></div>
      <div class="campus-name">${esc(p.name)}</div>
      <div class="choice-desc">${esc(p.desc)}</div>
      <dl class="metric-list">
        <div><dt>在校人数</dt><dd>${Number(p.students).toLocaleString()} 人</dd></div>
        <div><dt>月租</dt><dd>${Number(p.rent).toLocaleString()} 元</dd></div>
        <div><dt>临界派费</dt><dd>${p.critical_fee} 元</dd></div>
      </dl>
      <div class="campus-pick">${sel ? "当前主攻点位" : "点击选定此点位"}</div>
    </button>`;
  }).join("");

  const roles = (CFG.team_roles || []).map((r) =>
    `<div class="kpi-card"><div class="kpi-label" style="color:var(--stage-ring)">${esc(Array.isArray(r) ? r[1] : (r.role || r.title || ""))}</div><div class="kpi-sub" style="color:var(--s-soft)">${esc(Array.isArray(r) ? r[2] : (r.duty || r.desc || ""))}</div></div>`
  ).join("");

  return `
  <section class="s-panel">
    <div class="s-panel-head">
      <h2>第 1 步 · 备选点位与地理梯度</h2>
      <span class="s-panel-note">点击地图节点或卡片选定本组主攻点位</span>
    </div>
    <div class="sandbox-grid">${renderCampusSvg()}${renderRadarPanel()}</div>
    <div class="campus-grid">${cards}</div>
  </section>

  <section class="s-panel">
    <div class="s-panel-head">
      <h2>已选点位详单：${esc(cur.name)}</h2>
      <span class="s-panel-note">${esc(cur.site)}</span>
    </div>
    <div class="s-grid-2">
      <div>
        <h3 style="margin:0 0 8px;font-size:14px;color:#67d6a8">点位优势</h3>
        <ul class="s-list">${cur.pros.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
        <h3 style="margin:14px 0 8px;font-size:14px;color:#f5b96b">动线与增量</h3>
        <p style="margin:0;font-size:13px;color:var(--on-dark-soft);line-height:1.6">${esc(cur.access)}。扩建预期：${esc(cur.expansion)}。</p>
      </div>
      <div>
        <h3 style="margin:0 0 8px;font-size:14px;color:#f28482">主要风险与约束</h3>
        <ul class="s-list">${cur.cons.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
        <h3 style="margin:14px 0 8px;font-size:14px;color:var(--on-dark-soft)">合规与准入</h3>
        <ul class="s-list">${cur.compliance.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
      </div>
    </div>
    ${roles ? `<div style="margin-top:16px"><div class="kpi-grid">${roles}</div></div>` : ""}
    <div style="margin-top:16px;display:flex;justify-content:flex-end">
      <button type="button" class="s-btn s-btn-primary" data-next-step="2">下一步：查看市场情报卡 &rarr;</button>
    </div>
  </section>`;
}

function renderStep2() {
  const levels = ["采信", "存疑", "排除"];
  const cards = (ST.intel_cards || []).map((c) => {
    const j = c.judge || { level: "", kind: "", reason: "" };
    if (!c.viewed) {
      return `<article class="intel-card">
        <div class="choice-title"><span>${esc(c.name)}</span><span class="s-tag">未解锁</span></div>
        <div class="choice-desc">来源：${esc(c.source)}</div>
        <div>
          <button type="button" class="s-btn s-btn-primary" data-view-intel="${c.key}" ${ST.intel_remaining <= 0 ? "disabled" : ""}>
            消耗 1 次额度查看
          </button>
        </div>
      </article>`;
    }
    return `<article class="intel-card is-viewed">
      <div class="choice-title"><span>${esc(c.name)}</span><span class="s-tag s-tag-accent">已解锁</span></div>
      <div class="choice-desc">来源：${esc(c.source)}</div>
      <div class="intel-body">${esc(c.content)}</div>
      <div class="s-grid-2">
        <div class="s-field" style="margin:0">
          <label><span>采信判断</span></label>
          <select class="s-select" data-judge-level="${c.key}">
            <option value="">请选择</option>
            ${levels.map((lv) => `<option value="${lv}" ${j.level === lv ? "selected" : ""}>${lv}</option>`).join("")}
          </select>
        </div>
        <div class="s-field" style="margin:0">
          <label><span>数据来源类型</span></label>
          <select class="s-select" data-judge-kind="${c.key}">
            <option value="">请选择来源类型</option>
            ${CFG.kind_options.map((ko) => `<option value="${esc(ko)}" ${j.kind === ko ? "selected" : ""}>${esc(ko)}</option>`).join("")}
          </select>
        </div>
      </div>
      <div class="s-field" style="margin:0">
        <label><span>甄别理由（选填，答辩依据）</span></label>
        <input class="s-input" data-judge-reason="${c.key}" value="${esc(j.reason || "")}" placeholder="例：抽样未分层或存在利益动机，需交叉核验">
      </div>
    </article>`;
  }).join("");

  const cardsAll = ST.intel_cards || [];
  const viewed = cardsAll.filter((c) => c.viewed).length;
  const judged = cardsAll.filter((c) => c.viewed && c.judge && c.judge.level).length;
  const pt = CFG.points[ST.point] || {};
  return `
  <div class="s-split s-split-rev">
  <aside class="s-col s-sticky">
    <section class="s-panel">
      <div class="s-panel-head"><h3>情报进度</h3></div>
      <div class="side-stat"><span>剩余查看额度</span><strong>${ST.intel_remaining} / ${CFG.intel_view_limit}</strong></div>
      <div class="side-stat"><span>已解锁情报</span><strong>${viewed} / ${cardsAll.length}</strong></div>
      <div class="side-stat"><span>已标注采信判断</span><strong>${judged} / ${viewed}</strong></div>
      <div class="side-stat"><span>当前主攻点位</span><strong>${esc(ST.point)} · ${esc(pt.name || "")}</strong></div>
      <div class="side-callout" style="margin-top:14px">甄别要点：看样本量与抽样方式、发布方是否有利益动机、口径是否与本点位一致。被标为「采信」的情报，应能直接支撑第 4 步的人均件量与分流假设。</div>
    </section>
  </aside>
  <section class="s-panel">
    <div class="s-panel-head">
      <h2>第 2 步 · 市场调研情报卡（6 选 5，含 1 张噪音卡）</h2>
      <span class="s-tag s-tag-accent">剩余查看额度：${ST.intel_remaining} / ${CFG.intel_view_limit}</span>
    </div>
    <p style="margin:0 0 14px;font-size:13.5px;color:var(--on-dark-soft)">
      每张卡片反映不同口径的市场信号。解锁后请标明「采信/存疑/排除」与「一手数据 / 二手数据 / 渠道话术」，作为第 4 步填写经营假设的证据。
    </p>
    <div class="intel-grid">${cards}</div>
    <div class="s-actions">
      <button type="button" class="s-btn" data-next-step="1">&larr; 返回看情境</button>
      <button type="button" class="s-btn s-btn-primary" data-next-step="3">下一步：商业模式画布 &rarr;</button>
    </div>
  </section>
  </div>`;
}

function renderStep3() {
  const canvas = ST.canvas || {};
  const growth = ST.growth || { choice: "自营复制", reason: "", multiple: 18 };
  const mods = CFG.canvas_modules.map((m) => {
    const val = canvas[m] || "";
    const hint = (CFG.canvas_hints && CFG.canvas_hints[m]) || "";
    return `<div class="s-field">
      <label><span>${esc(m)}</span><span class="s-panel-note">${val.trim().length} / ${CFG.canvas_char_limit} 字（建议 &ge; ${CFG.canvas_min_chars}）</span></label>
      <textarea class="s-textarea" data-canvas="${esc(m)}" maxlength="${CFG.canvas_char_limit}" placeholder="${esc(hint)}">${esc(val)}</textarea>
    </div>`;
  }).join("");

  const gCards = Object.entries(CFG.growth_options).map(([k, info]) => {
    const sel = growth.choice === k;
    const desc = typeof info === "string" ? info : (info.desc || info.note || JSON.stringify(info));
    return `<button type="button" class="choice-card ${sel ? "is-selected" : ""}" data-growth-choice="${esc(k)}">
      <div class="choice-title"><span>${esc(k)}</span>${choiceCheck(sel)}</div>
      <div class="choice-desc">${esc(desc)}</div>
    </button>`;
  }).join("");

  return `
  <div class="s-split">
  <section class="s-panel">
    <div class="s-panel-head">
      <h2>第 3 步 · 商业模式九宫格画布</h2>
      <span class="s-panel-note">落到具体对象、数字与动作，避免空泛套话</span>
    </div>
    <div class="canvas-grid">${mods}</div>
  </section>

  <section class="s-panel s-sticky">
    <div class="s-panel-head">
      <h2>成长路径选择</h2>
      <span class="s-panel-note">明确单店跑通后的扩张逻辑</span>
    </div>
    <div class="growth-stack" style="margin-bottom:16px">${gCards}</div>
    ${growth.choice === "被收购" ? `
      <div class="s-field">
        <label><span>预期收购估值倍数（月利润倍数）</span><span>${growth.multiple || 18} 倍</span></label>
        <input type="range" class="s-range" id="s1-growth-mult" min="${CFG.acquire_multiple[0]}" max="${CFG.acquire_multiple[1]}" value="${growth.multiple || 18}">
      </div>` : ""}
    <div class="s-field">
      <label><span>成长路径理由</span><span class="s-panel-note">${(growth.reason || "").trim().length} 字（建议 &ge; 80 字）</span></label>
      <textarea class="s-textarea" id="s1-growth-reason" placeholder="结合单店利润、回收期、管理半径与现金流说明为什么选这条路径">${esc(growth.reason || "")}</textarea>
    </div>
    <div class="s-actions">
      <button type="button" class="s-btn" data-next-step="2">&larr; 返回找信息</button>
      <button type="button" class="s-btn s-btn-primary" data-next-step="4">下一步：参数配置与沙盘推演 &rarr;</button>
    </div>
  </section>
  </div>`;
}

function renderStep4() {
  const probe = ST.probe || { pc_source: "问卷", dv_source: "走访", error_band: 15 };
  const eff = ST.effective_result || ST.result;
  const fin = ST.finance;
  const ag = ST.agents;
  const nego = ST.nego || { rounds: 0, history: [] };

  const srcOpts = Object.entries(CFG.source_options).map(([k, v]) => ({ k, v }));
  const tierOpts = Object.entries(CFG.device_tiers).map(([k, d]) => {
    const cap = d.coef ?? d.cap ?? d.factor ?? "";
    const cost = d.cost ?? d.price ?? "";
    return `<option value="${esc(k)}" ${ST.device_tier === k ? "selected" : ""}>${esc(k)}（投入 ${cost} 元，效率系数 ${cap}）</option>`;
  }).join("");
  const finOpts = Object.entries(CFG.finance_modes).map(([k, v]) => {
    const label = typeof v === "string" ? v : (v.name || k);
    return `<option value="${esc(k)}" ${ST.finance_mode === k ? "selected" : ""}>${esc(label)}</option>`;
  }).join("");

  let rightHtml = `<div class="s-panel"><div class="s-panel-head"><h3>推演结果与三方反馈</h3></div>
    <p style="font-size:13.5px;color:var(--on-dark-faint);margin:0">请先在左侧设定经营假设与资源配置，点击「运行沙盘推演」查看利润、回收期、融资结构及三方 Agent 表态。</p></div>`;

  if (eff) {
    const profCls = eff.profit > 0 ? "kpi-ok" : "kpi-bad";
    const riskCls = eff.risk === "低" ? "kpi-ok" : (eff.risk === "中" ? "kpi-warn" : "kpi-bad");
    const pb = eff.payback_months ? eff.payback_months.toFixed(1) + " 个月" : "无法回本";
    rightHtml = `
    <section class="s-panel">
      <div class="s-panel-head">
        <h3>沙盘推演结果（${esc(eff.point)}）</h3>
        <span class="s-tag s-tag-accent">已推演 ${ST.sim_count || 1} 次</span>
      </div>
      <div class="kpi-grid">
        <div class="kpi-card"><div class="kpi-label">预估月利润</div><div class="kpi-val ${profCls}">${fmtMoney(eff.profit)}</div><div class="kpi-sub">有效件量 ${Math.round(eff.parcels || eff.Q || 0).toLocaleString()} 件/月</div></div>
        <div class="kpi-card"><div class="kpi-label">盈亏平衡件量</div><div class="kpi-val">${Math.round(eff.breakeven || 0).toLocaleString()}</div><div class="kpi-sub">件/月</div></div>
        <div class="kpi-card"><div class="kpi-label">初始总投资</div><div class="kpi-val">${fmtMoney(eff.investment)}</div><div class="kpi-sub">自有资金 60,000 元</div></div>
        <div class="kpi-card"><div class="kpi-label">投资回收期</div><div class="kpi-val">${pb}</div><div class="kpi-sub">风险等级：<span class="${riskCls}">${esc(eff.risk)}</span></div></div>
      </div>
      ${fin ? `<div class="intel-body" style="margin-bottom:14px"><strong>融资方案（${esc(fin.name)}）</strong>：实得月利润 <strong>${fmtMoney(fin.take_home)}</strong>。 ${esc(fin.note)}</div>` : ""}
      ${ag ? renderIntercomFeed([
        { avatar: "/images/avatar_courier.webp", name: "王经理 · 快递商", channel: "CH-01 干线派费", text: ag.courier },
        { avatar: "/images/avatar_student.webp", name: "学生群体 · 需求侧", channel: "CH-02 校园客群", text: ag.student },
        { avatar: "/images/avatar_logistics.webp", name: "后勤管理处 · 监管方", channel: "CH-03 校园合规", text: ag.logistics },
        { avatar: "/images/avatar_coach.webp", name: "创业教练", channel: "CH-04 复盘频道", text: ag.coach },
      ], { title: "驿站对讲频道 · 三方 Agent 与教练实时回传", channelCode: "SIM #" + (ST.sim_count || 1), animate: JUST_SIM }) : ""}
    </section>

    <section class="s-panel">
      <div class="s-panel-head">
        <h3>三方谈判缔约</h3>
        <span class="s-tag">已谈 ${nego.rounds || 0} / ${CFG.negotiation_max_rounds} 轮</span>
      </div>
      <div class="nego-log">
        ${(nego.history || []).length === 0
          ? '<p style="margin:0;font-size:13px;color:var(--on-dark-faint)">可就派费、免租期或服务承诺向快递商/后勤/学生发起最多 3 轮谈判。</p>'
          : (nego.history || []).map((h, idx) => `<div class="nego-msg">
              <div><strong>第 ${idx + 1} 轮 · 我方对 ${esc(h.role)}：</strong>${esc(h.user)}</div>
              <div style="margin-top:4px;color:var(--stage-ring)"><strong>对方回应：</strong>${esc(h.reply)}</div>
            </div>`).join("")}
      </div>
      <div class="s-grid-2" style="margin-bottom:8px">
        <select class="s-select" id="s1-nego-role">
          <option value="courier">快递商（谈派费与独家）</option>
          <option value="logistics">后勤处（谈租金与合规）</option>
          <option value="student">学生代表（谈取件体验）</option>
        </select>
        <button type="button" class="s-btn s-btn-primary" id="btn-s1-nego" ${(nego.rounds || 0) >= CFG.negotiation_max_rounds ? "disabled" : ""}>发送谈判话术</button>
      </div>
      <input class="s-input" id="s1-nego-msg" placeholder="输入带具体数字和互惠条件的谈判话术，例如：日均件量达标后申请维持 0.55 元派费">
    </section>`;
  }

  return `
  <div class="s-workbench">
    <section class="s-panel">
      <div class="s-panel-head">
        <h2>第 4 步 · 经营假设与资源配置</h2>
        <span class="s-panel-note">点位：${ST.point} · ${esc(CFG.points[ST.point].name)}</span>
      </div>
      <div class="s-grid-2">
        <div class="s-field">
          <label><span>人均月件量假设（件/人·月）</span><strong id="lbl-pc">${ST.per_capita}</strong></label>
          <input type="range" class="s-range" id="s1-pc" min="0.5" max="10" step="0.1" value="${ST.per_capita}">
        </div>
        <div class="s-field">
          <label><span>人均件量依据来源</span></label>
          <select class="s-select" id="s1-pc-src">
            ${srcOpts.map((o) => `<option value="${esc(o.k)}" ${probe.pc_source === o.k ? "selected" : ""}>${esc(o.v)}</option>`).join("")}
          </select>
        </div>
      </div>
      <div class="s-grid-2">
        <div class="s-field">
          <label><span>竞争分流比例假设（%）</span><strong id="lbl-dv">${ST.diversion}%</strong></label>
          <input type="range" class="s-range" id="s1-dv" min="0" max="95" step="1" value="${ST.diversion}">
        </div>
        <div class="s-field">
          <label><span>竞争分流依据来源</span></label>
          <select class="s-select" id="s1-dv-src">
            ${srcOpts.map((o) => `<option value="${esc(o.k)}" ${probe.dv_source === o.k ? "selected" : ""}>${esc(o.v)}</option>`).join("")}
          </select>
        </div>
      </div>
      <div class="s-grid-2">
        <div class="s-field">
          <label><span>预测误差区间（±%）</span></label>
          <select class="s-select" id="s1-err-band">
            ${CFG.error_bands.map((b) => `<option value="${b}" ${Number(probe.error_band) === b ? "selected" : ""}>±${b}%</option>`).join("")}
          </select>
        </div>
        <div class="s-field">
          <label><span>设备档次</span></label>
          <select class="s-select" id="s1-tier">${tierOpts}</select>
        </div>
      </div>
      <div class="s-grid-3">
        <div class="s-field">
          <label><span>员工人数（3 至 5 人）</span></label>
          <select class="s-select" id="s1-staff">
            ${[3, 4, 5].map((n) => `<option value="${n}" ${Number(ST.staff) === n ? "selected" : ""}>${n} 人（月薪 ${(n * 6000).toLocaleString()} 元）</option>`).join("")}
          </select>
        </div>
        <div class="s-field">
          <label><span>派费报价（元/件）</span></label>
          <select class="s-select" id="s1-fee">
            ${CFG.fee_options.map((f) => `<option value="${f}" ${Number(ST.fee) === f ? "selected" : ""}>${f.toFixed(2)} 元/件</option>`).join("")}
          </select>
        </div>
        <div class="s-field">
          <label><span>融资方式（自有 6 万）</span></label>
          <select class="s-select" id="s1-fin">${finOpts}</select>
        </div>
      </div>
      <div class="s-grid-2">
        <div class="s-field">
          <label><span>开业促销投入（元/月）</span></label>
          <select class="s-select" id="s1-promo">
            ${CFG.promo_options.map((v) => `<option value="${v}" ${Number(ST.promo) === v ? "selected" : ""}>${v} 元</option>`).join("")}
          </select>
        </div>
        <div class="s-field">
          <label><span>校内广告投入（元/月）</span></label>
          <select class="s-select" id="s1-ad">
            ${CFG.ad_options.map((v) => `<option value="${v}" ${Number(ST.ad) === v ? "selected" : ""}>${v} 元</option>`).join("")}
          </select>
        </div>
      </div>
      <div style="display:flex;gap:10px;justify-content:space-between;margin-top:8px">
        <button type="button" class="s-btn" data-next-step="3">&larr; 返回定模式</button>
        <div style="display:flex;gap:10px">
          <button type="button" class="s-btn s-btn-primary" id="btn-s1-sim">运行沙盘推演</button>
          <button type="button" class="s-btn" data-next-step="5">下一步：写方案 &rarr;</button>
        </div>
      </div>
    </section>
    <div class="s-col s-sticky">${rightHtml}</div>
  </div>`;
}

function renderStep5() {
  const risks = ST.risks || ["", "", ""];
  const rev = ST.review || { direction: "", cause: "", note: "" };
  const planLen = (ST.plan || "").trim().length;
  const eff5 = ST.effective_result || ST.result;
  const pt5 = CFG.points[ST.point] || {};
  const viewed5 = (ST.intel_cards || []).filter((c) => c.viewed).length;
  return `
  <div class="s-split">
  <section class="s-panel">
    <div class="s-panel-head">
      <h2>第 5 步 · 盈亏核算、风险应对与商业计划书</h2>
      <span class="s-panel-note">提交前写下事前自评，供第 6 步与真值核对</span>
    </div>
    <div class="s-grid-2">
      <div class="s-field">
        <label><span>你手算的盈亏平衡月件量（件/月）</span></label>
        <input type="number" class="s-input" id="s1-my-be" value="${ST.my_breakeven ?? ""}" placeholder="例如：65000">
      </div>
      <div class="s-field">
        <label><span>事前自评：你的假设相对真值更可能？</span></label>
        <select class="s-select" id="s1-rev-dir">
          <option value="">请选择</option>
          ${CFG.self_directions.map((d) => `<option value="${esc(d)}" ${rev.direction === d ? "selected" : ""}>${esc(d)}</option>`).join("")}
        </select>
      </div>
    </div>
    <div class="s-grid-2">
      <div class="s-field">
        <label><span>若出现偏差，最可能的原因</span></label>
        <select class="s-select" id="s1-rev-cause">
          <option value="">请选择</option>
          ${CFG.self_causes.map((c) => `<option value="${esc(c)}" ${rev.cause === c ? "selected" : ""}>${esc(c)}</option>`).join("")}
        </select>
      </div>
      <div class="s-field">
        <label><span>自评补充说明</span></label>
        <input class="s-input" id="s1-rev-note" value="${esc(rev.note || "")}" placeholder="说明你最拿不准的假设及核验办法">
      </div>
    </div>
    <div class="s-grid-3">
      ${[0, 1, 2].map((i) => `<div class="s-field">
        <label><span>核心风险与应对 #${i + 1}</span></label>
        <textarea class="s-textarea" data-risk="${i}" placeholder="写出具体风险触发条件、量化影响与应对动作">${esc(risks[i] || "")}</textarea>
      </div>`).join("")}
    </div>
    <div class="s-field">
      <label>
        <span>商业计划书正文</span>
        <span>
          <button type="button" class="s-btn" id="btn-s1-tpl" style="padding:4px 10px;font-size:12px">填入框架模板</button>
          <span class="s-panel-note" style="margin-left:8px">${planLen} / ${CFG.plan_char_limit} 字</span>
        </span>
      </label>
      <textarea class="s-textarea" id="s1-plan" style="min-height:220px" maxlength="${CFG.plan_char_limit}" placeholder="按计划书框架阐述市场机会、选址依据、财务测算、融资结构与风控机制">${esc(ST.plan || "")}</textarea>
    </div>
    <div class="s-actions">
      <button type="button" class="s-btn" data-next-step="4">&larr; 返回做组合</button>
      <button type="button" class="s-btn s-btn-primary" id="btn-s1-score">提交并生成 100 分综合评审 &rarr;</button>
    </div>
  </section>
  <aside class="s-col s-sticky">
    <section class="s-panel">
      <div class="s-panel-head"><h3>方案依据速览</h3><span class="s-panel-note">来自前几步</span></div>
      <div class="side-stat"><span>主攻点位</span><strong>${esc(ST.point)} · ${esc(pt5.name || "")}</strong></div>
      <div class="side-stat"><span>已解锁情报</span><strong>${viewed5} 张</strong></div>
      <div class="side-stat"><span>成长路径</span><strong>${esc((ST.growth && ST.growth.choice) || "未选择")}</strong></div>
      <div class="side-stat"><span>人均月件量假设</span><strong>${ST.per_capita} 件</strong></div>
      <div class="side-stat"><span>竞争分流假设</span><strong>${ST.diversion}%</strong></div>
      <div class="side-stat"><span>派费报价</span><strong>${Number(ST.fee).toFixed(2)} 元/件</strong></div>
    </section>
    <section class="s-panel">
      <div class="s-panel-head"><h3>沙盘推演结果</h3></div>
      ${eff5 ? `<div class="kpi-grid kpi-grid-2">
        <div class="kpi-card"><div class="kpi-label">预估月利润</div><div class="kpi-val ${eff5.profit > 0 ? "kpi-ok" : "kpi-bad"}">${fmtMoney(eff5.profit)}</div></div>
        <div class="kpi-card"><div class="kpi-label">盈亏平衡件量</div><div class="kpi-val">${Math.round(eff5.breakeven || 0).toLocaleString()}</div><div class="kpi-sub">件/月</div></div>
        <div class="kpi-card"><div class="kpi-label">初始总投资</div><div class="kpi-val">${fmtMoney(eff5.investment)}</div></div>
        <div class="kpi-card"><div class="kpi-label">投资回收期</div><div class="kpi-val">${eff5.payback_months ? eff5.payback_months.toFixed(1) + " 个月" : "无法回本"}</div><div class="kpi-sub">风险等级：${esc(eff5.risk)}</div></div>
      </div>` : `<div class="empty-note">尚未运行沙盘推演。回到第 4 步点击「运行沙盘推演」，这里会显示利润、盈亏平衡与回收期，便于手算核对。</div>`}
    </section>
  </aside>
  </div>`;
}

function renderStep6() {
  const sc = ST.score;
  const truth = ST.truth_result;
  const eff = ST.effective_result || ST.result;
  const debrief = ST.debrief;

  if (!sc) {
    return `<section class="s-panel">
      <div class="s-panel-head"><h2>第 6 步 · 评分与复盘</h2></div>
      <p style="font-size:14px;color:var(--on-dark-soft)">尚未提交评审。请确认已在第 4 步运行推演并完善方案后，点击下方按钮由后端计算综合分。</p>
      <button type="button" class="s-btn s-btn-primary" id="btn-s1-score-now">立即生成综合评分</button>
    </section>`;
  }

  const rows = (sc.items || []).map((it) => {
    const pct = it.max ? Math.min(100, Math.round((it.score / it.max) * 100)) : 0;
    return `<tr>
      <td><strong>${esc(it.name)}</strong><div class="score-bar-track"><div class="score-bar-fill" style="width:${pct}%"></div></div></td>
      <td class="num">${Number(it.score).toFixed(1)} / ${it.max}</td>
      <td>${esc(it.reason)}</td>
    </tr>`;
  }).join("");

  return `
  <section class="score-banner">
    <div>
      <div class="stage-kicker">Stage 01 Evaluation</div>
      <h2 style="margin:0 0 6px;color:var(--on-dark)">创业计划综合评审完成</h2>
      <p style="margin:0;font-size:13.5px;color:var(--on-dark-soft)">${esc(sc.comment || "已完成假设准确性、点位适配、财务核算、融资结构、画布、计划书与谈判综合打分。")}</p>
    </div>
    <div style="text-align:right">
      <div class="score-big">${Number(sc.total).toFixed(1)}</div>
      <div class="s-panel-note">满分 100 分</div>
    </div>
  </section>

  <div class="s-split">
  <div class="s-col">
  <section class="s-panel">
    <div class="s-panel-head">
      <h3>分项得分明细</h3>
      <button type="button" class="s-btn" id="btn-s1-export">导出创业档案 JSON</button>
    </div>
    <div class="s-table-wrap">
      <table class="s-table">
        <thead><tr><th style="width:24%">评审维度</th><th class="num" style="width:14%">得分</th><th>评审依据</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
    </div>
  </section>
  </div>
  <div class="s-col">
  ${truth && eff ? `
  <section class="s-panel">
    <div class="s-panel-head"><h3>我的假设 vs 真实口径核对</h3></div>
    <div class="s-table-wrap">
      <table class="s-table">
        <thead><tr><th>指标</th><th class="num">我的假设推演</th><th class="num">真实口径基准</th></tr></thead>
        <tbody>
          <tr><td>人均月件量</td><td class="num">${Number(eff.per_capita).toFixed(2)} 件</td><td class="num">${Number(truth.per_capita).toFixed(2)} 件</td></tr>
          <tr><td>竞争分流比例</td><td class="num">${(Number(eff.diversion) * 100).toFixed(1)}%</td><td class="num">${(Number(truth.diversion) * 100).toFixed(1)}%</td></tr>
          <tr><td>预估月利润</td><td class="num">${fmtMoney(eff.profit)}</td><td class="num">${fmtMoney(truth.profit)}</td></tr>
          <tr><td>盈亏平衡件量</td><td class="num">${Math.round(eff.breakeven).toLocaleString()} 件</td><td class="num">${Math.round(truth.breakeven).toLocaleString()} 件</td></tr>
          <tr><td>投资回收期</td><td class="num">${eff.payback_months ? eff.payback_months.toFixed(1) + " 月" : "无法回本"}</td><td class="num">${truth.payback_months ? truth.payback_months.toFixed(1) + " 月" : "无法回本"}</td></tr>
        </tbody>
      </table>
    </div>
  </section>` : ""}

  ${(sc.advice && sc.advice.length) ? `
  <section class="s-panel">
    <div class="s-panel-head"><h3>教练改进建议</h3></div>
    <ul class="s-list">${sc.advice.map((a) => `<li>${esc(a)}</li>`).join("")}</ul>
  </section>` : ""}

  ${debrief && debrief.process ? `
  <section class="s-panel">
    <div class="s-panel-head"><h3>全过程复盘要点</h3></div>
    <div class="s-grid-2">
      ${processEntries(debrief.process).map(([k, v], i) => `<div class="kpi-card"><div class="kpi-label">${i + 1}. ${esc(k)}</div><div class="kpi-sub" style="color:var(--on-dark-soft)">${esc(v)}</div></div>`).join("")}
    </div>
  </section>` : ""}
  </div>
  </div>`;
}

// 后端复盘 process 为 [(段名, 文本), ...]；兼容对象形式 {段名: 文本}
function processEntries(proc) {
  const list = Array.isArray(proc) ? proc : Object.entries(proc || {});
  return list.map((item) => {
    if (Array.isArray(item)) return [String(item[0] ?? ""), String(item[1] ?? "")];
    if (item && typeof item === "object") return [String(item.label || item.title || item.name || ""), String(item.text || item.detail || "")];
    return ["", String(item ?? "")];
  });
}

function collectDraftFromDom() {
  if (STEP === 3) {
    ST.canvas = ST.canvas || {};
    document.querySelectorAll("[data-canvas]").forEach((el) => {
      ST.canvas[el.dataset.canvas] = el.value;
    });
    const gr = $("s1-growth-reason");
    if (gr) ST.growth = { ...(ST.growth || {}), reason: gr.value };
    const gm = $("s1-growth-mult");
    if (gm) ST.growth = { ...(ST.growth || {}), multiple: Number(gm.value) };
  }
  if (STEP === 4) {
    const pc = $("s1-pc");
    if (pc) ST.per_capita = Number(pc.value);
    const dv = $("s1-dv");
    if (dv) ST.diversion = Number(dv.value);
    ST.probe = {
      pc_source: $("s1-pc-src")?.value || "问卷",
      dv_source: $("s1-dv-src")?.value || "走访",
      error_band: Number($("s1-err-band")?.value || 15),
    };
    if ($("s1-tier")) ST.device_tier = $("s1-tier").value;
    if ($("s1-staff")) ST.staff = Number($("s1-staff").value);
    if ($("s1-fee")) ST.fee = Number($("s1-fee").value);
    if ($("s1-fin")) ST.finance_mode = $("s1-fin").value;
    if ($("s1-promo")) ST.promo = Number($("s1-promo").value);
    if ($("s1-ad")) ST.ad = Number($("s1-ad").value);
  }
  if (STEP === 5) {
    const be = $("s1-my-be");
    if (be) ST.my_breakeven = be.value === "" ? null : Number(be.value);
    const risks = [0, 1, 2].map((i) => document.querySelector(`[data-risk="${i}"]`)?.value || "");
    ST.risks = risks;
    ST.review = {
      direction: $("s1-rev-dir")?.value || "",
      cause: $("s1-rev-cause")?.value || "",
      note: $("s1-rev-note")?.value || "",
    };
    const pl = $("s1-plan");
    if (pl) ST.plan = pl.value;
  }
}

async function saveDraft(silent = false) {
  collectDraftFromDom();
  ST = await api("/save", "POST", {
    step: STEP,
    point: ST.point,
    per_capita: ST.per_capita,
    diversion: ST.diversion,
    probe: ST.probe,
    device_tier: ST.device_tier,
    staff: ST.staff,
    promo: ST.promo,
    ad: ST.ad,
    fee: ST.fee,
    finance_mode: ST.finance_mode,
    growth: ST.growth,
    canvas: ST.canvas,
    plan: ST.plan,
    my_breakeven: ST.my_breakeven,
    risks: ST.risks,
    review: ST.review,
  });
  $("s1-save-hint").textContent = "已保存 " + new Date().toLocaleTimeString("zh-CN", { hour12: false });
  if (!silent) toast("草稿已保存");
}

function bindStepEvents() {
  document.querySelectorAll("[data-next-step]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await saveDraft(true);
        STEP = Number(btn.dataset.nextStep);
        ST.step = STEP;
        render();
        window.scrollTo({ top: 0, behavior: "smooth" });
      } catch (e) { toast(e.message, true); }
    });
  });

  document.querySelectorAll("[data-pick-point]").forEach((el) => {
    el.addEventListener("click", async () => {
      const picked = el.dataset.pickPoint;
      ST.point = picked;
      if (COMPARE_PT === picked) COMPARE_PT = picked === "A" ? "D" : "A";
      render();
      try { await saveDraft(true); } catch (e) { toast(e.message, true); }
    });
    el.addEventListener("mouseenter", () => {
      const k = el.dataset.pickPoint;
      HOVER_PT = k;
      const callout = $("s1-sandbox-callout");
      if (callout) callout.innerHTML = renderSandboxCallout(k);
      document.querySelectorAll(".campus-card").forEach((c) => {
        c.classList.toggle("is-hover-sync", c.dataset.pickPoint === k);
      });
    });
    el.addEventListener("mouseleave", () => {
      HOVER_PT = null;
      const callout = $("s1-sandbox-callout");
      if (callout) callout.innerHTML = renderSandboxCallout(ST.point || "D");
      document.querySelectorAll(".campus-card").forEach((c) => c.classList.remove("is-hover-sync"));
    });
  });

  document.querySelectorAll("[data-radar-cmp]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const k = btn.dataset.radarCmp;
      if (k === ST.point) return;
      COMPARE_PT = COMPARE_PT === k ? null : k;
      render();
    });
  });

  document.querySelectorAll("[data-view-intel]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        ST = await api("/intel/view", "POST", { key: btn.dataset.viewIntel });
        toast("已解锁情报卡");
        render();
      } catch (e) { toast(e.message, true); }
    });
  });

  document.querySelectorAll("[data-judge-level], [data-judge-kind], [data-judge-reason]").forEach((el) => {
    el.addEventListener("change", async () => {
      const key = el.dataset.judgeLevel || el.dataset.judgeKind || el.dataset.judgeReason;
      const level = document.querySelector(`[data-judge-level="${key}"]`)?.value || "";
      const kind = document.querySelector(`[data-judge-kind="${key}"]`)?.value || "";
      const reason = document.querySelector(`[data-judge-reason="${key}"]`)?.value || "";
      try {
        ST = await api("/intel/judge", "POST", { key, level, kind, reason });
        $("s1-save-hint").textContent = "情报标注已保存";
      } catch (e) { toast(e.message, true); }
    });
  });

  document.querySelectorAll("[data-growth-choice]").forEach((btn) => {
    btn.addEventListener("click", () => {
      collectDraftFromDom();
      ST.growth = { ...(ST.growth || {}), choice: btn.dataset.growthChoice };
      render();
    });
  });

  const pc = $("s1-pc");
  if (pc) pc.addEventListener("input", () => { $("lbl-pc").textContent = pc.value; });
  const dv = $("s1-dv");
  if (dv) dv.addEventListener("input", () => { $("lbl-dv").textContent = dv.value + "%"; });

  const simBtn = $("btn-s1-sim");
  if (simBtn) {
    simBtn.addEventListener("click", async () => {
      collectDraftFromDom();
      simBtn.disabled = true;
      try {
        ST = await api("/simulate", "POST", {
          point: ST.point,
          per_capita: ST.per_capita,
          diversion: ST.diversion,
          probe: ST.probe,
          device_tier: ST.device_tier,
          staff: ST.staff,
          promo: ST.promo,
          ad: ST.ad,
          fee: ST.fee,
          finance_mode: ST.finance_mode,
        });
        JUST_SIM = true;
        toast("沙盘推演已完成");
        render();
        JUST_SIM = false;
      } catch (e) { toast(e.message, true); simBtn.disabled = false; }
    });
  }

  const negoBtn = $("btn-s1-nego");
  if (negoBtn) {
    negoBtn.addEventListener("click", async () => {
      const msg = ($("s1-nego-msg")?.value || "").trim();
      const role = $("s1-nego-role")?.value || "courier";
      if (!msg) return toast("请输入谈判话术", true);
      negoBtn.disabled = true;
      try {
        ST = await api("/negotiate", "POST", { role, message: msg });
        toast("收到对方回应");
        render();
      } catch (e) { toast(e.message, true); negoBtn.disabled = false; }
    });
  }

  const tplBtn = $("btn-s1-tpl");
  if (tplBtn) {
    tplBtn.addEventListener("click", () => {
      const pl = $("s1-plan");
      if (pl && !pl.value.trim()) {
        pl.value = CFG.plan_template || "";
        ST.plan = pl.value;
        toast("已填入商业计划书框架");
      } else if (pl) {
        pl.value = pl.value + "\n\n" + (CFG.plan_template || "");
        ST.plan = pl.value;
      }
    });
  }

  const doScore = async () => {
    collectDraftFromDom();
    try {
      ST = await api("/score", "POST", {
        canvas: ST.canvas,
        plan: ST.plan,
        my_breakeven: ST.my_breakeven,
        risks: ST.risks,
        growth: ST.growth,
        review: ST.review,
        probe: ST.probe,
      });
      STEP = 6;
      toast("综合评审已生成");
      render();
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (e) { toast(e.message, true); }
  };
  if ($("btn-s1-score")) $("btn-s1-score").addEventListener("click", doScore);
  if ($("btn-s1-score-now")) $("btn-s1-score-now").addEventListener("click", doScore);

  const expBtn = $("btn-s1-export");
  if (expBtn) {
    expBtn.addEventListener("click", () => {
      const blob = new Blob([JSON.stringify(ST.profile || {}, null, 2)], { type: "application/json" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "stage1-venture-profile.json";
      a.click();
    });
  }
}

function snapshotRadar() {
  const snap = new Map();
  document.querySelectorAll(".radar-svg-box [data-radar]").forEach((el) => {
    const cs = getComputedStyle(el);
    if (el.classList.contains("radar-dot")) {
      snap.set(el.dataset.radar, { cx: cs.cx, cy: cs.cy });
    } else {
      let d = cs.getPropertyValue("d");
      if (!d || d === "none") d = 'path("' + el.getAttribute("d") + '")';
      snap.set(el.dataset.radar, { d });
    }
  });
  return snap;
}

function transitionRadar(previous) {
  if (!previous || !previous.size) return;
  if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const els = [...document.querySelectorAll(".radar-svg-box [data-radar]")];
  els.forEach((el) => {
    const prev = previous.get(el.dataset.radar);
    el.style.transition = "none";
    if (!prev) {
      el.style.opacity = "0";
      return;
    }
    if (prev.d) {
      el.style.setProperty("d", prev.d);
    } else {
      el.style.setProperty("cx", prev.cx);
      el.style.setProperty("cy", prev.cy);
    }
  });
  if (!els.length) return;
  void els[0].getBoundingClientRect();
  requestAnimationFrame(() => {
    els.forEach((el) => {
      el.style.transition = "";
      el.style.removeProperty("d");
      el.style.removeProperty("cx");
      el.style.removeProperty("cy");
      el.style.opacity = "";
    });
  });
}

function render() {
  const previousRadar = snapshotRadar();
  syncMood();
  renderTabs();
  const views = { 1: renderStep1, 2: renderStep2, 3: renderStep3, 4: renderStep4, 5: renderStep5, 6: renderStep6 };
  $("s1-view").innerHTML = (views[STEP] || renderStep1)();
  bindStepEvents();
  transitionRadar(previousRadar);
}

initRainAmbiance("calm");

async function init() {
  const sess = await fetch("/api/auth/session", { credentials: "include" }).then((r) => r.json()).catch(() => ({}));
  if (!sess.authenticated) {
    $("s1-auth-gate").hidden = false;
    return;
  }
  try {
    [CFG, ST] = await Promise.all([api("/config"), api("/state")]);
    STEP = Number(ST.step) || 1;
    COMPARE_PT = ST.point === "A" ? "D" : "A";
    $("s1-root").hidden = false;
    render();
  } catch (e) {
    toast(e.message, true);
  }
}

$("btn-s1-save").addEventListener("click", () => saveDraft(false).catch((e) => toast(e.message, true)));
$("btn-s1-reset").addEventListener("click", async () => {
  if (!confirm("确定清空阶段一全部进度并重新开始？")) return;
  try {
    ST = await api("/reset", "POST");
    STEP = 1;
    toast("已重置阶段一");
    render();
  } catch (e) { toast(e.message, true); }
});

init();
