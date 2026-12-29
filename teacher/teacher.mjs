/* 教师端 · 实训控制台
   状态机：waiting 只能「开始本轮实训」；active 只能「结束本轮实训并出分」；
   closed 只能「重新结算 / 导出 / 开启下一轮」。所有按钮防连点（请求期间禁用），
   状态以服务端为准（轮询 /api/run/state + /api/run/roster + /api/run/scores）。 */
"use strict";

const els = {};
let busy = false;            // 任一控制请求在途：全部按钮禁用，防连点
let currentStatus = "none";  // none / waiting / active / closed
let pollTimer = null;

function $(id) { return document.getElementById(id); }

function init() {
  // id 是连字符风格（btn-start），JS 引用是驼峰（els.btnStart）：这里统一做一次映射
  const camel = (s) => s.replace(/-([a-z])/g, (_, c) => c.toUpperCase());
  ["run-state-badge", "run-round-label", "teacher-who", "btn-logout",
   "btn-start", "btn-close", "btn-resettle", "btn-next", "btn-export", "ops-note",
   "roster-body", "score-body", "rounds-body",
   "close-modal", "close-modal-text", "close-modal-unfinished", "close-modal-uf-list",
   "close-cancel", "close-confirm", "next-modal", "next-cancel", "next-confirm"
  ].forEach((id) => { els[camel(id)] = $(id); });

  els.btnLogout.addEventListener("click", async () => {
    await fetch("/api/auth/logout", { method: "POST" }).catch(() => {});
    location.href = "/login/";
  });
  els.btnClose.addEventListener("click", openCloseModal);
  els.closeCancel.addEventListener("click", () => { els.closeModal.hidden = true; });
  els.nextCancel.addEventListener("click", () => { els.nextModal.hidden = true; });
  els.closeConfirm.addEventListener("click", () => doClose(false));
  els.nextConfirm.addEventListener("click", doNext);
  els.btnStart.addEventListener("click", doStart);
  els.btnResettle.addEventListener("click", doResettle);
  els.btnNext.addEventListener("click", () => { els.nextModal.hidden = false; });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      els.closeModal.hidden = true;
      els.nextModal.hidden = true;
    }
  });

  whoAmI();
  poll();                       // 立即刷一次
  pollTimer = setInterval(poll, 3000);
}

async function whoAmI() {
  try {
    const s = await (await fetch("/api/auth/session")).json();
    if (!s || !s.authenticated) { location.href = "/login/?next=%2Fteacher%2F"; return; }
    if (s.user.role !== "teacher" && s.user.role !== "admin") { location.href = "/play/"; return; }
    els.teacherWho.textContent = s.user.name + "（" + s.user.email + "）";
  } catch {
    location.href = "/login/?next=%2Fteacher%2F";
  }
}

async function api(path, options) {
  const res = await fetch("/api/run/" + path, options);
  let body = {};
  try { body = await res.json(); } catch { /* 空 */ }
  if (res.status === 401) { location.href = "/login/?next=%2Fteacher%2F"; throw new Error("请先登录"); }
  if (res.status === 403) { location.href = "/play/"; throw new Error("仅教师账号可以执行该操作"); }
  if (!res.ok) throw Object.assign(new Error(body.detail || ("接口错误 " + res.status)), { body, status: res.status });
  return body;
}

function setBusy(v) {
  busy = v;
  ["btnStart", "btnClose", "btnResettle", "btnNext"].forEach((k) => {
    if (els[k]) els[k].disabled = v || !els[k].hidden;
  });
}

/* ============ 轮询渲染 ============ */
async function poll() {
  if (busy) return;           // 控制请求在途时不覆盖状态
  try {
    const [state, roster] = await Promise.all([api("state"), api("roster").catch(() => null)]);
    currentStatus = state.status;
    renderState(state);
    if (roster) renderRoster(roster);
    const scores = await api("scores").catch(() => null);
    if (scores) renderScores(scores);
    renderRounds();           // 轻量，静默失败
  } catch (e) {
    els.opsNote.textContent = e.message || "状态读取失败";
  }
}

