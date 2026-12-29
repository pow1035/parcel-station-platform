/* 阶段三 · 服务与竞争优化 自研暗色交互工作台 */
import { initRainAmbiance, setMood, animateCountUp, renderIntercomFeed, choiceCheck } from "/stages-fx.js?v=20261229g";
const API = "/api/station/stage3";
let CFG = null;
let ST = null;
let TAB = "base";
let JUST_ANIM = false;

function statusMeta(st) {
  const map = {
    normal: { label: "经营稳健", cls: "is-ok" },
    meeting: { label: "校方约谈警示", cls: "is-warn" },
    abandoned: { label: "快递商停供", cls: "is-bad" },
    terminated: { label: "触发清退", cls: "is-bad" },
  };
  return map[st] || { label: st ? String(st) : "评审完成", cls: "is-ok" };
}

function gradeSubtitle(g) {
  return { A: "卓越标杆", B: "稳健优良", C: "合格待进", D: "警报复盘" }[g] || "综合评定";
}

function deltaPill(curr, baseVal, { decimals = 1, suffix = "", lowerBetter = false } = {}) {
  if (curr === undefined || baseVal === undefined || curr === null || baseVal === null) return "";
  const d = Number(curr) - Number(baseVal);
  if (!Number.isFinite(d) || Math.abs(d) < 1e-6) return '<span class="delta-pill is-flat">持平</span>';
  const good = lowerBetter ? d < 0 : d > 0;
  const sign = d > 0 ? "+" : "";
  const txt = sign + (decimals > 0 ? d.toFixed(decimals) : Math.round(d)) + suffix;
  return '<span class="delta-pill ' + (good ? "is-up" : "is-down") + '">' + txt + '</span>';
}

function syncMood() {
  const sc = ST && ST.score;
  if (sc) {
    if (sc.status === "terminated" || sc.status === "abandoned" || sc.grade === "D") { setMood("alert"); return; }
    if (sc.grade === "A" || sc.grade === "B") { setMood("warm"); return; }
  }
  const latest = (ST && ST.r2) || (ST && ST.r1);
  if (latest && Number(latest.cumComplaints) >= 100) { setMood("alert"); return; }
  setMood("calm");
}

function channelForRole(roleName) {
  const s = String(roleName || "");
  if (s.includes("快递") || s.includes("总部")) return "CH-01 干线派费";
  if (s.includes("学生") || s.includes("顾客")) return "CH-02 校园口碑";
  if (s.includes("后勤") || s.includes("学校") || s.includes("保卫")) return "CH-03 校园监管";
  return "CH-04 运营复盘";
}

let KB_FILTER = "全部";
let KB_QUERY = "";

const $ = (id) => document.getElementById(id);

function esc(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function toast(msg, isErr = false) {
  const el = $("s3-toast");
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

function avatarForRole(roleName) {
  const s = String(roleName || "");
  if (s.includes("快递") || s.includes("王")) return "/images/avatar_courier.webp";
  if (s.includes("后勤") || s.includes("监管")) return "/images/avatar_logistics.webp";
  if (s.includes("教练")) return "/images/avatar_coach.webp";
  return "/images/avatar_student.webp";
}

function renderTabs() {
  const tabs = [
    { key: "base", num: "01", label: "接手基线" },
    { key: "r1", num: "02", label: "3-1 服务管控" + (ST.r1 ? " · 已完成" : "") },
    { key: "r2", num: "03", label: "3-2 市场竞争" + (ST.r2 ? " · 已完成" : "") },
    { key: "score", num: "04", label: "复盘与评分" + (ST.score ? " (" + ST.score.total + ")" : "") },
    { key: "kb", num: "05", label: "知识清单 (30)" },
  ];
  $("s3-tabs").innerHTML = tabs.map((t) =>
    `<button type="button" class="stage-tab ${TAB === t.key ? "is-active" : ""}" data-tab="${t.key}">
      <span class="stage-tab-num">${t.num}</span><span>${esc(t.label)}</span>
    </button>`
  ).join("");
  $("s3-tabs").querySelectorAll("[data-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      TAB = btn.dataset.tab;
      render();
    });
  });
}

