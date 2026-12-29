/* 教师控制台逻辑：读登录态 → 校验 teacher 角色 → 轮次开关 + 统一结算 + 排名渲染。
   非教师账号只读轮次状态，改动按钮全部禁用（站点层也已 403 兜底）。 */

const $ = (id) => document.getElementById(id);

async function api(path, options = {}) {
  const opt = Object.assign({ credentials: "include" }, options);
  if (opt.body && typeof opt.body !== "string") {
    opt.body = JSON.stringify(opt.body);
    opt.headers = Object.assign({ "Content-Type": "application/json" }, opt.headers || {});
  }
  const r = await fetch("/api/station/" + path, opt);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || ("请求失败 " + r.status));
  return data;
}

function fmtMoney(v) {
  return Number(v || 0).toLocaleString("zh-CN", { maximumFractionDigits: 0 });
}

let isTeacher = false;

async function checkAuth() {
  const box = $("auth-state");
  try {
    const r = await fetch("/api/auth/session", { credentials: "include" });
    const d = await r.json();
    if (!d.authenticated) {
      box.textContent = "未登录 · 请先用教师账号登录";
      box.className = "console-auth is-denied";
      return false;
    }
    isTeacher = d.user && d.user.role === "teacher";
    box.textContent = d.user.name + " · " + (isTeacher ? "教师" : "学生（只读）");
    box.className = "console-auth " + (isTeacher ? "is-teacher" : "is-denied");
    return true;
  } catch (e) {
    box.textContent = "登录态读取失败";
    box.className = "console-auth is-denied";
    return false;
  }
}

function renderRound(cs) {
  const box = $("round-state");
  const stateTxt = !cs.control_enabled
    ? "未启用控制：全班自由练习，不限制执行。"
    : (cs.round_open
        ? "第 " + cs.round_no + " 轮进行中——学生可以执行新一期。"
        : "第 " + cs.round_no + " 轮已截止——学生暂不能执行新一期" + (cs.settled ? "（已结算）" : "（等待结算）") + "。");
  box.innerHTML = "";
  box.appendChild(document.createTextNode(stateTxt));
  if (cs.opened_at) {
    const p = document.createElement("div");
    p.style.cssText = "font-size:.75rem;color:var(--on-dark-faint,#8a8f98);margin-top:4px";
    p.textContent = "开启 " + cs.opened_at + (cs.closed_at ? " · 截止 " + cs.closed_at : "");
    box.appendChild(p);
  }
  $("btn-open").disabled = !isTeacher;
  $("btn-open-new").disabled = !isTeacher;
  $("btn-close").disabled = !isTeacher || (cs.control_enabled && !cs.round_open);
  if (cs.control_enabled && cs.round_open) $("btn-open").disabled = true;
}

async function renderSettle() {
  const box = $("settle-info");
  box.textContent = "加载中…";
  try {
    const d = await api("console/settle");
    box.innerHTML = "";
    box.appendChild(document.createTextNode(
      "已有 " + d.records + " 条成绩 · 当前最高存活利润 " + fmtMoney(d.best_survival_profit) +
      " 元 · 本次结算将采用基准线 " + fmtMoney(d.bench) + " 元"));
    $("btn-settle").disabled = !isTeacher || !d.records;
  } catch (e) {
    box.textContent = e.message;
    $("btn-settle").disabled = true;
  }
}

function renderRanking(ranking, bench) {
  const body = $("ranking-body");
  body.innerHTML = "";
  if (!ranking || !ranking.length) {
    body.textContent = "还没有成绩。学生跑完一局完整经营后，这里会出现名次。";
    return;
  }
  const t = document.createElement("table");
  t.className = "ranking-table";
  t.innerHTML = "<thead><tr><th>名次</th><th>累计利润</th><th>利润分</th><th>综合分</th><th>平均满意度</th><th>状态</th></tr></thead>";
  const tb = document.createElement("tbody");
  ranking.forEach(function (r) {
    const tr = document.createElement("tr");
    if (r.terminated) tr.className = "out";
    [r.rank, fmtMoney(r.total_profit) + " 元", r.profit_score, r.final_score,
     (r.sat_avg != null ? Number(r.sat_avg).toFixed(1) : "-"),
     r.terminated ? "出局" : "存活"].forEach(function (v, i) {
      const td = document.createElement("td");
      td.textContent = v;
      if (i === 3) td.style.fontWeight = "600";
      tr.appendChild(td);
    });
    tb.appendChild(tr);
  });
  t.appendChild(tb);
  body.appendChild(t);
  const note = document.createElement("p");
  note.className = "console-note";
  note.textContent = "按基准线 " + fmtMoney(bench) + " 元统一结算 · 出局组综合分记 0，只列过程分。";
  body.appendChild(note);
}

async function loadRankingIfAny() {
  // 页面载入时如果上一轮已结算，直接把排名带出来
  try {
    const cs = await api("console/round");
    renderRound(cs);
    if (cs.settled) {
      const d = await api("console/settle");
      // settle 接口是预览；排名要从结算结果拿——预览没有 ranking，读排行榜手动排序兜底
      const lb = await api("leaderboard");
      const recs = (lb.records || []).slice().sort(function (a, b) {
        return (b.final_score || 0) - (a.final_score || 0) || (b.total_profit || 0) - (a.total_profit || 0);
      });
      renderRanking(recs.map(function (r, i) {
        return { rank: i + 1, total_profit: r.total_profit, profit_score: r.profit_score,
                 final_score: r.final_score, sat_avg: r.sat_avg, terminated: r.terminated };
      }), cs.last_bench || d.bench);
    } else {
      const lb = await api("leaderboard");
      if ((lb.records || []).length) {
        const recs = lb.records.slice().sort(function (a, b) {
          return (b.total_profit || 0) - (a.total_profit || 0);
        });
        renderRanking(recs.map(function (r, i) {
          return { rank: i + 1, total_profit: r.total_profit, profit_score: r.profit_score,
                   final_score: r.final_score, sat_avg: r.sat_avg, terminated: r.terminated };
        }), null);
      }
    }
  } catch (e) { /* 只读兜底失败不阻塞页面 */ }
}

async function bind() {
  $("btn-open").addEventListener("click", async function () {
    this.disabled = true;
    try { renderRound(await api("console/round/open", { method: "POST", body: {} })); }
    catch (e) { alert(e.message); }
    this.disabled = !isTeacher;
  });
  $("btn-open-new").addEventListener("click", async function () {
    this.disabled = true;
    try { renderRound(await api("console/round/open", { method: "POST", body: { new_round: true } })); }
    catch (e) { alert(e.message); }
    this.disabled = !isTeacher;
  });
  $("btn-close").addEventListener("click", async function () {
    this.disabled = true;
    try { renderRound(await api("console/round/close", { method: "POST", body: {} })); }
    catch (e) { alert(e.message); }
    this.disabled = false;
  });
  $("btn-settle").addEventListener("click", async function () {
    this.disabled = true;
    this.textContent = "结算中…";
    try {
      const d = await api("console/settle", { method: "POST", body: {} });
      renderRanking(d.ranking, d.bench);
      renderSettle();
    } catch (e) { alert(e.message); }
    this.textContent = "按基准带结算并生成排名";
    this.disabled = !isTeacher;
  });
}

(async function init() {
  const ok = await checkAuth();
  if (!ok) return;
  try { renderRound(await api("console/round")); } catch (e) { $("round-state").textContent = e.message; }
  await renderSettle();
  await loadRankingIfAny();
  await bind();
})();
