/* 阶段四 · 长期战略评估 自研暗色交互工作台 */
import { initRainAmbiance, setMood, choiceCheck } from "/stages-fx.js?v=20261229g";
const API = "/api/station/stage4";
let CFG = null;
let ST = null;
let PREV = null;
let TAB = "setup";
let STOP_LOSS = 10;

function computeComboCashflow() {
  const tbl = PREV && PREV.table;
  if (!tbl) return null;
  const nw = normWeights(ST.weights || {});
  let low = 0, exp = 0, high = 0;
  CFG.strategy_list.forEach((k) => {
    const r = tbl[k];
    if (!r) return;
    const w = (nw[k] || 0) / 100;
    low += w * Number(r.low || 0);
    exp += w * Number(r.expect || 0);
    high += w * Number(r.high || 0);
  });
  return {
    low: Number(low.toFixed(2)),
    exp: Number(exp.toFixed(2)),
    high: Number(high.toFixed(2)),
  };
}

function syncMood() {
  const c = computeComboCashflow();
  if (ST && ST.scenario === "压力") { setMood("alert"); return; }
  if (c && (c.low < STOP_LOSS || c.exp < STOP_LOSS)) { setMood("alert"); return; }
  if (c && c.exp > STOP_LOSS * 1.4 && ST && ST.scenario !== "保守") { setMood("warm"); return; }
  setMood("calm");
}