const DIAG_SEV = { reliability: ["sev-bad", "高优先"], speed: ["sev-warn", "需关注"], assurance: ["sev-bad", "高优先"], empathy: ["sev-warn", "需关注"], hold: ["sev-ok", "正常"] };

function renderDiagCards(diags) {
  if (!diags.length) return '<div class="empty-note">暂无诊断结果。</div>';
  return diags.map((d) => {
    const [sev, label] = DIAG_SEV[d.k] || ["sev-warn", "需关注"];
    const why = d.why || d.text || d.detail || d.msg || "";
    const fix = d.fix || "";
    return `<article class="diag-item ${sev}">
      <div class="diag-head">
        <span class="diag-dim">${esc(d.dim || d.title || "诊断要点")}</span>
        <span class="sev-pill ${sev}">${label}</span>
      </div>
      <div class="diag-why">${esc(why)}</div>
      ${fix ? `<div class="diag-fix"><b>建议动作</b>${esc(fix)}</div>` : ""}
    </article>`;
  }).join("");
}

function renderBase() {
  const b = ST.baseline;
  const diags = ST.diagnose || [];
  return `
  <div class="s-split s-split-even">
  <section class="s-panel">
    <div class="s-panel-head">
      <h2>接手基线快照</h2>
      <div style="display:flex;flex-wrap:wrap;gap:8px">
        <button type="button" class="s-btn" id="btn-b-default">恢复默认快照</button>
        ${ST.stage2_available ? '<button type="button" class="s-btn s-btn-primary" id="btn-b-s2">衔接我的阶段二进度</button>' : ""}
        <label class="s-btn" style="cursor:pointer">导入阶段二 JSON<input type="file" id="inp-b-json" accept=".json" hidden></label>
      </div>
    </div>
    <p style="margin:0 0 14px;font-size:13px;color:var(--on-dark-faint)">${esc(b.sourceNote || "")}</p>
    <div class="kpi-grid kpi-grid-3">
      <div class="kpi-card"><div class="kpi-label">日均件量</div><div class="kpi-val">${b.dailyVolume}</div><div class="kpi-sub">产能上限 ${b.capacityDaily} 件/日</div></div>
      <div class="kpi-card"><div class="kpi-label">学生满意度</div><div class="kpi-val">${b.satisfaction}</div><div class="kpi-sub">NPS 净推荐值 ${b.nps}</div></div>
      <div class="kpi-card"><div class="kpi-label">错件率</div><div class="kpi-val kpi-warn">${(b.errorRate * 100).toFixed(1)}%</div><div class="kpi-sub">取件时长 ${b.pickupMin} 分钟</div></div>
      <div class="kpi-card"><div class="kpi-label">累计投诉</div><div class="kpi-val kpi-bad">${b.cumComplaints}</div><div class="kpi-sub">上期新增 ${b.lastComplaints} 起</div></div>
      <div class="kpi-card"><div class="kpi-label">市场份额</div><div class="kpi-val">${(b.share * 100).toFixed(1)}%</div><div class="kpi-sub">派费 ${Number(b.payPerPiece).toFixed(2)} 元/件</div></div>
      <div class="kpi-card"><div class="kpi-label">累计利润</div><div class="kpi-val kpi-ok">${Number(b.cumProfit).toLocaleString()}</div><div class="kpi-sub">员工 ${b.staffCount} 人 · ${esc(b.deviceLevel)}设备</div></div>
    </div>
  </section>

  <section class="s-panel">
    <div class="s-panel-head">
      <h3>基线经营诊断</h3>
      <span class="s-panel-note">带着问题进入 3-1 服务管控</span>
    </div>
    <div class="diag-list">${renderDiagCards(diags)}</div>
    <div class="s-actions">
      <span class="s-panel-note">共 ${diags.length} 项诊断</span>
      <button type="button" class="s-btn s-btn-primary" data-go="r1">进入 3-1 服务管控 &rarr;</button>
    </div>
  </section>
  </div>`;
}

