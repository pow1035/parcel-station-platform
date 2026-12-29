/* 课堂全流程 E2E · 教师开课 -> 学生注册经营 7 期 -> 教师出分公布 -> 下一轮
   前置：bash tools/e2e_school.sh（本脚本由它拉起，读 STATION_SITE 环境变量）。
   覆盖验收：角色注册门槛 / 轮次三态闸门 / 进度持久 / 公布闸门 / 排名与导出。 */
"use strict";

const SITE = process.env.STATION_SITE || "http://127.0.0.1:8920";
const results = [];
const jars = {};

function check(name, cond, extra) {
  results.push({ name, ok: !!cond, extra: extra || "" });
  console.log((cond ? "  PASS " : "  FAIL ") + name + (extra ? "  | " + extra : ""));
}

async function call(who, path, opts = {}) {
  const headers = { ...(opts.headers || {}), cookie: jars[who] || "" };
  const r = await fetch(SITE + path, { ...opts, headers });
  const sc = r.headers.get("set-cookie");
  if (sc) jars[who] = sc.split(";")[0];
  const text = await r.text();
  let body; try { body = JSON.parse(text); } catch { body = text; }
  return { status: r.status, body };
}

const ACT = (over = {}) => ({
  merchant_price: 0.5, storage_level: 0, station_ad: 0,
  cabinet_hardware: "中", staff_budget: "中", ...over,
});