function renderFanChartInner() {
  const c = computeComboCashflow();
  if (!c) return '<div class="empty-note">调整基线或情景后显示 3 年现金流置信带。</div>';

  // 4 个节点：Y0 -> Y1 -> Y2 -> Y3（置信带随年份自然发散）
  const lowPts = [0, c.low * 0.28, c.low * 0.62, c.low];
  const expPts = [0, c.exp * 0.30, c.exp * 0.64, c.exp];
  const highPts = [0, c.high * 0.32, c.high * 0.66, c.high];

  const allVals = [...lowPts, ...expPts, ...highPts, STOP_LOSS, 0];
  let minV = Math.min(...allVals);
  let maxV = Math.max(...allVals);
  if (maxV - minV < 10) { maxV += 6; minV -= 4; }
  const pad = (maxV - minV) * 0.14;
  minV -= pad;
  maxV += pad;

  const W = 520, H = 276;
  const padL = 52, padR = 100, padT = 22, padB = 36;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const xAt = (i) => padL + (i / 3) * plotW;
  const yAt = (v) => padT + ((maxV - v) / (maxV - minV)) * plotH;

  const pathOf = (arr) => arr.map((v, i) => (i === 0 ? "M " : "L ") + xAt(i).toFixed(1) + " " + yAt(v).toFixed(1)).join(" ");
  const bandPts = [
    ...highPts.map((v, i) => xAt(i).toFixed(1) + "," + yAt(v).toFixed(1)),
    ...lowPts.slice().reverse().map((v, i) => xAt(3 - i).toFixed(1) + "," + yAt(v).toFixed(1)),
  ].join(" ");

  const slY = yAt(STOP_LOSS);
  const expBreach = c.exp < STOP_LOSS;
  const lowBreach = c.low < STOP_LOSS;
  const expCol = expBreach ? "#f06d6d" : "#4fd1a5";

  // Y 轴参考网格线（3 条）
  const ticks = [maxV - pad * 0.6, (maxV + minV) / 2, minV + pad * 0.6];
  const gridSvg = ticks.map((v) => {
    const y = yAt(v);
    return '<line x1="' + padL + '" y1="' + y.toFixed(1) + '" x2="' + (W - padR) + '" y2="' + y.toFixed(1) + '" stroke="rgba(255,255,255,0.10)" stroke-width="1"/>'
      + '<text x="' + (padL - 8) + '" y="' + (y + 4.5).toFixed(1) + '" text-anchor="end" fill="#c8d4dc" font-size="14" font-family="var(--font-mono)">' + v.toFixed(0) + '</text>';
  }).join("");

  const xLabels = ["期初 Y0", "第 1 年", "第 2 年", "第 3 年"].map((lbl, i) =>
    '<text x="' + xAt(i).toFixed(1) + '" y="' + (H - 8) + '" text-anchor="middle" fill="#d0dbe1" font-size="14">' + lbl + '</text>'
  ).join("");

  const breachZone = (lowBreach || expBreach)
    ? '<rect x="' + padL + '" y="' + slY.toFixed(1) + '" width="' + plotW + '" height="' + Math.max(0, (H - padB) - slY).toFixed(1) + '" fill="rgba(240,109,109,0.11)"/>'
    : "";

  const alertHtml = expBreach
    ? '<div class="fanchart-alert is-danger"><span>严重预警：组合期望现金流（' + c.exp + ' 万）跌破止损线（' + STOP_LOSS + ' 万）</span><span>请调仓控险</span></div>'
    : (lowBreach
      ? '<div class="fanchart-alert is-warn"><span>风险提示：悲观路径（' + c.low + ' 万）触及止损警戒线（' + STOP_LOSS + ' 万）</span><span>注意下行缓冲</span></div>'
      : '<div class="fanchart-alert is-safe"><span>安全垫充足：悲观路径（' + c.low + ' 万）仍高于止损线（' + STOP_LOSS + ' 万）</span><span>抗风险稳健</span></div>');

  const endLabels = [
    { anchor: slY, text: "止损 " + STOP_LOSS + "万", color: "#ffaaa3", weight: 600 },
    { anchor: yAt(c.high), text: "高 " + c.high, color: "#96efd0", weight: 500 },
    { anchor: yAt(c.exp), text: "期 " + c.exp, color: expCol, weight: 700 },
    { anchor: yAt(c.low), text: "低 " + c.low, color: lowBreach ? "#ffaaa3" : "#b0d5fa", weight: 500 },
  ].map((l) => ({ ...l, y: l.anchor })).sort((p, q) => p.y - q.y);

  const labelGap = 21;
  for (let i = 0; i < endLabels.length; i++) {
    endLabels[i].y = Math.max(endLabels[i].y, i === 0 ? padT : endLabels[i - 1].y + labelGap);
  }
  for (let i = endLabels.length - 1; i >= 0; i--) {
    endLabels[i].y = Math.min(endLabels[i].y, i === endLabels.length - 1 ? H - padB : endLabels[i + 1].y - labelGap);
  }
  const endLabelsSvg = endLabels.map((l) =>
    (Math.abs(l.y - l.anchor) > 2
      ? '<path d="M ' + (W - padR + 1) + ' ' + l.anchor.toFixed(1) + ' L ' + (W - padR + 6) + ' ' + l.y.toFixed(1) + '" fill="none" stroke="' + l.color + '" stroke-opacity="0.65" stroke-width="1"/>'
      : "")
    + '<text x="' + (W - padR + 8) + '" y="' + (l.y + 4.5).toFixed(1) + '" fill="' + l.color + '" font-size="14" font-weight="' + l.weight + '" style="font-variant-numeric:tabular-nums">' + esc(l.text) + '</text>'
  ).join("");

  const hoverData = { W, H, padL, padR, padT, padB, lowPts, expPts, highPts, minV, maxV, stop: STOP_LOSS, expCol };

  return '<div class="fanchart-wrap ' + ((lowBreach || expBreach) ? "is-breach" : "") + '">'
    + '<div class="fanchart-bar">'
    + '<span><strong>3 年现金流置信带（万元）</strong> · 悲观 ' + c.low + ' / 期望 ' + c.exp + ' / 乐观 ' + c.high + '</span>'
    + '<label class="stoploss-ctrl"><span>CRO 止损线</span><input type="number" id="s4-stoploss-input" step="1" value="' + STOP_LOSS + '" aria-label="CRO 止损警戒线（万元）"><span>万</span></label>'
    + '</div>'
    + '<div class="fanchart-plot"><svg class="fanchart-svg" tabindex="0" data-chart="' + esc(JSON.stringify(hoverData)) + '" viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="三年现金流置信带折线图">'
    + '<defs><linearGradient id="fanFill" x1="0" y1="0" x2="0" y2="1">'
    + '<stop offset="0%" stop-color="' + (expBreach ? "#f06d6d" : "#4fd1a5") + '" stop-opacity="0.28"/>'
    + '<stop offset="100%" stop-color="' + (expBreach ? "#f06d6d" : "#4fd1a5") + '" stop-opacity="0.06"/>'
    + '</linearGradient></defs>'
    + gridSvg
    + breachZone
    + '<polygon points="' + bandPts + '" fill="url(#fanFill)"/>'
    + '<path d="' + pathOf(highPts) + '" fill="none" stroke="rgba(111,227,186,0.52)" stroke-width="1.5" stroke-dasharray="4 3"/>'
    + '<path d="' + pathOf(lowPts) + '" fill="none" stroke="' + (lowBreach ? "rgba(240,109,109,0.75)" : "rgba(122,184,245,0.55)") + '" stroke-width="1.5" stroke-dasharray="4 3"/>'
    + '<line x1="' + padL + '" y1="' + slY.toFixed(1) + '" x2="' + (W - padR) + '" y2="' + slY.toFixed(1) + '" stroke="#f06d6d" stroke-width="1.7" stroke-dasharray="6 4"/>'
    + '<path d="' + pathOf(expPts) + '" fill="none" stroke="' + expCol + '" stroke-width="2.6" stroke-linecap="round"/>'
    + expPts.map((v, i) => '<circle cx="' + xAt(i).toFixed(1) + '" cy="' + yAt(v).toFixed(1) + '" r="' + (i === 3 ? 4.5 : 3) + '" fill="' + expCol + '" stroke="#0b1016" stroke-width="1.5"/>').join("")
    + endLabelsSvg
    + xLabels
    + '<g class="fanchart-hover" visibility="hidden" pointer-events="none">'
    + '<line class="fanchart-crosshair" x1="0" x2="0" y1="' + padT + '" y2="' + (H - padB) + '" stroke="#e5edf2" stroke-opacity="0.7" stroke-width="1" stroke-dasharray="3 3"/>'
    + '<circle class="fh-high" r="3.8" fill="#96efd0" stroke="#0b1016" stroke-width="1.5"/>'
    + '<circle class="fh-low" r="3.8" fill="#b0d5fa" stroke="#0b1016" stroke-width="1.5"/>'
    + '<circle class="fh-exp" r="4.8" fill="' + expCol + '" stroke="#0b1016" stroke-width="1.5"/>'
    + '</g>'
    + '</svg>'
    + '<div class="fanchart-tooltip" role="tooltip" hidden></div></div>'
    + alertHtml
    + '</div>';
}

function updateLiveFanChart() {
  const host = $("s4-fanchart-host");
  if (host) {
    host.innerHTML = renderFanChartInner();
    bindStopLossInput();
  }
  const c = computeComboCashflow();
  const expEl = $("s4-exp-combo");
  if (expEl && c) expEl.textContent = c.exp + " 万";
  syncMood();
}