function renderOptionGroup(groupKey, options, selectedKey, dataAttr) {
  const title = CFG.decision_names[groupKey] || groupKey;
  const idx = renderOptionGroup.order.indexOf(groupKey);
  return `<div class="decision-group">
    <div class="decision-group-title"><span class="dg-num">${idx >= 0 ? idx + 1 : ""}</span><span>${esc(title)}</span></div>
    <div class="decision-options">
      ${options.map((o) => {
        const sel = selectedKey === o.key;
        const costTag = o.cost !== undefined ? `成本 ${o.cost} 元` : "";
        return `<button type="button" aria-pressed="${sel}" class="choice-card ${sel ? "is-selected" : ""}" ${dataAttr}="${groupKey}:${o.key}">
          <div class="choice-title"><span class="choice-name">${esc(o.name)}</span></div>
          <div class="choice-meta"><span class="choice-cost">${costTag}</span>${choiceCheck(sel)}</div>
          <div class="choice-desc">${esc(o.desc || "")}</div>
        </button>`;
      }).join("")}
    </div>
  </div>`;
}

renderOptionGroup.order = ["incentive", "staffing", "remedy", "serviceFocus", "differentiation", "pricing", "competitiveResponse", "negotiation"];

function renderLogsTable(logs) {
  if (!logs || !logs.length) return "";
  return `<div class="s-table-wrap" style="margin-top:12px">
    <table class="s-table">
      <thead><tr><th>环节 / 决策</th><th>中间计算与影响说明</th></tr></thead>
      <tbody>
        ${logs.map((item) => {
          if (typeof item === "string") return `<tr><td colspan="2">${esc(item)}</td></tr>`;
          const k = item.step || item.label || item.metric || item.name || "";
          const v = item.detail || item.formula || item.text || item.value || JSON.stringify(item);
          return `<tr><td><strong>${esc(k)}</strong></td><td>${esc(v)}</td></tr>`;
        }).join("")}
      </tbody>
    </table>
  </div>`;
}

function renderRoleCards(roles, channelCode = "CH-LIVE") {
  if (!roles || !roles.length) return "";
  const items = roles.map((r) => ({
    avatar: avatarForRole(r.role || r.name),
    name: r.role || r.name || "角色反馈",
    stance: r.stance || "",
    channel: channelForRole(r.role || r.name),
    text: r.text || r.line || r.comment || "",
  }));
  return renderIntercomFeed(items, {
    title: "驿站对讲频道 · 多方现场回传",
    channelCode,
    animate: JUST_ANIM,
  });
}

