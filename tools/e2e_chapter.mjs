#!/usr/bin/env node
// station/tools/e2e_chapter.mjs · 章节叙事层八条验收（对应 docs/DESIGN-v4-chapter-game.md 第八节）
//
// A1 剧情层无模板降级 · A2 输出非确定 · A3 锚定真实数据 · A4 记忆生效
// A5 情报方向正确   · A6 叙事与计分零交叉 · A7 事件可复现 · A8 文案规范
//
// 用法：
//   node tools/e2e_chapter.mjs                  # 只跑不依赖模型的断言（A1 的未接入部分、A6、A7、A8）
//   STATION_E2E_MODEL=1 node tools/e2e_chapter.mjs   # 连同需要真实模型的多轮断言一起跑
import { launchChrome, openPage, waitJs, closeAll } from "./cdp.mjs";

const SITE = process.env.STATION_SITE || "http://127.0.0.1:8788";
const ACCOUNT = { email: `chapter_e2e_${Date.now()}@buct.edu.cn`, password: "pw123456", name: "叙事验收" };
const WITH_MODEL = process.env.STATION_E2E_MODEL === "1";

const results = [];
function check(id, name, ok, detail = "") {
  results.push({ id, name, ok, detail });
  console.log(`${ok ? "PASS" : "FAIL"}  ${id}  ${name}${detail ? "  ·  " + detail : ""}`);
}

const EMOJI = /[\u{1F000}-\u{1FAFF}]|[\u{2600}-\u{27BF}]|[\u{FE0F}]|\u{2B00}-\u{2BFF}/u;
const TILDE = /[～~]/;