function bindFanChartHover() {
  const svg = document.querySelector("#s4-fanchart-host .fanchart-svg");
  if (!svg || !svg.dataset.chart) return;
  const d = JSON.parse(svg.dataset.chart);
  const plot = svg.parentElement;
  const tip = plot.querySelector(".fanchart-tooltip");
  const hover = svg.querySelector(".fanchart-hover");
  const cross = svg.querySelector(".fanchart-crosshair");
  let current = 0;

  const fmt = (v) => Number(v).toFixed(2).replace(/\.?0+$/, "") || "0";
  const signed = (v) => (v > 0 ? "+" : "") + fmt(v);
  const gapText = (v) => {
    const diff = Number((v - d.stop).toFixed(2));
    const cls = diff < 0 ? "is-bad" : "is-good";
    return '<b class="' + cls + '">' + signed(diff) + ' 万</b>';
  };
  const yAt = (v) => d.padT + ((d.maxV - v) / (d.maxV - d.minV)) * (d.H - d.padT - d.padB);

  const show = (i) => {
    current = i;
    const x = d.padL + (i / 3) * (d.W - d.padL - d.padR);
    cross.setAttribute("x1", x.toFixed(1));
    cross.setAttribute("x2", x.toFixed(1));
    [["fh-high", d.highPts], ["fh-low", d.lowPts], ["fh-exp", d.expPts]].forEach(([cls, pts]) => {
      const dot = hover.querySelector("." + cls);
      dot.setAttribute("cx", String(x.toFixed(1)));
      dot.setAttribute("cy", String(yAt(pts[i]).toFixed(1)));
    });
    hover.setAttribute("visibility", "visible");

    const years = ["期初 Y0", "第 1 年", "第 2 年", "第 3 年"];
    const low = d.lowPts[i], exp = d.expPts[i], high = d.highPts[i];
    tip.innerHTML = '<div class="fht-title">' + years[i] + '</div>'
      + '<div><span>高值</span><b>' + fmt(high) + ' 万</b></div>'
      + '<div><span>期望</span><b>' + fmt(exp) + ' 万</b></div>'
      + '<div><span>低值</span><b>' + fmt(low) + ' 万</b></div>'
      + '<div class="fht-sep"><span>CRO 止损线</span><b>' + esc(d.stop) + ' 万</b></div>'
      + '<div><span>期望距止损</span>' + gapText(exp) + '</div>'
      + '<div><span>低值距止损</span>' + gapText(low) + '</div>';
    tip.hidden = false;
    tip.classList.add("is-visible");

    const matrix = svg.getScreenCTM();
    if (!matrix) return;
    const pr = plot.getBoundingClientRect();
    const px = matrix.a * x + matrix.c * yAt(exp) + matrix.e - pr.left;
    const tw = tip.offsetWidth;
    const th = tip.offsetHeight;
    let left = i >= 2 ? px - tw - 12 : px + 12;
    left = Math.max(4, Math.min(left, pr.width - tw - 4));
    const top = Math.max(4, Math.min(8, pr.height - th - 4));
    tip.style.left = left + "px";
    tip.style.top = top + "px";
  };
  const hide = () => {
    tip.hidden = true;
    tip.classList.remove("is-visible");
    hover.setAttribute("visibility", "hidden");
  };
  const fromPointer = (ev) => {
    const matrix = svg.getScreenCTM();
    if (!matrix) return;
    const pt = svg.createSVGPoint();
    pt.x = ev.clientX;
    pt.y = ev.clientY;
    const loc = pt.matrixTransform(matrix.inverse());
    const ratio = (loc.x - d.padL) / (d.W - d.padL - d.padR);
    show(Math.max(0, Math.min(3, Math.round(ratio * 3))));
  };
  svg.addEventListener("pointermove", fromPointer);
  svg.addEventListener("pointerdown", fromPointer);
  svg.addEventListener("pointerleave", hide);
  svg.addEventListener("focus", () => show(current));
  svg.addEventListener("blur", hide);
  svg.addEventListener("keydown", (ev) => {
    if (ev.key === "ArrowRight" || ev.key === "ArrowLeft") {
      ev.preventDefault();
      show(Math.max(0, Math.min(3, current + (ev.key === "ArrowRight" ? 1 : -1))));
    } else if (ev.key === "Escape") {
      hide();
    }
  });
}

function bindStopLossInput() {
  bindFanChartHover();
  const sl = $("s4-stoploss-input");
  if (!sl) return;
  sl.addEventListener("change", () => {
    const v = Number(sl.value);
    if (Number.isFinite(v)) {
      STOP_LOSS = v;
      updateLiveFanChart();
    }
  });
}

const $ = (id) => document.getElementById(id);