function renderR1() {
  const p1 = ST.picks1 || CFG.default_picks1;
  const r1 = ST.r1;
  const groups = ["incentive", "staffing", "remedy", "serviceFocus"]
    .map((k) => renderOptionGroup(k, CFG.service_options[k], p1[k], "data-pick1")).join("");

  return `
  <div class="s-split">
  <section class="s-panel">
    <div class="s-panel-head">
      <h2>3-1 服务管控 · 四项三档决策</h2>
      <span class="s-panel-note">目标：压低错件率与取件时长、稳住员工与口碑，为 3-2 市场博弈铺垫质量门槛</span>
    </div>
    ${groups}
    <div style="display:flex;justify-content:space-between;align-items:center">
      <button type="button" class="s-btn" data-go="base">&larr; 返回基线</button>
      <div style="display:flex;gap:10px">
        <button type="button" class="s-btn s-btn-primary" id="btn-run-r1">执行 3-1 服务管控结算</button>
        ${r1 ? '<button type="button" class="s-btn" data-go="r2">进入 3-2 市场竞争 &rarr;</button>' : ""}
      </div>
    </div>
  </section>

  <div class="s-col">
  ${r1 ? `
  <section class="s-panel">
    <div class="s-panel-head">
      <h3>3-1 期结算结果</h3>
      <span class="s-tag s-tag-accent">服务投入 ${Number(r1.serviceCost).toLocaleString()} 元</span>
    </div>
    <div class="kpi-grid">
      <div class="kpi-card"><div class="kpi-label">学生满意度${deltaPill(r1.satisfaction, ST.baseline.satisfaction, { decimals: 1 })}</div><div class="kpi-val ${r1.satisfaction >= 82 ? "kpi-ok" : "kpi-warn"}" data-count-to="${r1.satisfaction}" data-decimals="1">${r1.satisfaction}</div><div class="kpi-sub">NPS ${r1.nps}</div></div>
      <div class="kpi-card"><div class="kpi-label">错件率${deltaPill(r1.errorRate * 100, ST.baseline.errorRate * 100, { decimals: 2, suffix: "%", lowerBetter: true })}</div><div class="kpi-val ${r1.errorRate <= 0.03 ? "kpi-ok" : "kpi-warn"}" data-count-to="${(r1.errorRate * 100).toFixed(2)}" data-decimals="2" data-suffix="%">${(r1.errorRate * 100).toFixed(2)}%</div><div class="kpi-sub">取件时长 ${r1.pickupMin} 分钟</div></div>
      <div class="kpi-card"><div class="kpi-label">本期新增投诉${deltaPill(r1.newComplaints, ST.baseline.lastComplaints, { decimals: 0, lowerBetter: true })}</div><div class="kpi-val" data-count-to="${r1.newComplaints}">${r1.newComplaints}</div><div class="kpi-sub">累计投诉 ${r1.cumComplaints}</div></div>
      <div class="kpi-card"><div class="kpi-label">员工满意度</div><div class="kpi-val" data-count-to="${r1.empSat}" data-decimals="1">${r1.empSat}</div><div class="kpi-sub">流失风险：${esc(r1.turnoverRisk)}</div></div>
      <div class="kpi-card"><div class="kpi-label">日均件量${deltaPill(r1.dailyVolume, ST.baseline.dailyVolume, { decimals: 0 })}</div><div class="kpi-val" data-count-to="${r1.dailyVolume}" data-comma="1">${r1.dailyVolume}</div><div class="kpi-sub">份额 ${(r1.share * 100).toFixed(1)}%</div></div>
      <div class="kpi-card"><div class="kpi-label">本期利润变动</div><div class="kpi-val ${r1.serviceProfitDelta >= 0 ? "kpi-ok" : "kpi-bad"}" data-count-to="${r1.serviceProfitDelta}" data-comma="1">${Number(r1.serviceProfitDelta).toLocaleString()}</div><div class="kpi-sub">元</div></div>
    </div>
    <h3 style="margin:12px 0 6px;font-size:14px;color:var(--on-dark)">关键中间计算日志</h3>
    ${renderLogsTable(r1.log)}
    ${renderRoleCards(r1.roleReactions, "ROUND 3-1")}
  </section>` : `<section class="s-panel"><div class="s-panel-head"><h3>3-1 期结算结果</h3></div><div class="empty-note">选定左侧四项决策后，点击「执行 3-1 服务管控结算」，这里会显示满意度、错件率、投诉、员工状态、中间计算日志与角色反馈。</div></section>`}
  </div>
  </div>`;
}