function renderState(state) {
  const badge = els.runStateBadge;
  const label = { waiting: "waiting · 等待开始", active: "active · 进行中", closed: "closed · 已出分", none: "未建轮" };
  badge.textContent = label[state.status] || state.status;
  badge.dataset.state = state.status;
  els.runRoundLabel.textContent = state.round_no ? "第 " + state.round_no + " 轮" : "轮次 -";

  // 主操作：waiting 只有开始；active 只有结束；closed 只有重结算/导出/下一轮
  els.btnStart.hidden = state.status !== "waiting";
  els.btnClose.hidden = state.status !== "active";
  els.btnResettle.hidden = state.status !== "closed";
  els.btnNext.hidden = state.status !== "closed";
  els.btnExport.hidden = !(state.status === "closed" && state.published);
  if (state.status === "closed" && state.published) {
    els.btnExport.href = "/api/run/export";
  }
  const notes = {
    none: "还没有轮次：点「开启下一轮」创建第 1 轮。",
    waiting: "本轮尚未开始。点「开始本轮实训」后，已注册学生即可进入第 1 期。",
    active: "本轮进行中。学生完成后点「结束本轮实训并出分」统一出分。",
    closed: "本轮已结束出分，成绩与排名已向全班公布。可重新结算或开启下一轮。"
  };
  els.opsNote.textContent = notes[state.status] || "";
}

function renderRoster(roster) {
  const tbody = els.rosterBody;
  tbody.innerHTML = "";
  if (!roster.students || !roster.students.length) {
    tbody.appendChild(emptyRow(4, "还没有学生注册"));
    return;
  }
  roster.students.forEach((s) => {
    const tr = document.createElement("tr");
    tr.appendChild(cell(s.name || "-"));
    tr.appendChild(cell(s.email));
    tr.appendChild(cell(s.period ? "第 " + s.period + "/7 期" : "未开始"));
    const st = s.completed ? "已完成" : (s.missing ? "缺交" : "进行中");
    const stCell = cell(st);
    stCell.dataset.tone = s.completed ? "ok" : (s.missing ? "bad" : "run");
    tr.appendChild(stCell);
    tbody.appendChild(tr);
  });
}

function renderScores(scores) {
  const tbody = els.scoreBody;
  tbody.innerHTML = "";
  if (!scores.published || !scores.scores) {
    tbody.appendChild(emptyRow(5, "成绩尚未公布：结束本轮实训并出分后展示"));
    return;
  }
  if (!scores.scores.length) {
    tbody.appendChild(emptyRow(5, "本轮暂无学生提交成绩"));
    return;
  }
  scores.scores.forEach((s) => {
    const tr = document.createElement("tr");
    tr.appendChild(cell(s.rank != null ? String(s.rank) : "-"));
    tr.appendChild(cell(s.name || "-"));
    tr.appendChild(cell(s.email || "-"));
    tr.appendChild(cell(s.final_score != null ? Number(s.final_score).toFixed(1) : "-"));
    const st = s.unfinished ? "未完成" : (s.terminated ? "出局" : "已完成");
    const stCell = cell(st);
    stCell.dataset.tone = s.unfinished ? "bad" : (s.terminated ? "bad" : "ok");
    tr.appendChild(stCell);
    tbody.appendChild(tr);
  });
}

async function renderRounds() {
  try {
    const data = await api("rounds");
    const tbody = els.roundsBody;
    tbody.innerHTML = "";
    if (!data.runs || !data.runs.length) {
      tbody.appendChild(emptyRow(5, "还没有轮次记录"));
      return;
    }
    data.runs.forEach((r) => {
      const tr = document.createElement("tr");
      tr.appendChild(cell("第 " + r.round_no + " 轮" + (r.is_current ? "（当前）" : "")));
      const stCell = cell(r.status);
      stCell.dataset.tone = r.status === "active" ? "run" : (r.status === "closed" ? "ok" : "");
      tr.appendChild(stCell);
      tr.appendChild(cell(r.published ? "已公布" : "未公布"));
      tr.appendChild(cell(String(r.ranked_count)));
      const ops = document.createElement("td");
      if (r.published) {
        const view = document.createElement("a");
        view.href = "/api/run/round_scores?run_id=" + r.id;
        view.textContent = "查看";
        view.addEventListener("click", async (ev) => {
          ev.preventDefault();
          const d = await api("round_scores?run_id=" + r.id);
          if (d.scores) { renderScores({ published: true, scores: d.scores }); }
          els.opsNote.textContent = "已切换到第 " + r.round_no + " 轮成绩视图（仅供查看）";
        });
        const exp = document.createElement("a");
        exp.href = "/api/run/export?run_id=" + r.id;
        exp.textContent = "导出";
        exp.setAttribute("download", "");
        exp.style.marginLeft = "10px";
        ops.appendChild(view);
        ops.appendChild(exp);
      } else {
        ops.appendChild(document.createTextNode("-"));
      }
      tr.appendChild(ops);
      tbody.appendChild(tr);
    });
  } catch { /* 轮次列表失败不打断主轮询 */ }
}