function esc(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function toast(msg, isErr = false) {
  const el = $("s4-toast");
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

function normWeights(w) {
  const list = CFG.strategy_list;
  const raw = list.map((k) => Math.max(0, Number(w[k] || 0)));
  const sum = raw.reduce((a, b) => a + b, 0);
  const out = {};
  if (sum <= 0) {
    list.forEach((k) => { out[k] = 25; });
    return out;
  }
  let acc = 0;
  list.forEach((k, idx) => {
    if (idx === list.length - 1) out[k] = Math.max(0, 100 - acc);
    else {
      out[k] = Math.round((raw[idx] / sum) * 100);
      acc += out[k];
    }
  });
  return out;
}

async function refreshPreview() {
  try {
    PREV = await api("/preview", "POST", {
      baseline: ST.baseline,
      scenario: ST.scenario,
      weights: ST.weights,
    });
  } catch (_) {}
}

function renderTabs() {
  const tabs = [
    { key: "setup", num: "01", label: "基线与情景" },
    { key: "alloc", num: "02", label: "筹码配置与结算" + (ST.settled ? " · 已锁定" : "") },
    { key: "result", num: "03", label: "反事实与灵敏度" },
    { key: "review", num: "04", label: "复盘、知识点卡与评分" + (ST.score ? " (" + ST.score.total + ")" : "") },
  ];
  $("s4-tabs").innerHTML = tabs.map((t) =>
    `<button type="button" class="stage-tab ${TAB === t.key ? "is-active" : ""}" data-tab="${t.key}">
      <span class="stage-tab-num">${t.num}</span><span>${esc(t.label)}</span>
    </button>`
  ).join("");
  $("s4-tabs").querySelectorAll("[data-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      collectDom();
      TAB = btn.dataset.tab;
      render();
    });
  });
}

function renderSetup() {
  const b = ST.baseline;
  const roles = (CFG.roles || []).map((r) =>
    `<div class="role-chip"><div class="kpi-label">${esc(r.title)}</div><div class="kpi-sub">${esc(r.desc)}</div></div>`
  ).join("");

  const fields = Object.entries(CFG.baseline_fields).map(([k, f]) => `<div class="s-field slider-card">
    <label><span>${esc(f.label)}</span><strong id="lbl-b-${k}">${b[k]}</strong></label>
    <input type="range" class="s-range" data-base-field="${k}" min="${f.min}" max="${f.max}" step="${f.step}" value="${b[k]}">
  </div>`).join("");

  const scCards = Object.entries(CFG.scenarios).map(([k, s]) => {
    const sel = ST.scenario === k;
    return `<button type="button" class="choice-card ${sel ? "is-selected" : ""}" data-pick-sc="${esc(k)}">
      <div class="choice-title"><span class="choice-title-main"><span>${esc(k)}情景</span>${choiceCheck(sel)}</span><span class="s-tag s-tag-accent">收入×${s.rev_mult} · 成本×${s.cost_mult}</span></div>
      <div class="choice-desc">${esc(s.event)}</div>
      <div class="kpi-sub" style="margin-top:8px;color:var(--stage-ring)">${esc(s.hint)}</div>
    </button>`;
  }).join("");

  const b3 = PREV?.base3;
  return `
  <section class="s-panel">
    <div class="s-panel-head">
      <h2>四人战略分工</h2>
      <span class="s-panel-note">决策视野：${CFG.horizon_years} 年 · 扩张服务分门槛 ${CFG.expansion_service_min} 分</span>
    </div>
    <div class="role-bar">${roles}</div>
  </section>

  <div class="s-split">
  <div class="s-col">
    <section class="s-panel">
      <div class="s-panel-head">
        <h3>驿站经营基线</h3>
        ${ST.stage2_available ? '<button type="button" class="s-btn s-btn-primary" id="btn-s4-from-s2">衔接阶段二基线</button>' : ""}
      </div>
      <div class="s-field">
        <label><span>小组 / 驿站名称</span></label>
        <input class="s-input" id="s4-team-name" value="${esc(ST.team_name || "")}" placeholder="填写小组名称">
      </div>
      <div class="slider-grid">${fields}</div>
      ${b3 ? `<div class="kpi-grid kpi-grid-2" style="margin-top:14px">
        <div class="kpi-card"><div class="kpi-label">情景年利润</div><div class="kpi-val ${b3.annual >= 0 ? "kpi-ok" : "kpi-bad"}">${Number(b3.annual).toFixed(2)} 万</div></div>
        <div class="kpi-card"><div class="kpi-label">基线 3 年现金流</div><div class="kpi-val">${Number(b3.three).toFixed(2)} 万</div></div>
      </div>` : ""}
    </section>

    <section class="s-panel">
      <div class="s-panel-head">
        <h3>外部情景卡（三选一）</h3>
        <span class="s-panel-note">当前已选：${esc(ST.scenario)}</span>
      </div>
      <div class="scenario-grid">${scCards}</div>
    </section>
  </div>

  <aside class="s-col s-sticky">
    <section class="s-panel">
      <div class="s-panel-head">
        <h3>三年现金流置信带与止损线</h3>
        <span class="s-tag s-tag-accent">实时联动 · ${esc(ST.scenario)}情景</span>
      </div>
      <div id="s4-fanchart-host">${renderFanChartInner()}</div>
      <div class="side-stat" style="margin-top:8px"><span>组合期望 3 年现金流</span><strong id="s4-exp-combo">${PREV ? PREV.expected_combo + " 万" : "-"}</strong></div>
    </section>
    <section class="s-panel">
      <div class="s-panel-head">
        <h3>四套战略筹码配比</h3>
        <span class="s-panel-note">自动归一 100%</span>
      </div>
      ${renderWeightSliders()}
    </section>
    <section class="s-panel">
      <div class="s-panel-head">
        <h3>单策略 3 年现金流区间</h3>
        <span class="s-panel-note">万元 · 悲观 / 期望 / 乐观</span>
      </div>
      ${renderCashBars()}
      <div class="s-actions">
        <button type="button" class="s-btn" data-go="alloc">展开筹码配置与结算</button>
        <button type="button" class="s-btn s-btn-primary" id="btn-s4-settle">锁定筹码并执行 3 年结算</button>
      </div>
    </section>
  </aside>
  </div>`;
}