function renderR2() {
  if (!ST.r1) {
    return `<section class="s-panel">
      <div class="s-panel-head"><h2>3-2 市场竞争</h2></div>
      <p style="font-size:14px;color:var(--on-dark-soft)">请先完成 3-1 服务管控，系统将以 3-1 期末状态作为 3-2 期初输入。</p>
      <button type="button" class="s-btn s-btn-primary" data-go="r1">前往 3-1 服务管控</button>
    </section>`;
  }
  const p2 = ST.picks2 || CFG.default_picks2;
  const r2 = ST.r2;
  const groups = ["differentiation", "pricing", "competitiveResponse", "negotiation"]
    .map((k) => renderOptionGroup(k, CFG.market_options[k], p2[k], "data-pick2")).join("");

  return `
  <div class="s-split">
  <section class="s-panel">
    <div class="s-panel-head">
      <h2>3-2 市场竞争 · 四项三档决策</h2>
      <span class="s-panel-note">当前 3-1 满意度 ${ST.r1.satisfaction} · 份额 ${(ST.r1.share * 100).toFixed(1)}%</span>
    </div>
    ${groups}
    <div style="display:flex;justify-content:space-between;align-items:center">
      <button type="button" class="s-btn" data-go="r1">&larr; 返回 3-1</button>
      <div style="display:flex;gap:10px">
        <button type="button" class="s-btn s-btn-primary" id="btn-run-r2">执行 3-2 市场竞争与综合评分</button>
        ${r2 ? '<button type="button" class="s-btn" data-go="score">查看复盘与评分 &rarr;</button>' : ""}
      </div>
    </div>
  </section>

  <div class="s-col">
  ${r2 ? `
  <section class="s-panel">
    <div class="s-panel-head">
      <h3>3-2 期结算结果</h3>
      <span class="s-tag s-tag-accent">${r2.qualityReady ? "质量门槛已达标" : "质量门槛未达标（溢价/差异化受限）"}</span>
    </div>
    <div class="kpi-grid">
      <div class="kpi-card"><div class="kpi-label">期末市场份额${deltaPill(r2.share * 100, ST.r1.share * 100, { decimals: 1, suffix: "%" })}</div><div class="kpi-val kpi-ok" data-count-to="${(r2.share * 100).toFixed(1)}" data-decimals="1" data-suffix="%">${(r2.share * 100).toFixed(1)}%</div><div class="kpi-sub">日均件量 ${r2.dailyVolume} 件</div></div>
      <div class="kpi-card"><div class="kpi-label">期末派费${deltaPill(r2.payPerPiece, ST.baseline.payPerPiece, { decimals: 2 })}</div><div class="kpi-val" data-count-to="${Number(r2.payPerPiece).toFixed(2)}" data-decimals="2" data-suffix=" 元">${Number(r2.payPerPiece).toFixed(2)} 元</div><div class="kpi-sub">单件毛利 ${Number(r2.margin2).toFixed(2)} 元</div></div>
      <div class="kpi-card"><div class="kpi-label">快递商留存率</div><div class="kpi-val" data-count-to="${(Number(r2.retention) * 100).toFixed(0)}" data-suffix="%">${(Number(r2.retention) * 100).toFixed(0)}%</div><div class="kpi-sub">合作稳定性 ${r2.cooperationStability}</div></div>
      <div class="kpi-card"><div class="kpi-label">本期利润变动</div><div class="kpi-val ${r2.marketProfitDelta >= 0 ? "kpi-ok" : "kpi-bad"}" data-count-to="${r2.marketProfitDelta}" data-comma="1">${Number(r2.marketProfitDelta).toLocaleString()}</div><div class="kpi-sub">营销投入 ${Number(r2.marketCost).toLocaleString()} 元</div></div>
    </div>
    <h3 style="margin:12px 0 6px;font-size:14px;color:var(--on-dark)">关键中间计算日志</h3>
    ${renderLogsTable(r2.log)}
    ${renderRoleCards(r2.roleReactions, "ROUND 3-2")}
  </section>` : `<section class="s-panel"><div class="s-panel-head"><h3>3-2 期结算结果</h3></div><div class="empty-note">选定左侧四项市场决策后，点击「执行 3-2 市场竞争与综合评分」，这里会显示份额、派费、合作稳定性、中间计算日志与角色反馈。</div></section>`}
  </div>
  </div>`;
}

const LOWER_BETTER_METRICS = new Set(["错件率", "取件时长", "本期新增投诉", "累计投诉"]);
const HIGHER_BETTER_METRICS = new Set(["满意度", "市场份额", "日均件量", "员工满意度", "合作稳定性", "NPS", "两期利润累计"]);

function ledgerDeltaCell(row) {
  const raw = row.delta ?? row.change;
  const name = row.label || row.name || row.metric || "";
  if (raw === undefined || raw === null || raw === "" || !Number.isFinite(Number(raw))) {
    return '<td class="num ledger-delta is-flat">' + esc(raw ?? "-") + '</td>';
  }
  const d = Number(raw);
  if (Math.abs(d) < 1e-6) return '<td class="num ledger-delta is-flat">0</td>';
  let cls = "is-flat";
  let meaning = "";
  if (LOWER_BETTER_METRICS.has(name) || HIGHER_BETTER_METRICS.has(name)) {
    const good = LOWER_BETTER_METRICS.has(name) ? d < 0 : d > 0;
    cls = good ? "is-good" : "is-bad";
    meaning = good ? "改善" : "恶化";
  }
  return '<td class="num ledger-delta ' + cls + '"' + (meaning ? ' title="' + meaning + '"' : "") + '>'
    + (d > 0 ? "+" : "") + esc(d) + '</td>';
}