/* ============ 控制操作 ============ */
async function doStart() {
  if (busy) return;
  setBusy(true);
  els.opsNote.textContent = "正在开始本轮实训…";
  try {
    const r = await api("start", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    els.opsNote.textContent = "第 " + r.round_no + " 轮已开始，学生端已解锁。";
    await poll();
  } catch (e) {
    els.opsNote.textContent = e.message || "开始失败";
  } finally {
    setBusy(false);
    syncButtons();
  }
}

function openCloseModal() {
  // 先探一次未完成名单：409 带名单时在弹窗里列出
  els.closeModalText.hidden = false;
  els.closeModalUnfinished.hidden = true;
  els.closeModalUfList.innerHTML = "";
  els.closeConfirm.disabled = false;
  els.closeConfirm.textContent = "确认结束并出分";
  els.closeModal.hidden = false;
  fetch("/api/run/roster").then((r) => r.json()).then((roster) => {
    const unfinished = (roster.students || []).filter((s) => !s.completed);
    if (unfinished.length) {
      els.closeModalText.hidden = true;
      els.closeModalUnfinished.hidden = false;
      els.closeModalUfList.innerHTML = "";
      unfinished.forEach((s) => {
        const li = document.createElement("li");
        li.textContent = s.name + "（" + s.email + "）当前第 " + (s.period ? s.period : 0) + "/7 期";
        els.closeModalUfList.appendChild(li);
      });
    }
  }).catch(() => { /* 拉不到名单就按常规确认走 */ });
}

async function doClose() {
  if (busy) return;
  setBusy(true);
  els.closeConfirm.disabled = true;
  els.closeConfirm.textContent = "正在结算…";
  try {
    const r = await api("close", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ force: !els.closeModalUnfinished.hidden })
    });
    els.closeModal.hidden = true;
    els.opsNote.textContent = "出分完成：已公布 " + r.ranked + " 名学生的成绩与排名"
      + (r.unfinished && r.unfinished.length ? ("；未完成 " + r.unfinished.length + " 人") : "")
      + "（满分线 " + Number(r.bench || 0).toLocaleString("zh-CN") + " 元）。";
    await poll();
  } catch (e) {
    const body = e.body || {};
    if (body.unfinished) {
      // 服务端预检名单：在弹窗里列出，教师再确认即强制结束
      els.closeModalText.hidden = true;
      els.closeModalUnfinished.hidden = false;
      els.closeModalUfList.innerHTML = "";
      body.unfinished.forEach((email) => {
        const li = document.createElement("li");
        li.textContent = email;
        els.closeModalUfList.appendChild(li);
      });
      els.closeConfirm.disabled = false;
      els.closeConfirm.textContent = "强制结束并出分";
      els.opsNote.textContent = "";
    } else {
      els.closeModal.hidden = true;
      els.opsNote.textContent = e.message || "结束失败";
    }
  } finally {
    setBusy(false);
    syncButtons();
  }
}

async function doResettle() {
  if (busy) return;
  setBusy(true);
  els.opsNote.textContent = "正在重新结算…";
  try {
    await api("resettle", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    els.opsNote.textContent = "重新结算完成：只重排名次，未改变已出分状态。";
    await poll();
  } catch (e) {
    els.opsNote.textContent = e.message || "重新结算失败";
  } finally {
    setBusy(false);
    syncButtons();
  }
}

async function doNext() {
  if (busy) return;
  setBusy(true);
  els.nextModal.hidden = true;
  els.opsNote.textContent = "正在开启下一轮…";
  try {
    const r = await api("next", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    els.opsNote.textContent = "第 " + r.round_no + " 轮已创建（waiting）。学生账号不变，开始后从第 1 期重新经营。";
    await poll();
  } catch (e) {
    els.opsNote.textContent = e.message || "开启失败";
  } finally {
    setBusy(false);
    syncButtons();
  }
}

/* busy 释放后按状态复位按钮可用性（renderState 只在 poll 里跑，防连点期间不覆盖） */
function syncButtons() {
  const can = { start: currentStatus === "waiting", close: currentStatus === "active",
                resettle: currentStatus === "closed", next: currentStatus === "closed" };
  els.btnStart.disabled = !can.start;
  els.btnClose.disabled = !can.close;
  els.btnResettle.disabled = !can.resettle;
  els.btnNext.disabled = !can.next;
}

/* ============ 小工具 ============ */
function cell(text) {
  const td = document.createElement("td");
  td.textContent = text;
  return td;
}
function emptyRow(span, text) {
  const tr = document.createElement("tr");
  const td = document.createElement("td");
  td.colSpan = span;
  td.className = "cell-empty";
  td.textContent = text;
  tr.appendChild(td);
  return tr;
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", init, { once: true });
} else {
  init();
}