function renderWeightSliders() {
  const nw = normWeights(ST.weights || {});
  return CFG.strategy_list.map((k) => {
    const info = CFG.strategies[k];
    return `<div class="weight-row">
      <div><strong>${esc(k)}</strong><div style="font-size:12px;color:var(--s-muted)">投入 ${info.invest} 万</div></div>
      <input type="range" class="s-range" data-w="${esc(k)}" min="0" max="100" step="5" value="${ST.weights[k] ?? 25}" aria-label="${esc(k)}权重">
      <div class="weight-pct" id="pct-${esc(k)}">${nw[k]}%</div>
    </div>`;
  }).join("");
}

function renderCashBars() {
  const tbl = PREV && PREV.table;
  if (!tbl) return '<div class="empty-note">调整基线或情景后显示现金流区间。</div>';
  const nw = normWeights(ST.weights || {});
  const vals = [];
  CFG.strategy_list.forEach((k) => { const r = tbl[k]; if (r) vals.push(Number(r.low), Number(r.high), Number(r.expect)); });
  let lo = Math.min(0, ...vals);
  let hi = Math.max(0, ...vals);
  if (hi - lo < 1) hi = lo + 1;
  const pad = (hi - lo) * 0.06;
  lo -= pad; hi += pad;
  const pos = (v) => ((v - lo) / (hi - lo)) * 100;
  const rows = CFG.strategy_list.map((k) => {
    const r = tbl[k];
    if (!r) return "";
    const a = pos(Math.min(Number(r.low), Number(r.high)));
    const b = pos(Math.max(Number(r.low), Number(r.high)));
    return `<div class="cf-row">
      <div class="cf-name">${esc(k)}<div style="font-size:11.5px;color:var(--s-muted);font-weight:400">${nw[k]}%</div></div>
      <div class="cf-track">
        ${lo < 0 ? `<span class="cf-neg" style="left:${pos(0).toFixed(1)}%"></span>` : ""}
        <span class="cf-range" style="left:${a.toFixed(1)}%;width:${Math.max(1.5, b - a).toFixed(1)}%"></span>
        <span class="cf-expect" style="left:${pos(Number(r.expect)).toFixed(1)}%"></span>
      </div>
      <div class="cf-meta"><span>悲观 ${Number(r.low).toFixed(1)}</span><span>期望 ${Number(r.expect).toFixed(1)}</span><span>乐观 ${Number(r.high).toFixed(1)}</span></div>
    </div>`;
  }).join("");
  return `<div class="cf-bars">${rows}</div>
    <div class="cf-legend"><span><i></i>悲观至乐观区间</span><span><i class="dot"></i>期望值</span>${lo < 0 ? "<span>红线为 0</span>" : ""}</div>`;
}

function renderAlloc() {
  const nw = normWeights(ST.weights || {});
  const tbl = PREV?.table || {};
  const sliders = CFG.strategy_list.map((k) => {
    const info = CFG.strategies[k];
    return `<div class="weight-row">
      <div><strong>${esc(k)}</strong><div style="font-size:11.5px;color:var(--on-dark-faint)">投入 ${info.invest} 万</div></div>
      <input type="range" class="s-range" data-w="${esc(k)}" min="0" max="100" step="5" value="${ST.weights[k] ?? 25}">
      <div class="weight-pct" id="pct-${esc(k)}">${nw[k]}%</div>
    </div>`;
  }).join("");

  const stratRows = CFG.strategy_list.map((k) => {
    const info = CFG.strategies[k];
    const row = tbl[k];
    return `<tr>
      <td><strong>${esc(k)}</strong><div style="font-size:12px;color:var(--on-dark-faint)">${esc(info.desc)}</div></td>
      <td class="num">${nw[k]}%</td>
      <td class="num">${row ? Number(row.low).toFixed(1) : "-"}</td>
      <td class="num">${row ? Number(row.expect).toFixed(1) : "-"}</td>
      <td class="num">${row ? Number(row.high).toFixed(1) : "-"}</td>
      <td class="num">${row ? (Number(row.risk) * 100).toFixed(0) + "%" : "-"}</td>
    </tr>`;
  }).join("");

  return `
  <div class="s-workbench">
    <section class="s-panel">
      <div class="s-panel-head">
        <h2>四套战略筹码配比（自动归一化为 100%）</h2>
        <span class="s-tag s-tag-accent">情景：${esc(ST.scenario)}</span>
      </div>
      ${renderWeightSliders()}
      <div class="s-grid-2" style="margin-top:14px">
        <div class="s-field">
          <label><span>CFO 事前手算：组合预期 3 年现金流（万元）</span></label>
          <input type="number" step="0.1" class="s-input" id="s4-my-cash" value="${ST.my_cash ?? ""}" placeholder="例如：28.5">
        </div>
        <div class="s-field">
          <label><span>课堂统一随机种子（确保全班同分位可复现）</span></label>
          <input type="number" class="s-input" id="s4-seed" value="${ST.seed ?? CFG.seed_default}">
        </div>
      </div>
      <div style="display:flex;justify-content:space-between;gap:10px;margin-top:10px">
        <button type="button" class="s-btn" data-go="setup">&larr; 返回基线</button>
        <button type="button" class="s-btn s-btn-primary" id="btn-s4-settle">锁定筹码并执行 3 年结算</button>
      </div>
    </section>

    <div class="s-col">
    <section class="s-panel">
      <div class="s-panel-head">
        <h3>三年现金流置信带与止损线</h3>
        <span class="s-panel-note">组合期望：<strong id="s4-exp-combo">${PREV ? PREV.expected_combo + " 万" : "-"}</strong></span>
      </div>
      <div id="s4-fanchart-host">${renderFanChartInner()}</div>
    </section>
    <section class="s-panel">
      <div class="s-panel-head">
        <h3>单策略 3 年现金流区间预览（万元）</h3>
        <span class="s-panel-note">含风险系数对比</span>
      </div>
      <div class="s-table-wrap">
        <table class="s-table">
          <thead><tr><th>策略</th><th class="num">权重</th><th class="num">悲观</th><th class="num">期望</th><th class="num">乐观</th><th class="num">风险</th></tr></thead>
          <tbody>${stratRows}</tbody>
        </table>
      </div>
    </section>
    </div>
  </div>`;
}