function renderScore() {
  const sc = ST.score;
  if (!sc) {
    return `<section class="s-panel">
      <div class="s-panel-head"><h2>复盘与三维评分</h2></div>
      <p style="font-size:14px;color:var(--on-dark-soft)">完成 3-1 与 3-2 两期推演后，这里将自动生成三维得分、11 行台账、4 条复盘与完整报告。</p>
      <button type="button" class="s-btn s-btn-primary" data-go="r1">去完成两期推演</button>
    </section>`;
  }
  const rev = ST.review || {};
  const revItems = Array.isArray(rev) ? rev : (rev.items || rev.points || rev.bullets || []);
  const ledger = ST.ledger || [];
  const stMeta = statusMeta(sc.status);
  const gCls = "is-grade-" + (sc.grade || "B");
  return `
  <section class="score-banner">
    <div>
      <div class="stage-kicker">Stage 03 Evaluation</div>
      <h2 style="margin:0 0 6px;color:var(--on-dark)">两期经营综合评审<span class="status-chip ${stMeta.cls}">${esc(stMeta.label)}</span></h2>
      <p class="score-subs">
        <span>服务管控 <b>${sc.service}</b> 分</span><span>市场竞争 <b>${sc.market}</b> 分</span><span>派费谈判 <b>${sc.negotiation}</b> 分</span>
      </p>
    </div>
    <div style="display:flex;align-items:center;gap:20px">
      <div style="text-align:right">
        <div class="score-big" data-count-to="${sc.total}" data-decimals="1">${sc.total}</div>
        <div class="s-panel-note">满分 100 分</div>
      </div>
      <div class="grade-stamp ${gCls} ${JUST_ANIM ? "is-slam" : ""}" aria-label="综合评级 ${esc(sc.grade)}">
        <span class="grade-stamp-letter">${esc(sc.grade)}</span>
        <span class="grade-stamp-sub">${esc(gradeSubtitle(sc.grade))}</span>
      </div>
    </div>
  </section>

  <div class="s-split">
  <div class="s-col">
  <section class="s-panel">
    <div class="s-panel-head">
      <h3>11 行全周期经营台账</h3>
      <button type="button" class="s-btn" id="btn-s3-report">下载完整复盘报告 (.md)</button>
    </div>
    <div class="s-table-wrap">
      <table class="s-table">
        <thead><tr><th>指标</th><th class="num">接手基线</th><th class="num">3-1 期末</th><th class="num">3-2 期末</th><th class="num">累计变化</th></tr></thead>
        <tbody>
          ${ledger.map((row) => `<tr>
            <td><strong>${esc(row.label || row.name || row.metric || "")}</strong></td>
            <td class="num">${esc(row.base ?? row.baseline ?? "-")}</td>
            <td class="num">${esc(row.r1 ?? "-")}</td>
            <td class="num">${esc(row.r2 ?? "-")}</td>
            ${ledgerDeltaCell(row)}
          </tr>`).join("")}
        </tbody>
      </table>
    </div>
  </section>

  </div>
  <div class="s-col">
  ${revItems.length ? `
  <section class="s-panel">
    <div class="s-panel-head"><h3>核心复盘结论</h3></div>
    <ul class="s-list">
      ${revItems.map((it) => `<li>${typeof it === "string" ? esc(it) : `<strong>${esc(it.title || "")}</strong>：${esc(it.text || it.detail || "")}`}</li>`).join("")}
    </ul>
  </section>` : ""}

  ${ST.r2 && ST.r2.roleReactions && ST.r2.roleReactions.length ? `
  <section class="s-panel">
    <div class="s-panel-head"><h3>终局对讲回传</h3><span class="s-panel-note">来自 3-2 市场博弈现场</span></div>
    ${renderRoleCards(ST.r2.roleReactions, "FINAL BRIEF")}
  </section>` : ""}

  <section class="s-panel">
    <div class="s-panel-head"><h3>课后思考题（5 问）</h3></div>
    <ol class="s-list">${(CFG.questions || []).map((q) => `<li>${esc(q)}</li>`).join("")}</ol>
  </section>
  </div>
  </div>`;
}