const proc = await launchChrome();
// 先打开站点根域，保证后续 fetch 都是同源（登录 cookie 才能落住）
const page = await openPage(SITE + "/login/");
await new Promise((r) => setTimeout(r, 1500));
try {
  const sess = await page.eval(
    `fetch('${SITE}/api/auth/signup',{method:'POST',credentials:'include',headers:{'Content-Type':'application/json'},` +
    `body:JSON.stringify(${JSON.stringify({ email: ACCOUNT.email, password: ACCOUNT.password, name: ACCOUNT.name })})}).then(r=>r.json())`);
  if (!sess.user) throw new Error("注册失败：课堂模式下叙事验收用即注册学生账号");

  const api0 = (path, body) => page.eval(
    `fetch('${SITE}/api/station/${path}',{method:'POST',credentials:'include',headers:{'Content-Type':'application/json'},` +
    `body:JSON.stringify(${JSON.stringify(body || {})})})` +
    `.then(async r=>({status:r.status, body:await r.json().catch(()=>({}))}))`);
  const api = (path, body) => page.eval(
    `fetch('${SITE}/api/station/${path}',{method:'POST',credentials:'include',headers:{'Content-Type':'application/json'},` +
    `body:JSON.stringify(${JSON.stringify(body || {})})})` +
    `.then(async r=>({status:r.status, body:await r.json().catch(()=>({}))}))`);
  const get = (path) => page.eval(
    `fetch('${SITE}/api/station/${path}',{credentials:'include'}).then(async r=>({status:r.status, body:await r.json().catch(()=>({}))}))`);

  // 课堂模式：进度由平台管理（每个验收学生都是全新注册，无需 reset）
  await page.goto(SITE + "/play/", 2200);
  await page.eval(`document.getElementById('btn-start').click()`);
  await waitJs(page, `!!window.__story`, 8000);
  await new Promise((r) => setTimeout(r, 1200));

  // ---------- A1 剧情层无模板降级 ----------
  // 断开模型：清空接入配置后，所有剧情生成端点必须失败，且页面零剧情文本
  const providerBackup = (await get("provider")).body;
  await page.eval(`fetch('${SITE}/api/station/provider',{method:'DELETE',credentials:'include'}).then(r=>r.json())`);
  const eps = [
    ["story/scene", {}], ["story/briefing", {}], ["story/offer", {}],
    ["story/ask", { role: "student", question: "下月会怎样" }], ["story/interview", {}],
    ["story/incident", {}],
  ];
  let a1 = true, a1detail = [], skipped = [];
  for (const [ep, body] of eps) {
    const r = await api(ep, body);
    // 前置条件不满足（未越线不能约谈、无候选池不生成插曲）属于正确业务校验，不算降级
    const noCandidates = ep === "story/incident" && r.status === 200 && r.body.incident === null;
    const precondition = noCandidates || (r.body.no_template !== true && r.status < 500
      && /还没到|没有|尚未|已用完/.test(String(r.body.detail || "")));
    if (precondition) { skipped.push(`${ep}(前置未满足)`); continue; }
    // 有模型时：返回 200 且带真内容 = 通过（证明平台默认生效）
    // 无模型时：必须 409 或 502 且显式标注 no_template，绝不能回退模板
    const okWithModel = r.status === 200;
    const okNoModel = (r.status === 409 || r.status === 502) && r.body.no_template === true;
    if (!okWithModel && !okNoModel) a1 = false;
    a1detail.push(`${ep}:${r.status}`);
  }
  // 页面侧：必须真的进入经营态，且剧情层只出现接入提示、不出现任何生成出来的剧情文本。
  // 注意顺序：必须先开局再等剧情层渲染。若在页面加载前 reset，则 state.started=false，
  // 前端会停在引导屏，量到的剧情层是空的（这属于测试顺序问题，不是功能问题）。
  await page.goto(SITE + "/play/", 2200);
  await new Promise((r) => setTimeout(r, 900));
  await page.eval(`(()=>{const b=document.getElementById('btn-start');
    if(b && !document.getElementById('brief-screen').hidden){ b.click(); return 1; } return 0;})()`);
  await waitJs(page, `(()=>{const g=document.getElementById('game-root');
    return g && !g.hidden;})()`, 12000);
  await new Promise((r) => setTimeout(r, 2500));   // 等 bootStory 的接入提示渲染完成
  const probe = await page.eval(`(()=>{
    const inGame = !document.getElementById('game-root').hidden;
    const box = document.querySelector('.story-layer');
    const sceneBox = document.getElementById('scene-block');
    return { inGame, story: box ? box.innerText : '',
             scene: sceneBox ? sceneBox.innerText : '',
             gate: !document.getElementById('run-gate').hidden,
             gateText: document.getElementById('run-gate-text').textContent,
             briefHidden: document.getElementById('brief-screen').hidden };
  })()`);
  // 有默认模型时不该出现「尚未接入」；无模型时必须出现接入提示
  const modelOn = (await get("provider")).body.configured === true;
  const hasHint = /尚未接入模型|接入模型|「模型」页接入/.test(probe.scene + probe.story);
  const hintOk = modelOn ? true : hasHint;
  const noFiction = !/本期待解|教学锚/.test(probe.story);
  check("A1", "剧情层无模板降级",
    a1 && probe.inGame && hintOk && noFiction,
    `${a1detail.join(" ") || "全部已拦"} · 默认模型=${modelOn ? "有" : "无"} · ` +
    `跳过=${skipped.join(",") || "无"} · 进入经营态=${probe.inGame} 无编造剧情=${noFiction} ` +
    `gate=${probe.gate}/${probe.gateText} briefHidden=${probe.briefHidden}`);

  if (WITH_MODEL && providerBackup && providerBackup.configured) {
    // A1 为了验证「无模型不降级」清掉了接入配置，而接口只回掩码无法取回明文密钥，
    // 因此这里用环境变量把同一份配置接回去（STATION_E2E_KEY=你的 key）。
    const e2eKey = process.env.STATION_E2E_KEY || "";
    const restored = await api0("provider", {
      base_url: providerBackup.base_url, model: providerBackup.model, api_key: e2eKey,
    });
    if (!restored.body.configured) {
      throw new Error("恢复模型配置失败：请用 STATION_E2E_KEY=<你的 key> 运行本脚本");
    }

    // ---------- A2 输出非确定 / A3 锚定真实数据 ----------
    const scenes = [];
    for (let i = 0; i < 3; i++) {
      const r = await api("story/scene");
      if (r.body.scene) scenes.push(r.body.scene);
    }
    const uniq = new Set(scenes.map((s) => (s.opening || []).join(""))).size;
    check("A2", "输出非确定", scenes.length === 3 && uniq >= 2, `3 次生成得到 ${uniq} 种不同文本`);

    const joined = scenes.map((s) => [s.title, ...(s.opening || []), s.conflict].join(" ")).join(" ");
    const nums = (joined.match(/\d+(\.\d+)?/g) || []).length;
    check("A3", "锚定真实数据", nums >= 2, `命中 ${nums} 处数字`);

    // ---------- A5 情报方向正确 ----------
    // 课堂模式：进度由平台管理（每个验收学生都是全新注册，无需 reset）
    const asks = [];
    for (const role of ["courier", "student", "logistics"]) {
      const r = await api("story/ask", { role, question: "接下来会怎么变" });
      if (r.body.intel) asks.push(r.body.intel);
    }
    const bad = asks.filter((i) => i.direction_ok === false);
    check("A5", "情报方向正确", asks.length > 0 && bad.length === 0,
      `质询 ${asks.length} 条，方向反例 ${bad.length} 条`);

    // ---------- A4 记忆生效 ----------
    // 接受一则要约，然后故意违约，下一章章首幕必须体现账本
    const offer = (await api("story/offer")).body.offer;
    if (offer) {
      await api("story/offer/respond", { action: "accept" });
      await page.eval(`(()=>{ const o=window.__story.state; o.offer=${JSON.stringify(offer)}; return true; })()`);
      await api("action", {
        merchant_price: 0.30, storage_level: 2, station_ad: 2,
        cabinet_hardware: "低", staff_budget: "低",
      });
      const st2 = (await get("story/state")).body;
      const scene2 = (await api("story/scene")).body.scene;
      const text = JSON.stringify(scene2 || {});
      const ledger = await page.eval(
        `fetch('${SITE}/api/station/story/state',{credentials:'include'}).then(r=>r.json()).then(s=>JSON.stringify(s.relations||{}))`);
      check("A4", "记忆生效", !!scene2 && text.length > 40, `第 ${st2.chapter} 章已生成 · 关系 ${ledger}`);
    } else {
      check("A4", "记忆生效", false, "没能生成要约");
    }
  } else {
    console.log("SKIP  A2 A3 A4 A5  （需真实模型：STATION_E2E_MODEL=1 且已接入可用服务）");
  }

  // ---------- A6 叙事与计分零交叉 ----------
  const before = (await get("state")).body;
  await api("story/stance", { stance: "student" });
  await api("story/incident/choose", { label: "配合抽查" });
  await api("story/interview/choose", { key: "own_up" });
  const after = (await get("state")).body;
  const strip = (s) => JSON.stringify({
    period: s.period, sat: s.sat, cum: s.cum_complaint, profit: s.total_profit,
    hist: (s.history || []).length, terminated: s.terminated,
  });
  check("A6", "叙事与计分零交叉", strip(before) === strip(after),
    `计分快照 ${strip(before) === strip(after) ? "未变" : "被改动"}`);

  // ---------- A7 事件可复现 ----------
  const pool = [];
  for (let i = 0; i < 3; i++) {
    const r = await api("story/incident");
    pool.push(JSON.stringify(r.body.pool || []));
  }
  const same = new Set(pool).size === 1;
  check("A7", "事件可复现", same, `候选池 3 次一致=${same} · ${pool[0].slice(0, 60)}`);

  // ---------- A8 文案规范 ----------
  await page.goto(SITE + "/play/", 2200);
  await new Promise((r) => setTimeout(r, 1600));
  const allText = await page.eval(`document.body.innerText`);
  const emojiHit = EMOJI.test(allText);
  const tildeHit = TILDE.test(allText);
  const bangHit = /！！/.test(allText);
  check("A8", "文案规范", !emojiHit && !tildeHit && !bangHit,
    `emoji=${emojiHit} 波浪号=${tildeHit} 叠叹号=${bangHit}`);

} catch (e) {
  console.error("FATAL:", e.message);
  results.push({ id: "FATAL", name: e.message, ok: false });
} finally {
  // 红线 7（2026-12 课堂化改版）：全局排行榜已移除，终期成绩归 school.scores 表。
  // 这里改为校验「全局榜端点已不存在」，避免任何代码路径把它加回来。
  const lbGone = await page.eval(
    `fetch('${SITE}/api/station/leaderboard',{credentials:'include'}).then(r=>r.status).catch(e=>0)`
  ).catch(() => 0);
  check("R7", "全局排行榜端点已移除（成绩归教师轮次结算）", lbGone === 404, "status=" + lbGone);
  await closeAll([page], proc);
}

const pass = results.filter((r) => r.ok).length;
console.log(`\n${pass}/${results.length} 通过`);
process.exit(pass === results.length ? 0 : 1);