function renderResult() {
  const s = ST.settled;
  const cf = ST.cf;
  if (!s || !cf) {
    return `<section class="s-panel">
      <div class="s-panel-head"><h2>结算与反事实对比</h2></div>
      <p style="font-size:14px;color:var(--on-dark-soft)">尚未锁定战略筹码。请先在第 2 步完成筹码配比并点击「锁定筹码并执行 3 年结算」。</p>
      <button type="button" class="s-btn s-btn-primary" data-go="alloc">前往配置筹码</button>
    </section>`;
  }

  const sensRows = Object.entries(s.sens || {}).map(([scName, val]) => {
    const v = typeof val === "object" ? (val.combo_adj ?? val.combo ?? JSON.stringify(val)) : val;
    const raw = typeof val === "object" && val.combo !== undefined ? Number(val.combo).toFixed(2) + " 万" : "-";
    return `<tr><td><strong>${esc(scName)}情景</strong></td><td class="num">${raw}</td><td class="num">${Number(v).toFixed(2)} 万</td></tr>`;
  }).join("");

  return `
  <section class="s-panel">
    <div class="s-panel-head">
      <h2>3 年现金流结算结果（情景：${esc(s.base3.scenario)} · 种子 ${s.seed}）</h2>
      <span class="s-tag s-tag-accent">抽样分位 u = ${Number(s.u).toFixed(3)}</span>
    </div>
    <div class="kpi-grid">
      <div class="kpi-card"><div class="kpi-label">组合名义现金流</div><div class="kpi-val">${Number(s.combo).toFixed(2)} 万</div><div class="kpi-sub">分散效应 +${Number(s.diversify || 0).toFixed(2)}</div></div>
      <div class="kpi-card"><div class="kpi-label">风险调整后现金流</div><div class="kpi-val kpi-ok">${Number(s.combo_adj).toFixed(2)} 万</div><div class="kpi-sub">组合综合风险 ${(Number(s.combo_risk) * 100).toFixed(1)}%</div></div>
      <div class="kpi-card"><div class="kpi-label">最优单一策略</div><div class="kpi-val">${esc(cf.best)}</div><div class="kpi-sub">${Number(cf.best_cash).toFixed(2)} 万元</div></div>
      <div class="kpi-card"><div class="kpi-label">与最优单一差距</div><div class="kpi-val ${cf.gap <= 2 ? "kpi-ok" : "kpi-warn"}">${Number(cf.gap).toFixed(2)} 万</div><div class="kpi-sub">风险调整后差 ${Number(cf.gap_risk_adj).toFixed(2)} 万</div></div>
    </div>
    <div class="s-grid-2">
      <div>
        <h3 style="margin:0 0 8px;font-size:14px;color:var(--on-dark)">同一随机分位下的反事实对比</h3>
        <div class="s-table-wrap">
          <table class="s-table">
            <thead><tr><th>策略</th><th class="num">你的权重</th><th class="num">单一押注 3 年现金流</th></tr></thead>
            <tbody>
              ${CFG.strategy_list.map((k) => `<tr>
                <td><strong>${esc(k)}</strong>${cf.best === k ? ' <span class="s-tag s-tag-accent">最优单一</span>' : ""}</td>
                <td class="num">${s.weights[k]}%</td>
                <td class="num">${Number(cf.single[k]).toFixed(2)} 万</td>
              </tr>`).join("")}
            </tbody>
          </table>
        </div>
      </div>
      <div>
        <h3 style="margin:0 0 8px;font-size:14px;color:var(--on-dark)">三情景灵敏度矩阵（同一套筹码）</h3>
        <div class="s-table-wrap">
          <table class="s-table">
            <thead><tr><th>外部情景</th><th class="num">名义现金流</th><th class="num">风险调整后</th></tr></thead>
            <tbody>${sensRows}</tbody>
          </table>
        </div>
      </div>
    </div>
    <div style="margin-top:16px;display:flex;justify-content:flex-end">
      <button type="button" class="s-btn s-btn-primary" data-go="review">下一步：填写复盘、止损线与 SWOT/PEST &rarr;</button>
    </div>
  </section>`;
}