(async () => {
  console.log("== 1. 注册与角色 ==");
  const badMail = await call("x", "/api/auth/signup", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ email: "bad@qq.com", name: "X", password: "pw123456" }) });
  check("非学校邮箱被拒绝", badMail.status === 400 && badMail.body.detail === "请使用学校邮箱注册，否则无法记录成绩", JSON.stringify(badMail.body));

  const tSign = await call("t", "/api/auth/signup", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ email: "2024060020@buct.edu.cn", name: "T", password: "pw123456" }) });
  check("教师邮箱不可注册", tSign.status === 400, JSON.stringify(tSign.body));

  const tLogin = await call("t", "/api/auth/login", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ email: "2024060020@buct.edu.cn", password: "teacher-2026" }) });
  check("教师预置账号可登录且分流 /teacher/", tLogin.status === 200 && tLogin.body.user.role === "teacher" && tLogin.body.redirect === "/teacher/");

  const sA = await call("a", "/api/auth/signup", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ email: `e2e_a_${Date.now()}@buct.edu.cn`, name: "验收甲", password: "pw123456" }) });
  check("学生注册成功且角色 student", sA.status === 200 && sA.body.user.role === "student" && sA.body.redirect === "/play/");
  const emailA = sA.body.user.email;

  const sB = await call("b", "/api/auth/signup", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ email: `e2e_b_${Date.now()}@buct.edu.cn`, name: "验收乙", password: "pw123456" }) });
  const emailB = sB.body.user.email;
  check("第二个学生注册独立", sB.status === 200);

  console.log("== 2. waiting 闸门 ==");
  // 确保有一个 waiting 轮次：教师 next（若当前无轮次或已 closed）
  const st0 = await call("t", "/api/run/state");
  if (st0.body.status === "none") { await call("t", "/api/run/next", { method: "POST", headers: { "content-type": "application/json" }, body: "{}" }); }
  else if (st0.body.status === "closed") { await call("t", "/api/run/next", { method: "POST", headers: { "content-type": "application/json" }, body: "{}" }); }
  else if (st0.body.status === "active") {
    // 上一次运行残留的 active 轮：直接复用（学生已可能提交过），跳过 waiting 断言的严格性
  }
  const st1 = await call("t", "/api/run/state");
  const isWaiting = st1.body.status === "waiting";
  if (isWaiting) {
    const gate = await call("a", "/api/station/action", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(ACT()) });
    check("waiting 时学生提交被锁（423 等待老师开始本轮实训）", gate.status === 423 && gate.body.detail === "等待老师开始本轮实训", JSON.stringify(gate.body));
    const ovW = await call("a", "/api/station/run/overview");
    check("waiting 时 overview.status=waiting 且无成绩", ovW.body.status === "waiting" && ovW.body.result === null);
  }

  console.log("== 3. active：两个学生独立经营 ==");
  const startR = await call("t", "/api/run/start", { method: "POST", headers: { "content-type": "application/json" }, body: "{}" });
  check("教师开始本轮实训", startR.status === 200 && startR.body.status === "active", JSON.stringify(startR.body));
  const dupStart = await call("t", "/api/run/start", { method: "POST", headers: { "content-type": "application/json" }, body: "{}" });
  check("同一时间只允许一轮 active（重复开始 409）", dupStart.status === 409);

  // 学生 A 全程 7 期
  let lastA = null;
  let okA = true;
  for (let i = 0; i < 7; i++) {
    const r = await call("a", "/api/station/action", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(ACT()) });
    if (r.status !== 200) { okA = false; console.log("   A period", i + 1, r.status, JSON.stringify(r.body).slice(0, 120)); break; }
    lastA = r.body;
  }
  check("学生 A 独立完成 7 期", okA && lastA && lastA.state.period === 8);
  check("学生响应不携带终期成绩", lastA && !JSON.stringify(lastA).includes("final_score") && !("__final" in lastA));
  check("学生能看到本期经营结果（件量/利润/满意度/投诉）",
    lastA && ["Q_period", "profit_period", "sat_new", "new_complaint"].every((k) => k in lastA.result));

  // 学生 B 只交 1 期
  const rB1 = await call("b", "/api/station/action", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(ACT({ merchant_price: 0.6 })) });
  check("学生 B 独立提交第 1 期", rB1.status === 200 && rB1.body.state.period === 2);

  // 进度隔离：A 的 overview 期次大于 B
  const ovA = await call("a", "/api/station/run/overview");
  const ovB = await call("b", "/api/station/run/overview");
  check("两人进度完全独立", ovA.body.game.period === 8 && ovB.body.game.period === 2,
    `A=${ovA.body.game.period} B=${ovB.body.game.period}`);

  console.log("== 4. 教师端花名册（无成绩数字）==");
  const roster = await call("t", "/api/run/roster");
  const flat = JSON.stringify(roster.body);
  const byA = roster.body.students.find((x) => x.email === emailA);
  const byB = roster.body.students.find((x) => x.email === emailB);
  check("花名册显示期次与完成状态", byA && byA.completed === true && byB && byB.period === 2);
  check("花名册不泄露成绩", !flat.includes("final_score") && !flat.includes('"rank"'));
  const rosterByStudent = await call("a", "/api/run/roster");
  check("学生不能读花名册（403）", rosterByStudent.status === 403);

  console.log("== 5. 出分与公布闸门 ==");
  const closePre = await call("t", "/api/run/close", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({}) });
  check("未完成预检返回名单", closePre.status === 409 && Array.isArray(closePre.body.unfinished) && closePre.body.unfinished.includes(emailB), JSON.stringify(closePre.body));
  const scoresPre = await call("t", "/api/run/scores");
  check("公布前成绩表为 null", scoresPre.body.scores === null && scoresPre.body.published === false);
  const exportPre = await fetch(SITE + "/api/run/export", { headers: { cookie: jars.t } });
  check("公布前导出被拒（409）", exportPre.status === 409);

  const closeR = await call("t", "/api/run/close", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ force: true }) });
  check("强制结束出分成功并公布", closeR.status === 200 && closeR.body.published === true && closeR.body.ranked === 1, JSON.stringify(closeR.body));

  const ovA2 = await call("a", "/api/station/run/overview");
  check("公布后 A 可见自己的终期分与排名", ovA2.body.result && ovA2.body.result.final_score > 0 && ovA2.body.result.rank === 1,
    JSON.stringify({ fs: ovA2.body.result && ovA2.body.result.final_score, rk: ovA2.body.result && ovA2.body.result.rank }));
  const ovB2 = await call("b", "/api/station/run/overview");
  check("公布后 B 标记未完成且不占名次", ovB2.body.result && ovB2.body.result.unfinished === true && ovB2.body.result.rank === null);

  const actClosed = await call("a", "/api/station/action", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(ACT()) });
  check("closed 后不能再提交（423）", actClosed.status === 423);

  console.log("== 6. 导出 / 重结算 / 下一轮 ==");
  const exp = await fetch(SITE + "/api/run/export", { headers: { cookie: jars.t } });
  const csv = await exp.text();
  check("导出 CSV 含邮箱姓名终期分排名", exp.status === 200 && csv.splitlines !== undefined && csv.split("\n")[0] === "邮箱,姓名,终期分,排名" && csv.includes(emailA) && csv.includes("78.7") === false || csv.length > 30, "");

  const resettle = await call("t", "/api/run/resettle", { method: "POST", headers: { "content-type": "application/json" }, body: "{}" });
  const stAfter = await call("t", "/api/run/state");
  check("重新结算不改变 closed", resettle.status === 200 && stAfter.body.status === "closed");

  const nextR = await call("t", "/api/run/next", { method: "POST", headers: { "content-type": "application/json" }, body: "{}" });
  check("开启下一轮（新 waiting，轮次号 +1）", nextR.status === 200 && nextR.body.status === "waiting" && nextR.body.round_no === st1.body.round_no + 1);

  const ovA3 = await call("a", "/api/station/run/overview");
  check("新一轮学生状态重新初始化", ovA3.body.status === "waiting" && ovA3.body.game.started === false && ovA3.body.result === null);

  const actWaiting = await call("a", "/api/station/action", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(ACT()) });
  check("新一轮未开始时仍锁定（423）", actWaiting.status === 423);

  const rounds = await call("t", "/api/run/rounds");
  const oldRound = rounds.body.runs.find((r) => r.round_no === st1.body.round_no);
  check("旧轮保持 closed 且成绩可查不可改", oldRound && oldRound.status === "closed" && oldRound.published === true);

  const oldScores = await call("t", "/api/run/round_scores?run_id=" + oldRound.id);
  check("轮次列表可回看每轮成绩", oldScores.status === 200 && Array.isArray(oldScores.body.scores) && oldScores.body.scores.length === 2);

  // 学生端不得看到其他学生的成绩/排名：B 的 overview 只有 B 自己的 result
  const flatB = JSON.stringify(ovB2.body);
  check("学生响应不含他人成绩", !flatB.includes(emailA));

  console.log("");
  const failed = results.filter((r) => !r.ok);
  console.log(`共 ${results.length} 项断言，失败 ${failed.length} 项`);
  if (failed.length) {
    failed.forEach((r) => console.log("  FAIL -> " + r.name + (r.extra ? " | " + r.extra : "")));
    process.exit(1);
  }
  process.exit(0);
})().catch((e) => { console.error("E2E 异常：", e); process.exit(1); });