function renderKb() {
  const courses = ["全部", "运营管理", "组织行为学", "市场营销"];
  const q = KB_QUERY.trim().toLowerCase();
  const items = (CFG.knowledge || []).filter((k) => {
    if (KB_FILTER !== "全部" && !String(k.course || k.domain || "").includes(KB_FILTER)) return false;
    if (!q) return true;
    const blob = [k.id, k.title, k.name, k.course, k.domain, k.point, k.summary, k.desc, k.content, k.formula, k.use]
      .filter((x) => x != null).map((x) => (typeof x === "string" ? x : JSON.stringify(x))).join(" ").toLowerCase();
    return blob.includes(q);
  });
  return `
  <section class="s-panel">
    <div class="s-panel-head">
      <h2>阶段三知识清单（共 ${(CFG.knowledge || []).length} 条）</h2>
      <div class="kb-tools" style="display:flex;gap:8px;flex-wrap:wrap;align-items:center">
        <input type="search" id="kb-search" class="s-input kb-search" value="${esc(KB_QUERY)}" placeholder="搜索标题、要点、公式或用法" aria-label="搜索知识清单" autocomplete="off" style="min-width:240px;padding:6px 10px;font-size:12.5px">
        ${courses.map((c) => `<button type="button" class="s-btn ${KB_FILTER === c ? "s-btn-primary" : ""}" data-kb-filter="${c}" style="padding:5px 12px;font-size:12.5px">${c}</button>`).join("")}
      </div>
    </div>
    <p class="s-panel-note kb-count" id="kb-count" style="margin:0 0 10px">${KB_QUERY.trim() || KB_FILTER !== "全部" ? `筛选结果 ${items.length} 条` : ""}</p>
    <div class="kb-grid">
      ${items.length ? "" : '<div class="empty-note">没有匹配的知识点，换个关键词或分类试试。</div>'}
      ${items.map((k) => `<article class="kb-card">
        <div class="choice-title"><span>${esc(k.id || "")} · ${esc(k.title || k.name || "")}</span><span class="s-tag s-tag-accent">${esc(k.course || k.domain || "")}</span></div>
        <div class="kb-line">${esc(k.point || k.summary || k.desc || k.content || "")}</div>
        ${k.formula ? `<div class="kb-formula">${esc(k.formula)}</div>` : ""}
        ${k.use ? `<div class="kb-line"><b>怎么用</b>${esc(k.use)}</div>` : ""}
      </article>`).join("")}
    </div>
  </section>`;
}