function renderReview() {
  const rev = ST.review || { cause: "", note: "", plan_b: "", stop_line: "" };
  const kc = CFG.knowledge_cards;
  const sc = ST.score;

  const cellInputs = (list, storeKey, minChars) => list.map((c) => {
    const val = (ST[storeKey] || {})[c.key] || "";
    return `<div class="s-field">
      <label><span>${esc(c.name || c.label || c.key)}${Number.isFinite(Number(c.max)) && c.max != null ? `（满分 ${Number(c.max)}）` : ""}</span><span class="s-panel-note">${val.trim().length} 字（建议 &ge; ${minChars} 字且含具体数字）</span></label>
      <textarea class="s-textarea" data-kc="${storeKey}:${c.key}" maxlength="${kc.char_limit}" placeholder="${esc(c.hint || "")}">${esc(val)}</textarea>
    </div>`;
  }).join("");

  return `
  ${sc ? `
  <section class="score-banner">
    <div>
      <div class="stage-kicker">Stage 04 Evaluation</div>
      <h2 style="margin:0 0 6px;color:var(--on-dark)">长期战略综合评分完成</h2>
      <p style="margin:0;font-size:13.5px;color:var(--on-dark-soft)">${esc(sc.comment || "")}</p>
    </div>
    <div style="text-align:right">
      <div class="score-big">${Number(sc.total).toFixed(1)}</div>
      <div class="s-panel-note">满分 100 分</div>
    </div>
  </section>

  <section class="s-panel">
    <div class="s-panel-head">
      <h3>评分明细</h3>
      <button type="button" class="s-btn" id="btn-s4-export">导出全量战略记录 JSON</button>
    </div>
    <div class="s-table-wrap">
      <table class="s-table">
        <thead><tr><th style="width:28%">维度</th><th class="num" style="width:14%">得分</th><th>评审依据</th></tr></thead>
        <tbody>
          ${(sc.items || []).map((it) => {
            const pct = it.max ? Math.min(100, Math.round((it.score / it.max) * 100)) : 0;
            return `<tr>
              <td><strong>${esc(it.name)}</strong><div class="score-bar-track"><div class="score-bar-fill" style="width:${pct}%"></div></div></td>
              <td class="num">${Number(it.score).toFixed(1)} / ${it.max}</td>
              <td>${esc(it.reason)}</td>
            </tr>`;
          }).join("")}
        </tbody>
      </table>
    </div>
    ${(sc.advice && sc.advice.length) ? `<h3 style="margin:14px 0 8px;font-size:14px;color:var(--on-dark)">改进建议</h3>
      <ul class="s-list">${sc.advice.map((a) => `<li>${esc(a)}</li>`).join("")}</ul>` : ""}
  </section>` : ""}

  <section class="s-panel">
    <div class="s-panel-head">
      <h2>战略复盘与风险官止损线（35 分）</h2>
      <span class="s-panel-note">归因 15 + 备选方案 10 + 止损线 10</span>
    </div>
    <div class="s-grid-2">
      <div class="s-field">
        <label><span>差距归因</span></label>
        <select class="s-select" id="s4-cause">
          <option value="">请选择主要原因</option>
          ${CFG.review_causes.map((c) => `<option value="${esc(c)}" ${rev.cause === c ? "selected" : ""}>${esc(c)}</option>`).join("")}
        </select>
      </div>
      <div class="s-field">
        <label><span>风险官止损线（必须带数字阈值与退出动作）</span></label>
        <input class="s-input" id="s4-stop" value="${esc(rev.stop_line || "")}" placeholder="例：现金低于 6 万元（6 个月固定成本）就立即停止扩张并退出">
      </div>
    </div>
    <div class="s-grid-2">
      <div class="s-field">
        <label><span>归因具体说明（具体到哪条筹码或哪项能力）</span></label>
        <textarea class="s-textarea" id="s4-note" placeholder="说明是哪条筹码配重偏了或服务分/负债约束没吃透（建议 &ge; 30 字）">${esc(rev.note || "")}</textarea>
      </div>
      <div class="s-field">
        <label><span>备选方案 Plan B（“如果……就……”条件动作）</span></label>
        <textarea class="s-textarea" id="s4-planb" placeholder="例：如果连续 2 个月现金流低于 1 万元，就立即停止扩张并转向还债与副业">${esc(rev.plan_b || "")}</textarea>
      </div>
    </div>
  </section>

  <section class="s-panel">
    <div class="s-panel-head">
      <h2>战略管理知识点卡（25 分：SWOT 10 + PEST 8 + 结论三问 7）</h2>
      <span class="s-panel-note">结合你的真实数字填写，避免空泛套话</span>
    </div>
    <h3 style="margin:0 0 10px;font-size:14px;color:var(--stage-ring)">SWOT 四格分析</h3>
    <div class="s-grid-2">${cellInputs(kc.swot, "swot", kc.swot_min)}</div>
    <h3 style="margin:14px 0 10px;font-size:14px;color:var(--stage-ring)">PEST 外部环境分析</h3>
    <div class="s-grid-2">${cellInputs(kc.pest, "pest", kc.pest_min)}</div>
    <h3 style="margin:14px 0 10px;font-size:14px;color:var(--stage-ring)">战略结论三问</h3>
    <div class="s-grid-3">${cellInputs(kc.concl, "concl", kc.q_min)}</div>
    <div style="display:flex;justify-content:space-between;margin-top:12px">
      <button type="button" class="s-btn" data-go="result">&larr; 返回结算结果</button>
      <button type="button" class="s-btn s-btn-primary" id="btn-s4-score">提交复盘并生成 100 分综合评分</button>
    </div>
  </section>`;
}

function collectDom() {
  if ($("s4-team-name")) ST.team_name = $("s4-team-name").value;
  document.querySelectorAll("[data-base-field]").forEach((el) => {
    ST.baseline[el.dataset.baseField] = Number(el.value);
  });
  document.querySelectorAll("[data-w]").forEach((el) => {
    ST.weights[el.dataset.w] = Number(el.value);
  });
  if ($("s4-my-cash")) ST.my_cash = $("s4-my-cash").value === "" ? null : Number($("s4-my-cash").value);
  if ($("s4-seed")) ST.seed = Number($("s4-seed").value || CFG.seed_default);
  if ($("s4-cause")) {
    ST.review = {
      cause: $("s4-cause").value,
      note: $("s4-note")?.value || "",
      plan_b: $("s4-planb")?.value || "",
      stop_line: $("s4-stop")?.value || "",
    };
  }
  document.querySelectorAll("[data-kc]").forEach((el) => {
    const [bucket, key] = el.dataset.kc.split(":");
    ST[bucket] = ST[bucket] || {};
    ST[bucket][key] = el.value;
  });
}

async function saveDraft(silent = false) {
  collectDom();
  ST = await api("/save", "POST", {
    team_name: ST.team_name,
    baseline: ST.baseline,
    scenario: ST.scenario,
    weights: ST.weights,
    seed: ST.seed,
    my_cash: ST.my_cash,
    review: ST.review,
    swot: ST.swot,
    pest: ST.pest,
    concl: ST.concl,
  });
  $("s4-save-hint").textContent = "已保存 " + new Date().toLocaleTimeString("zh-CN", { hour12: false });
  if (!silent) toast("草稿已保存");
}

function bindEvents() {
  document.querySelectorAll("[data-go]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      collectDom();
      TAB = btn.dataset.go;
      await refreshPreview();
      render();
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
  });

  document.querySelectorAll("[data-base-field]").forEach((el) => {
    el.addEventListener("input", () => {
      const k = el.dataset.baseField;
      ST.baseline[k] = Number(el.value);
      const lbl = $("lbl-b-" + k);
      if (lbl) lbl.textContent = el.value;
    });
    el.addEventListener("change", async () => {
      await refreshPreview();
      render();
    });
  });

  document.querySelectorAll("[data-pick-sc]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      collectDom();
      ST.scenario = btn.dataset.pickSc;
      await refreshPreview();
      render();
    });
  });

  if ($("btn-s4-from-s2")) {
    $("btn-s4-from-s2").addEventListener("click", async () => {
      try {
        ST = await api("/baseline-stage2", "POST");
        await refreshPreview();
        toast("已衔接阶段二基线");
        render();
      } catch (e) { toast(e.message, true); }
    });
  }

  document.querySelectorAll("[data-w]").forEach((el) => {
    el.addEventListener("input", () => {
      ST.weights[el.dataset.w] = Number(el.value);
      const nw = normWeights(ST.weights);
      CFG.strategy_list.forEach((k) => {
        const p = $("pct-" + k);
        if (p) p.textContent = nw[k] + "%";
      });
      updateLiveFanChart();
    });
    el.addEventListener("change", async () => {
      await refreshPreview();
      render();
    });
  });

  if ($("btn-s4-settle")) {
    $("btn-s4-settle").addEventListener("click", async () => {
      collectDom();
      try {
        ST = await api("/settle", "POST", {
          team_name: ST.team_name,
          baseline: ST.baseline,
          scenario: ST.scenario,
          weights: ST.weights,
          seed: ST.seed,
          my_cash: ST.my_cash,
        });
        TAB = "result";
        toast("3 年战略结算已完成");
        render();
        window.scrollTo({ top: 0, behavior: "smooth" });
      } catch (e) { toast(e.message, true); }
    });
  }

  if ($("btn-s4-score")) {
    $("btn-s4-score").addEventListener("click", async () => {
      collectDom();
      try {
        ST = await api("/score", "POST", {
          review: ST.review,
          swot: ST.swot,
          pest: ST.pest,
          concl: ST.concl,
          my_cash: ST.my_cash,
        });
        toast("综合评分已生成");
        render();
        window.scrollTo({ top: 0, behavior: "smooth" });
      } catch (e) { toast(e.message, true); }
    });
  }

  if ($("btn-s4-export")) {
    $("btn-s4-export").addEventListener("click", () => {
      const blob = new Blob([JSON.stringify(ST.record || {}, null, 2)], { type: "application/json" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "stage4-strategy-record.json";
      a.click();
    });
  }
}

function render() {
  syncMood();
  renderTabs();
  const views = { setup: renderSetup, alloc: renderAlloc, result: renderResult, review: renderReview };
  $("s4-view").innerHTML = (views[TAB] || renderSetup)();
  bindEvents();
  bindStopLossInput();
}

initRainAmbiance("calm");

async function init() {
  const sess = await fetch("/api/auth/session", { credentials: "include" }).then((r) => r.json()).catch(() => ({}));
  if (!sess.authenticated) {
    $("s4-auth-gate").hidden = false;
    return;
  }
  try {
    [CFG, ST] = await Promise.all([api("/config"), api("/state")]);
    await refreshPreview();
    $("s4-root").hidden = false;
    render();
  } catch (e) { toast(e.message, true); }
}

$("btn-s4-save").addEventListener("click", () => saveDraft(false).catch((e) => toast(e.message, true)));
$("btn-s4-reset").addEventListener("click", async () => {
  if (!confirm("确定清空阶段四全部进度并重新开始？")) return;
  try {
    ST = await api("/reset", "POST");
    TAB = "setup";
    await refreshPreview();
    toast("已重置阶段四");
    render();
  } catch (e) { toast(e.message, true); }
});

init();