function bindEvents() {
  document.querySelectorAll("[data-go]").forEach((btn) => {
    btn.addEventListener("click", () => {
      TAB = btn.dataset.go;
      render();
      window.scrollTo({ top: 0, behavior: "smooth" });
    });
  });

  if ($("btn-b-default")) {
    $("btn-b-default").addEventListener("click", async () => {
      try {
        ST = await api("/baseline", "POST", { mode: "default" });
        toast("已恢复默认案例快照");
        render();
      } catch (e) { toast(e.message, true); }
    });
  }
  if ($("btn-b-s2")) {
    $("btn-b-s2").addEventListener("click", async () => {
      try {
        ST = await api("/baseline", "POST", { mode: "stage2" });
        toast("已衔接你的阶段二经营基线");
        render();
      } catch (e) { toast(e.message, true); }
    });
  }
  if ($("inp-b-json")) {
    $("inp-b-json").addEventListener("change", async (ev) => {
      const f = ev.target.files?.[0];
      if (!f) return;
      let parsed;
      try {
        parsed = JSON.parse(await f.text());
      } catch (e) {
        toast("上传的文件不是合法的 JSON 格式，请检查后重试", true);
        ev.target.value = "";
        return;
      }
      try {
        ST = await api("/baseline", "POST", { mode: "custom", data: parsed });
        toast("已导入阶段二基线 JSON");
        render();
      } catch (e) { toast(e.message || "导入失败，请检查文件内容后重试", true); }
      ev.target.value = "";
    });
  }

  document.querySelectorAll("[data-pick1]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const [g, k] = btn.dataset.pick1.split(":");
      ST.picks1 = { ...(ST.picks1 || CFG.default_picks1), [g]: k };
      render();
    });
  });
  document.querySelectorAll("[data-pick2]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const [g, k] = btn.dataset.pick2.split(":");
      ST.picks2 = { ...(ST.picks2 || CFG.default_picks2), [g]: k };
      render();
    });
  });

  if ($("btn-run-r1")) {
    $("btn-run-r1").addEventListener("click", async () => {
      try {
        ST = await api("/round1", "POST", ST.picks1 || CFG.default_picks1);
        JUST_ANIM = true;
        toast("3-1 服务管控已结算");
        render();
        JUST_ANIM = false;
      } catch (e) { toast(e.message, true); }
    });
  }
  if ($("btn-run-r2")) {
    $("btn-run-r2").addEventListener("click", async () => {
      try {
        ST = await api("/round2", "POST", ST.picks2 || CFG.default_picks2);
        JUST_ANIM = true;
        toast("3-2 市场竞争与三维评分已完成");
        TAB = "score";
        render();
        JUST_ANIM = false;
        window.scrollTo({ top: 0, behavior: "smooth" });
      } catch (e) { toast(e.message, true); }
    });
  }
  if ($("btn-s3-report")) {
    $("btn-s3-report").addEventListener("click", () => {
      const blob = new Blob([ST.report || ""], { type: "text/markdown;charset=utf-8" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "stage3-report.md";
      a.click();
    });
  }
  document.querySelectorAll("[data-kb-filter]").forEach((btn) => {
    btn.addEventListener("click", () => {
      KB_FILTER = btn.dataset.kbFilter;
      render();
    });
  });
  const kbSearch = $("kb-search");
  if (kbSearch) {
    kbSearch.addEventListener("input", () => {
      KB_QUERY = kbSearch.value;
      const pos = kbSearch.selectionStart;
      render();
      const again = $("kb-search");
      if (again) {
        again.focus();
        try { again.setSelectionRange(pos, pos); } catch (e) { /* search 输入框不支持时忽略 */ }
      }
    });
  }
}

function render() {
  syncMood();
  renderTabs();
  const views = { base: renderBase, r1: renderR1, r2: renderR2, score: renderScore, kb: renderKb };
  const root = $("s3-view");
  root.innerHTML = (views[TAB] || renderBase)();
  if (JUST_ANIM) animateCountUp(root, 580);
  bindEvents();
}

initRainAmbiance("calm");

async function init() {
  const sess = await fetch("/api/auth/session", { credentials: "include" }).then((r) => r.json()).catch(() => ({}));
  if (!sess.authenticated) {
    $("s3-auth-gate").hidden = false;
    return;
  }
  try {
    [CFG, ST] = await Promise.all([api("/config"), api("/state")]);
    $("s3-root").hidden = false;
    render();
  } catch (e) { toast(e.message, true); }
}

$("btn-s3-demo").addEventListener("click", async () => {
  try {
    ST = await api("/demo", "POST");
    JUST_ANIM = true;
    TAB = "score";
    toast("已运行示范组合（88.3 分 A 档）");
    render();
    JUST_ANIM = false;
  } catch (e) { toast(e.message, true); }
});

$("btn-s3-reset").addEventListener("click", async () => {
  if (!confirm("确定清空阶段三推演进度并重来？")) return;
  try {
    ST = await api("/reset", "POST");
    TAB = "base";
    toast("已重置阶段三");
    render();
  } catch (e) { toast(e.message, true); }
});

init();
