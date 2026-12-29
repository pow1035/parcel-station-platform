/* 剧情主流层 · 交互脚本
   信息架构照 C app.py：旁白条、结算数据条、三方角色反馈、教练复盘卡、裁定与出局提示。
   业务数据全部来自内核 API（GET state / POST action / POST reset / GET manual / GET llm/status）；
   结算数字禁止前端编造，旁白使用模板化文案。 */
(function () {
  "use strict";

  var TOTAL_PERIODS = 7;
  var WARN_LINE = 50;      // 预警线（口径照 C config：预警 50 / 约谈 100 / 清退 140）
  var MEET_LINE = 100;
  // 三方角色头像（与 story.js 保持一致，结算记录里也要有面孔）
  var ROLE_AVATAR = {
    courier: "/images/avatar_courier.webp",
    student: "/images/avatar_student.webp",
    logistics: "/images/avatar_logistics.webp"
  };
  var MOCK = !!new URLSearchParams(location.search).get("mock");
  var MOCK_DATA = window.__STATION_MOCK || null;
  var MOCK_MANUAL = window.__STATION_MOCK_MANUAL || null;

  // mock 推进游标（test-only）
  var mockActionIndex = 0;

  var els = {};
  var state = null;          // 内核跨期状态
  var runStatus = "none";    // none / waiting / active / closed（整轮状态，2 秒轮询）
  var publishedResult = null;// 教师公布后的本人终期结果（closed 时由 overview 带回）
  var llmChecked = false;
  var llmBannerShown = false;
  var busy = false;
  var bootPhase = "loading"; // loading / locked-waiting / playing / closed-view
  var overviewTimer = null;

  function $(id) { return document.getElementById(id); }

  function init() {
    els.briefScreen = $("brief-screen");
    els.btnStart = $("btn-start");
    els.btnBriefManual = $("btn-brief-manual");
    els.gameRoot = $("game-root");
    els.llmBanner = $("llm-banner");
    els.llmBannerClose = $("llm-banner-close");
    els.stPeriod = $("st-period");
    els.stTotal = $("st-total");
    els.stSat = $("st-sat");
    els.stComplaint = $("st-complaint");
    els.stProfit = $("st-profit");
    els.stBadge = $("st-badge");
    els.stLlm = $("st-llm");
    els.stLlmText = $("st-llm-text");
    els.btnManual = $("btn-manual");
    els.feed = $("feed");
    els.finalScreen = $("final-screen");
    els.actionPanel = $("action-panel");
    els.apPeriod = $("ap-period");
    els.ctlPrice = $("ctl-price");
    els.ctlPriceVal = $("ctl-price-val");
    els.deviceLockNote = $("device-lock-note");
    els.btnRun = $("btn-run");
    els.runNote = $("run-note");
    els.drawerBackdrop = $("drawer-backdrop");
    els.manualDrawer = $("manual-drawer");
    els.drawerClose = $("drawer-close");
    els.manualBody = $("manual-body");
    els["seg-storage"] = $("seg-storage");
    els["seg-ad"] = $("seg-ad");
    els["seg-device"] = $("seg-device");
    els["seg-staff"] = $("seg-staff");
    // 决策台新增：档位读数、升降档箭头、保本推导、矛盾栏
    els.readStaff = $("read-staff");
    els.readDevice = $("read-device");
    els.readStorage = $("read-storage");
    els.readAd = $("read-ad");
    els.flowStaff = $("flow-staff");
    els.flowDevice = $("flow-device");
    els.flowStorage = $("flow-storage");
    els.flowAd = $("flow-ad");
    els.ctlPriceFlow = $("ctl-price-flow");
    els.beList = $("be-list");
    els.apConflictText = $("ap-conflict-text");
    els.chapterMap = $("chapter-map");
    els.stRound = $("st-round");
    // 课堂模式：整轮闸门覆盖层（waiting / closed 提示）
    els.runGate = $("run-gate");
    els.runGateText = $("run-gate-text");

    els.stTotal.textContent = String(TOTAL_PERIODS);
    buildSeg("seg-storage", els, ["0 档", "1 档", "2 档"], [0, 1, 2]);
    buildSeg("seg-ad", els, ["0 档", "1 档", "2 档"], [0, 1, 2]);
    buildSeg("seg-device", els, ["低", "中", "高"], ["低", "中", "高"]);
    buildSeg("seg-staff", els, ["低", "中", "高"], ["低", "中", "高"]);

    els.btnStart.addEventListener("click", startGame);
    els.btnBriefManual.addEventListener("click", openManual);
    els.btnManual.addEventListener("click", openManual);
    els.drawerClose.addEventListener("click", closeManual);
    els.drawerBackdrop.addEventListener("click", closeManual);
    els.llmBannerClose.addEventListener("click", function () { els.llmBanner.hidden = true; });
    els.ctlPrice.addEventListener("input", function () {
      els.ctlPriceVal.textContent = Number(els.ctlPrice.value).toFixed(2);
      renderDecisionHints();
      renderBreakEven();
    });
    els.btnRun.addEventListener("click", runPeriod);

    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape") {
        if (els.manualDrawer.classList.contains("is-open")) closeManual();
      }
    });

    startOverviewPolling();
  }

  /* ================= 课堂轮次轮询（2 秒） =================
     waiting：页面锁定；active：进入经营；closed：展示已公布终期结果。 */
  function startOverviewPolling() {
    var tick = function () {
      if (MOCK) { applyOverview(mockOverview()); return; }
      fetch("/api/station/run/overview", { cache: "no-store" }).then(function (r) {
        if (r.status === 401) { location.href = "/login/"; throw new Error("unauthorized"); }
        return r.json();
      }).then(function (ov) {
        applyOverview(ov);
      }).catch(function (err) {
        if (err && err.message === "unauthorized") return;
        els.runNote.textContent = err.message || "轮次状态读取失败";
      });
    };
    tick();
    if (overviewTimer) clearInterval(overviewTimer);
    overviewTimer = setInterval(tick, 2000);
  }

  function mockOverview() {
    if (window.__mockRunStatus === "closed") {
      return { ok: true, status: "closed", round_no: 1, published: true, result: window.__mockResult };
    }
    return { ok: true, status: "active", round_no: 1, published: false, result: null };
  }

  function applyOverview(ov) {
    if (!ov || ov.ok !== true) return;
    var prevStatus = runStatus;
    runStatus = ov.status || "none";
    publishedResult = ov.result || null;
    if (runStatus === "waiting" || runStatus === "none") {
      bootPhase = "locked-waiting";
      showRunGate(runStatus === "waiting"
        ? "等待老师开始本轮实训"
        : "等待老师开启轮次：当前还没有进行中的实训");
      return;
    }
    if (runStatus === "closed") {
      // closed：锁定输入，展示已公布结果（若有）；底部决策台一并收起，避免误以为还能继续决策
      els.runGate.hidden = true;   // 不挡已公布的结果视图；提交锁死由服务端 423 保证
      if (els.actionPanel) els.actionPanel.hidden = true;
      hideGameChrome();
      if (publishedResult) {
        showPublishedResult(publishedResult);
      } else {
        // 本轮已出分但该生无成绩行（未参与经营）：给出明确状态而非误导文案
        showClosedNoResult();
      }
      bootPhase = "closed-view";
      return;
    }
    // active：正常经营视图（bootPhase 交给 loadState/showGame 在数据到位后再切 playing）
    els.runGate.hidden = true;
    if (els.actionPanel) els.actionPanel.hidden = false;
    if (bootPhase === "loading" || bootPhase === "closed-view" || bootPhase === "locked-waiting" || state === null) {
      loadState();
    } else if (prevStatus !== "active") {
      loadState();   // 轮次状态切换（如教师重新开始）：以服务端为准刷新
    }
  }

  function showRunGate(message) {
    els.briefScreen.hidden = true;
    els.gameRoot.hidden = true;
    els.finalScreen.hidden = true;
    els.runGate.hidden = false;
    els.runGateText.textContent = message;
  }

  /* closed 但本人无成绩行（本轮没参与经营）：清晰告知，不出现误导的「等待开始」。 */
  function showClosedNoResult() {
    els.briefScreen.hidden = true;
    els.gameRoot.hidden = true;
    els.finalScreen.hidden = false;
    els.finalScreen.dataset.published = "";
    var box = els.finalScreen;
    box.innerHTML = "";
    var card = document.createElement("div");
    card.className = "final-card";
    var tag = document.createElement("div");
    tag.className = "f-tag";
    tag.textContent = "本轮实训 · 已结束";
    var p = document.createElement("p");
    p.className = "final-sub";
    p.textContent = "本轮实训已结束出分。你在这轮没有开始经营，所以没有成绩记录；等老师开启下一轮后从第 1 期开始即可。";
    card.appendChild(tag);
    card.appendChild(p);
    box.appendChild(card);
  }

  function hideGameChrome() {
    els.gameRoot.hidden = true;
    els.briefScreen.hidden = true;
  }

  /* closed 公布视图：复用终期屏，分数一律来自后端 my_result（后端未公布时为 null）。 */
  function showPublishedResult(result) {
    els.finalScreen.hidden = false;
    els.actionPanel.hidden = true;
    var box = els.finalScreen;
    if (box.dataset.published === "1") return;   // 已渲染过，不重复重建（保留纪事）
    box.dataset.published = "1";
    box.innerHTML = "";
    var detail = result.detail || {};
    var card = document.createElement("div");
    card.className = "final-card";
    var head = document.createElement("div");
    head.className = "final-head";
    var tag = document.createElement("div");
    tag.className = "f-tag";
    tag.textContent = "本轮实训 · 终期结果";
    var num = document.createElement("div");
    num.className = "final-score";
    num.textContent = result.final_score != null ? Number(result.final_score).toFixed(1) : "-";
    var sub = document.createElement("p");
    sub.className = "final-sub";
    if (result.unfinished) sub.textContent = "未完成本轮实训，不参与排名";
    else if (result.terminated) sub.textContent = "中途出局，综合分记 0，不参与排名";
    else sub.textContent = "综合评分 = 利润 50% + 主观评价 50%" +
      (detail.bench ? " · 满分线 " + fmtNum(detail.bench, 0) + " 元" : "") +
      (result.rank != null ? " · 班级排名第 " + result.rank + " 名" : " · 未参与排名");
    head.appendChild(tag);
    head.appendChild(num);
    head.appendChild(sub);
    card.appendChild(head);

    var grid = document.createElement("div");
    grid.className = "final-grid";
    [
      { k: "累积利润得分（50%）", v: detail.profit_score != null ? Number(detail.profit_score).toFixed(1) : "-", d: "累计利润 " + fmtNum(detail.total_profit, 0) + " 元" },
      { k: "主观评价得分（50%）", v: detail.subj_score != null ? Number(detail.subj_score).toFixed(1) : "-", d: detail.sat_avg != null ? ("平均满意度 " + Number(detail.sat_avg).toFixed(1) + " · 投诉 " + fmtNum(detail.cum, 0) + " 起") : "" }
    ].forEach(function (c) {
      var d0 = document.createElement("div");
      d0.className = "final-cell";
      var k = document.createElement("div"); k.className = "k"; k.textContent = c.k;
      var v = document.createElement("div"); v.className = "v"; v.textContent = c.v;
      var d = document.createElement("div"); d.className = "d"; d.textContent = c.d || "";
      d0.appendChild(k); d0.appendChild(v); d0.appendChild(d);
      grid.appendChild(d0);
    });
    card.appendChild(grid);

    var note = document.createElement("p");
    note.className = "final-sub";
    note.style.marginTop = "14px";
    note.textContent = "等待老师开启下一轮后，将从第 1 期重新开始经营（账号与本轮成绩保留）。";
    card.appendChild(note);

    // 复盘与知识清单：出分后学生也要能看到（纪事 + 知识清单表 + 附件下载）。
    // 未参与本轮的学生（无成绩行）没有经营记录，跳过这两块。
    if (result.email || detail.periods != null) {
      var recapBox = document.createElement("div");
      recapBox.id = "recap-block";
      recapBox.className = "recap-block";
      card.appendChild(recapBox);
      loadRecap(recapBox);

      var glossBox = document.createElement("div");
      glossBox.id = "glossary-block";
      glossBox.className = "recap-block";
      card.appendChild(glossBox);
      loadGlossary(glossBox);
    }

    box.appendChild(card);
  }

  /* ================= API 层 ================= */

  function api(path, options) {
    if (MOCK) return mockApi(path, options || {});
    return fetch("/api/station/" + path, options).then(function (res) {
      if (res.status === 401) { location.href = "/login/"; throw new Error("unauthorized"); }
      if (!res.ok) {
        return res.json().catch(function () { return {}; }).then(function (body) {
          throw new Error(body.detail || ("接口错误 " + res.status));
        });
      }
      return res.json();
    }).catch(function (err) {
      /* 不做「假数据兜底」：内核不可达就如实报错，页面上不会出现编造的结算数字。
         ?mock=1 是仅供自动化自测的显式开关，生产路径不会自动进入。 */
      throw err;
    });
  }

  // test-only：mock 路由，响应结构与契约一致（统一返回 Promise）
  function mockApi(path, options) {
    if (path === "state") {
      if (window.__mockForceStarted) return Promise.resolve(clone(MOCK_DATA.stateStarted));
      return Promise.resolve(clone(MOCK_DATA.stateFresh));
    }
    if (path === "llm/status") return Promise.resolve(clone(MOCK_DATA.llmStatus));
    if (path === "manual") return Promise.resolve(clone(MOCK_MANUAL));
    if (path === "reset") {
      window.__mockForceStarted = false;
      mockActionIndex = 0;
      return Promise.resolve({ ok: true });
    }
    if (path === "action" && options.method === "POST") {
      var body = JSON.parse(options.body || "{}");
      var step = MOCK_DATA.actions[Math.min(mockActionIndex, MOCK_DATA.actions.length - 1)];
      mockActionIndex += 1;
      window.__mockForceStarted = true;
      var result = clone(step.result);
      var st = clone(step.state);
      var last = mockActionIndex >= MOCK_DATA.actions.length;
      var resp = { result: result, state: st };
      if (last) {
        // 终期：打上 final_round；终期分不再由前端出（教师统一出分）
        st.final_round = true;
      }
      result.__period = Math.min(mockActionIndex, MOCK_DATA.actions.length);
      result.__params = body;
      return Promise.resolve(resp);
    }
    return Promise.reject(new Error("未知接口 " + path));
  }

  function clone(v) { return JSON.parse(JSON.stringify(v)); }

  /* ================= 状态装载与视图切换 ================= */

  function loadState() {
    api("state").then(function (s) {
      // 已在经营视图（用户点过「进入第 1 期」）时不把页面弹回引导屏：
      // 视图归属由 bootPhase 决定，loadState 只负责对齐数据。
      state = s;
      if (bootPhase === "playing") {
        renderAll();
        return;
      }
      if (!s.started) {
        bootPhase = "brief";
        showBrief();
      } else {
        bootPhase = "playing";
        showGame();
      }
    }).catch(function (err) {
      showFatal(err.message || "状态读取失败");
    });
  }

  function showBrief() {
    els.briefScreen.hidden = false;
    els.gameRoot.hidden = true;
  }

  /* 恢复已有存档：刷新页面或换设备回来时不能把进度丢掉（进度在平台数据库）。
     已结束（出局 / 走完 7 章）只提示等教师出分，终期评分不在这里展示。 */
  function showGame() {
    els.briefScreen.hidden = true;
    els.gameRoot.hidden = false;
    renderAll();
    checkLlm();
    bootStory();
  }

  function showFatal(msg) {
    els.briefScreen.hidden = false;
    els.gameRoot.hidden = true;
    var p = document.createElement("p");
    p.className = "drawer-empty";
    p.style.marginTop = "18px";
    p.textContent = msg;
    els.briefScreen.querySelector(".brief-body").appendChild(p);
  }

  function startGame() {
    // 课堂模式：没有「重开一局」。开档仅是进入第 1 期行动台的视图切换，
    // 进度本身由平台管理（服务端数据库 + run 闸门），服务端状态经 2 秒轮询对齐。
    var enter = function () {
      els.briefScreen.hidden = true;
      els.gameRoot.hidden = false;
      renderAll();
      scrollFeedToBottom();
      checkLlm();
      bootStory();
    };
    if (MOCK) {
      window.__mockForceStarted = true;
      mockActionIndex = 0;
      state = clone(MOCK_DATA.stateStarted);
      enter();
      return;
    }
    if (runStatus !== "active") {
      els.runNote.textContent = runStatus === "waiting" ? "等待老师开始本轮实训" : "本轮已结束出分";
      return;
    }
    // 进入行动台视图；数据由轮询与随后的 loadState 对齐（state 为空时先给初值占位）
    bootPhase = "playing";
    if (!state) {
      state = { started: false, period: 1, sat: 80, cum_complaint: 0, total_profit: 0, consec_loss: 0, sat_low_streak: 0, device_floor: "低", terminated: false, final_round: false, history: [] };
    }
    enter();
  }

  /* ================= 渲染 ================= */

  function renderAll() {
    renderStatusBar();
    renderVitals();
    renderFeed();
    renderActionPanel();
    syncConflictColumn();
  }

  /* ============ 叙事层接线 ============
     叙事层只渲染 Agent 输出；没有模型时显示接入提示，不生成任何替代文案（A1）。 */
  function bootStory() {
    if (!window.__story) return;
    window.__story.init({
      api: api,
      hooks: {
        cumAtRisk: function () { return Number((state && state.cum_complaint) || 0) >= 50; },
        onSynced: function (S) { syncConflictColumn(S); }
      }
    });
    loadManual().then(function () {
      window.__story.load().then(function () {
        renderDecisionHints();
        renderBreakEven();
        maybePromptInterview();
      });
    });
  }

  /* 章首幕里的「待解矛盾」搬到决策台左栏，决策时不必回头翻剧情 */
  function syncConflictColumn(S) {
    if (!els.apConflictText) return;
    var st = S || (window.__story && window.__story.state);
    var sc = st && st.scene;
    if (sc && sc.conflict) {
      els.apConflictText.textContent = sc.conflict;
      els.apConflictText.classList.remove("is-empty");
    } else {
      els.apConflictText.textContent = "生成章首幕后，这里会列出你必须取舍的两件事。";
      els.apConflictText.classList.add("is-empty");
    }
  }

  /* 投诉越过预警线时，约谈面板自动出现（强制分支的入口） */
  function maybePromptInterview() {
    var st = window.__story && window.__story.state;
    if (!st || st.interview) return;
    if (Number((state && state.cum_complaint) || 0) < 50) return;
    var box = document.getElementById("interview-block");
    if (box && !box.children.length) {
      window.__story.renderAll();
    }
  }

  function loadManual() {
    if (manualCache) return Promise.resolve(manualCache);
    return api("manual").then(function (m) {
      manualCache = m || null;
      return manualCache;
    }).catch(function () { return null; });
  }

  function statusTone() {
    var cum = Number(state.cum_complaint || 0);
    if (cum >= MEET_LINE) return "meeting";
    if (cum >= WARN_LINE) return "warning";
    return "normal";
  }

  function statusText() {
    var t = statusTone();
    return t === "meeting" ? "约谈" : (t === "warning" ? "预警" : "正常");
  }

  /* ============ 经营体征可视化 ============
     全部为已有结算数字的可视化，不产生任何新数值（结算一律来自内核接口）。 */
  function renderVitals() {
    var sat = Number(state.sat != null ? state.sat : 80);
    var cum = Number(state.cum_complaint || 0);
    var profit = Number(state.total_profit || 0);

    // 满意度环：半径 16 的周长约 100.5，用 dashoffset 表达百分比
    var arc = document.getElementById("vital-sat-arc");
    var satEl = document.getElementById("vital-sat");
    if (arc) {
      var C = 2 * Math.PI * 16;
      var pct = Math.max(0, Math.min(100, sat)) / 100;
      arc.setAttribute("stroke-dasharray", C.toFixed(2));
      arc.setAttribute("stroke-dashoffset", (C * (1 - pct)).toFixed(2));
      arc.dataset.tone = sat >= 75 ? "ok" : (sat >= 50 ? "warn" : "bad");
    }
    if (satEl) {
      satEl.textContent = sat.toFixed(1);
      satEl.dataset.tone = sat >= 75 ? "ok" : (sat >= 50 ? "warn" : "bad");
    }

    // 投诉刻度：以清退线 140 为满量程，三条线按 50/100/140 定位
    var cEl = document.getElementById("vital-complaint-v");
    var cBar = document.getElementById("vital-complaint-bar");
    if (cEl) cEl.textContent = fmtNum(cum, 0);
    if (cBar) {
      var cp = Math.max(0, Math.min(100, cum / 140 * 100));
      cBar.style.width = cp.toFixed(1) + "%";
      cBar.dataset.tone = cum >= 100 ? "bad" : (cum >= 50 ? "warn" : "ok");
    }

    // 利润：数值 + 七章走势迷你折线
    var pEl = document.getElementById("vital-profit");
    if (pEl) {
      pEl.textContent = fmtNum(profit, 0);
      pEl.dataset.tone = profit < 0 ? "bad" : "ok";
    }
    var spark = document.getElementById("vital-spark");
    if (spark) {
      var hist = (state && state.history) || [];
      var acc = 0;
      var pts = hist.map(function (h) {
        acc += Number((h.result && h.result.profit_period) || 0);
        return acc;
      });
      spark.innerHTML = "";
      // 只有 1 期数据画不出走势，用一个刻度标签占位，避免"看起来坏了"
      if (pts.length < 2) {
        spark.setAttribute("data-empty", "1");
        var t = document.createElementNS("http://www.w3.org/2000/svg", "text");
        t.setAttribute("x", "52"); t.setAttribute("y", "23");
        t.setAttribute("text-anchor", "middle");
        t.setAttribute("class", "spark-hint");
        t.textContent = pts.length ? "1 期" : "暂无数据";
        spark.appendChild(t);
        return;
      }
      spark.removeAttribute("data-empty");
      if (pts.length >= 1) {
        var lo = Math.min.apply(null, pts.concat([0]));
        var hi = Math.max.apply(null, pts.concat([0]));
        var span = (hi - lo) || 1;
        var W = 132, H = 36, pad = 3;
        var n = pts.length;
        var d = pts.map(function (v, i) {
          var x = n > 1 ? pad + (W - pad * 2) * (i / (n - 1)) : W / 2;
          var y = pad + (H - pad * 2) * (1 - (v - lo) / span);
          return (i ? "L" : "M") + x.toFixed(1) + " " + y.toFixed(1);
        }).join(" ");
        var NS = "http://www.w3.org/2000/svg";
        var zero = document.createElementNS(NS, "line");
        var zy = pad + (H - pad * 2) * (1 - (0 - lo) / span);
        zero.setAttribute("x1", pad); zero.setAttribute("x2", W - pad);
        zero.setAttribute("y1", zy.toFixed(1)); zero.setAttribute("y2", zy.toFixed(1));
        zero.setAttribute("class", "spark-zero");
        spark.appendChild(zero);
        var path = document.createElementNS(NS, "path");
        path.setAttribute("d", d);
        path.setAttribute("class", "spark-line");
        path.dataset.tone = profit < 0 ? "bad" : "ok";
        spark.appendChild(path);
        // 每个数据点都补一个小圆点，静止画面也能看出这是一条走势
        pts.forEach(function (v, i) {
          var dot1 = document.createElementNS(NS, "circle");
          var dx = n > 1 ? pad + (W - pad * 2) * (i / (n - 1)) : W / 2;
          var dy = pad + (H - pad * 2) * (1 - (v - lo) / span);
          dot1.setAttribute("cx", dx.toFixed(1));
          dot1.setAttribute("cy", dy.toFixed(1));
          dot1.setAttribute("r", i === n - 1 ? "2.6" : "1.8");
          dot1.setAttribute("class", "spark-dot");
          dot1.dataset.tone = profit < 0 ? "bad" : "ok";
          spark.appendChild(dot1);
        });
        if (n === 1) {
          var dot = document.createElementNS(NS, "circle");
          dot.setAttribute("cx", String(W / 2));
          dot.setAttribute("cy", pad + (H - pad * 2) * (1 - (pts[0] - lo) / span));
          dot.setAttribute("r", "2.4");
          dot.setAttribute("class", "spark-dot");
          dot.dataset.tone = profit < 0 ? "bad" : "ok";
          spark.appendChild(dot);
        }
      }
    }
  }

  function renderStatusBar() {
    var sat = state.sat != null ? state.sat : (state.student_satisfaction != null ? state.student_satisfaction : "-");
    els.stPeriod.textContent = String(Math.min(state.period || 1, TOTAL_PERIODS));  // 第 x/7 期（外层模板含总期数）
    if (els.stRound) els.stRound.textContent = runStatus === "active" ? ("进行中 · 第 " + Math.min(state.period || 1, TOTAL_PERIODS) + "/7 期") : "";
    els.stSat.textContent = typeof sat === "number" ? sat.toFixed(1) : String(sat);
    els.stComplaint.textContent = fmtNum(state.cum_complaint || 0, 0);
    els.stProfit.textContent = fmtNum(state.total_profit || 0, 0);
    els.stBadge.dataset.state = statusTone();
    els.stBadge.textContent = statusText();
    if (state.terminated) {
      els.stBadge.dataset.state = "meeting";
      els.stBadge.textContent = "已出局";
    }
  }

  function checkLlm() {
    if (llmChecked) return;
    llmChecked = true;
    api("llm/status").then(function (s) {
      var ok = !!(s && s.available);
      els.stLlm.classList.toggle("is-off", !ok);
      els.stLlmText.textContent = ok ? "模型在线" : "未接入模型";
      /* 未接入模型：给一条直接可点的说明，不拿本地模板冒充模型输出 */
      if (!ok && !llmBannerShown) {
        llmBannerShown = true;
        els.llmBanner.hidden = false;
      }
    }).catch(function () {
      els.stLlm.classList.add("is-off");
      els.stLlmText.textContent = "未接入模型";
    });
  }

  /* 章名与开场一律来自导演 Agent（叙事层），前端不再持有任何剧情文案。
     没生成过章首幕时退化为中性刻度，不编造剧情（验收 A1）。 */
  var CHAPTER_FALLBACK = ["第一", "第二", "第三", "第四", "第五", "第六", "第七"];

  function narrateFor(period) {
    var st = window.__story && window.__story.state;
    var sc = st && st.scene;
    if (sc && st.chapter === period && sc.title) {
      return "第" + (CHAPTER_FALLBACK[period - 1] || period) + "期 · " + sc.title;
    }
    var titles = (st && st.chapterTitles) || [];
    for (var i = 0; i < titles.length; i++) {
      if (Number(titles[i].chapter) === period && titles[i].title) {
        return "第" + (CHAPTER_FALLBACK[period - 1] || period) + "期 · " + titles[i].title;
      }
    }
    return "第 " + period + " 期 · 尚未生成章首幕";
  }

  function paramsLine(params) {
    if (!params) return "";
    var p = [];
    p.push("单价 " + Number(params.merchant_price != null ? params.merchant_price : (params.p_m || 0)).toFixed(2) + " 元");
    p.push("保管 " + (params.storage_level != null ? params.storage_level : params.storage) + " 档");
    p.push("广告 " + (params.station_ad != null ? params.station_ad : params.A) + " 档");
    p.push("设备 " + (params.cabinet_hardware || params.H || "-"));
    p.push("员工 " + (params.staff_budget || params.S || "-"));
    return p.join(" · ");
  }

  function renderFeed() {
    var feed = els.feed;
    feed.innerHTML = "";
    var hist = (state && state.history) || [];
    if (!hist.length) {
      var empty = document.createElement("p");
      empty.className = "drawer-empty";
      empty.style.padding = "26px 0";
      empty.textContent = "剧情尚未开始。在下方决策台完成第 1 期的决策并执行后，这里会解锁本期的结算记录。";
      feed.appendChild(empty);
      return;
    }
    hist.forEach(function (item, i) {
      feed.appendChild(periodBlock(item.period, item.result, item.params, i === hist.length - 1));
    });
  }

  function periodBlock(period, r, params, isLatest) {
    var block = document.createElement("section");
    block.className = "period-block";
    block.setAttribute("data-period", String(period));

    // 1. 旁白条（模板化文案 + 决策摘要；结算数字一律来自 API）
    var head = document.createElement("div");
    head.className = "block-head";
    var no = document.createElement("span");
    no.className = "period-no";
    no.textContent = "第 " + period + "/7 期 · 结算";
    var narr = document.createElement("span");
    narr.className = "narr";
    narr.textContent = narrateFor(period);
    head.appendChild(no);
    head.appendChild(narr);
    var sum = document.createElement("p");
    sum.className = "ctl-note";
    sum.style.margin = "8px 0 0 17px";
    sum.textContent = paramsLine(params);
    block.appendChild(head);
    block.appendChild(sum);

    // 2. 结算数据条（等宽数字）
    var grid = document.createElement("div");
    grid.className = "dstats";
    var satChange = Number(r.sat_change || 0);
    var cells = [
      { k: "月快件量", v: fmtNum(r.Q_period, 0) + " 件" },
      { k: "收入", v: fmtNum(r.income_period, 0) + " 元" },
      { k: "成本", v: fmtNum(r.cost_period, 0) + " 元" },
      { k: "月利润", v: fmtNum(r.profit_period, 0) + " 元", tone: Number(r.profit_period) < 0 ? "down" : (Number(r.profit_period) > 0 ? "up" : "") },
      { k: "满意度", v: Number(r.sat_new).toFixed(1) + "（" + (satChange >= 0 ? "+" : "") + satChange.toFixed(1) + "）", tone: satChange < 0 ? "down" : (satChange > 0 ? "up" : "") },
      { k: "新增投诉", v: fmtNum(r.new_complaint, 0) + " 起", tone: Number(r.new_complaint) > 0 ? "down" : "" }
    ];
    cells.forEach(function (c) {
      var d = document.createElement("div");
      d.className = "dstat";
      var k = document.createElement("span");
      k.className = "k";
      k.textContent = c.k;
      var v = document.createElement("b");
      v.className = "v" + (c.tone ? " " + c.tone : "");
      v.textContent = c.v;
      d.appendChild(k);
      d.appendChild(v);
      grid.appendChild(d);
    });
    block.appendChild(grid);

    // 3. 三方角色反馈（名字 + 正文，无气泡容器）
    var cast = document.createElement("div");
    cast.className = "cast";
    [
      { role: "courier", name: "快递商", tag: "上游渠道", text: r.feedback_courier },
      { role: "student", name: "学生", tag: "需求侧", text: r.feedback_student },
      { role: "logistics", name: "学校后勤", tag: "监管方", text: r.feedback_logistics }
    ].forEach(function (row) {
      var line = document.createElement("div");
      line.className = "cast-row";
      line.dataset.role = row.role;
      var av = document.createElement("div");
      av.className = "cast-avatar";
      var img = document.createElement("img");
      img.src = ROLE_AVATAR[row.role];
      img.alt = "";
      img.loading = "lazy";
      av.appendChild(img);
      line.appendChild(av);
      var nm = document.createElement("div");
      nm.className = "cast-name";
      nm.appendChild(document.createTextNode(row.name));
      var tag = document.createElement("small");
      tag.textContent = row.tag;
      nm.appendChild(tag);
      // 反馈正文走极简 Markdown 渲染（表格/加粗/列表），escapeHtml 在渲染器内转义，安全
      var tx = document.createElement("div");
      tx.className = "cast-text md";
      tx.innerHTML = renderMarkdown(String(row.text || "（无反馈）"));
      line.appendChild(nm);
      line.appendChild(tx);
      cast.appendChild(line);
    });
    block.appendChild(cast);

    // 4. 教练复盘卡（Markdown 极简渲染，过滤 emoji）
    var card = document.createElement("div");
    card.className = "coach-card";
    var label = document.createElement("div");
    label.className = "coach-label";
    var lt = document.createElement("span");
    lt.className = "t";
    lt.textContent = "教练复盘";
    var src = document.createElement("span");
    src.className = "src";
    src.textContent = "AI 生成 · 仅供参考";
    label.appendChild(lt);
    label.appendChild(src);
    var md = document.createElement("div");
    md.className = "md";
    md.innerHTML = renderMarkdown(String(r.coach_report || "（无复盘）"));
    card.appendChild(label);
    card.appendChild(md);
    block.appendChild(card);

    // 5. 裁判定性 + 出局提示（仅最新一期）
    if (isLatest) {
      if (r.judge_reason) {
        var jl = document.createElement("p");
        jl.className = "judge-line";
        var b = document.createElement("b");
        b.textContent = "裁判定性：";
        jl.appendChild(b);
        jl.appendChild(document.createTextNode(String(r.judge_reason)));
        block.appendChild(jl);
      }
      if (r.game_over) {
        block.appendChild(gameOverCard(r));
      }
    }
    return block;
  }

  function gameOverCard(r) {
    var card = document.createElement("div");
    card.className = "game-over-card";
    var tag = document.createElement("div");
    tag.className = "go-tag";
    tag.textContent = "GAME OVER · 经营终止";
    var word = document.createElement("div");
    word.className = "go-word";
    word.textContent = "驿站出局";
    var reason = document.createElement("p");
    reason.className = "go-reason";
    reason.textContent = String(r.end_reason || "经营触及出局线，本局结束。");
    card.appendChild(tag);
    card.appendChild(word);
    card.appendChild(reason);
    return card;
  }

  /* ================= 行动台 ================= */

  function buildSeg(id, root, labels, values) {
    var wrap = root[id];
    wrap.innerHTML = "";
    labels.forEach(function (label, i) {
      var b = document.createElement("button");
      b.type = "button";
      b.textContent = label;
      b.dataset.value = String(values[i]);
      b.setAttribute("aria-pressed", "false");
      b.addEventListener("click", function () {
        if (b.disabled) return;
        wrap.dataset.value = String(values[i]);
        syncSeg(root, id);
        renderDecisionHints();
        renderBreakEven();
      });
      wrap.appendChild(b);
    });
    syncSeg(root, id);
  }

  function syncSeg(root, id) {
    var wrap = root[id];
    var cur = String(wrap.dataset.value);
    Array.prototype.forEach.call(wrap.children, function (b) {
      b.setAttribute("aria-pressed", b.dataset.value === cur ? "true" : "false");
    });
  }

  function setSeg(id, value) {
    els[id].dataset.value = String(value);
    syncSeg(els, id);
  }

  function getSeg(id) { return els[id].dataset.value; }

  function renderActionPanel() {
    var period = Math.min(state.period || 1, TOTAL_PERIODS);
    els.apPeriod.textContent = String(period);
    // 设备档棘轮：历史最高档（device_floor）以下的选项全部禁用，只能持平或升档
    var floor = state.device_floor || "低";
    var rank = { "低": 0, "中": 1, "高": 2 };
    var floorRank = rank[floor] != null ? rank[floor] : 0;
    var segDevice = els["seg-device"];
    segDevice.querySelectorAll("button").forEach(function (b) {
      var v = b.dataset.value;
      var below = rank[v] != null && rank[v] < floorRank;
      b.disabled = below;
      b.title = below ? "设备档只能持平或升档：历史最高档为「" + floor + "」，新一轮才会重置" : "";
    });
    els.deviceLockNote.hidden = floorRank < 1;
    if (floorRank >= 1) {
      var floorName = floorRank >= 2 ? "高" : "中";
      els.deviceLockNote.textContent = "设备档只能持平或升档（历史最高档「" + floorName + "」，下一轮重置）";
      if (rank[getSeg("seg-device")] < floorRank) setSeg("seg-device", floorName);
    }
    // 整轮闸门：只有 run active 且经营未结束才允许执行
    var over = state.terminated || (state.period || 1) > TOTAL_PERIODS;
    var gateClosed = runStatus !== "active";
    els.btnRun.disabled = over || busy || gateClosed;
    els.btnRun.textContent = "";
    var label = over ? "经营已结束"
      : (gateClosed ? (runStatus === "waiting" ? "等待老师开始" : "本轮已结束出分")
                    : "执行第 " + period + " 期");
    els.btnRun.appendChild(document.createTextNode(label));
    renderDecisionHints();
    renderBreakEven();
  }

  /* ============ 决策台：档位读数、升/降档箭头、保本线推导 ============
     全部为衍生展示，数据只来自 GET /manual 的常量与本地控件值，
     不参与任何结算（契约：结算数字一律来自内核接口）。 */

  var manualCache = null;

  /* tiers_table.rows 按 低/0 → 高/2 升序（低档 0 元在前），档位名直接作下标 */
  function tierIndex(level) { return level === "低" ? 0 : (level === "中" ? 1 : 2); }
  function revIndex(v) { return Number(v) === 0 ? 0 : (Number(v) === 1 ? 1 : 2); }

  function tierRow(i) {
    if (!manualCache || !manualCache.tiers_table) return null;
    var rows = manualCache.tiers_table.rows || [];
    return rows[i] || null;
  }

  function flowArrow(prev, cur, labels) {
    if (prev == null) return "";
    var a = labels.indexOf(String(prev)), b = labels.indexOf(String(cur));
    if (a < 0 || b < 0 || a === b) return "· 维持";
    return b < a ? "↑ 升档" : "↓ 降档";
  }

  function renderDecisionHints() {
    if (!manualCache) return;
    var p = state.prev_staff, d = state.prev_device;
    var pa = state.prev_ad, ps = state.prev_storage;
    var LEVELS = ["低", "中", "高"];

    var staff = tierRow(tierIndex(getSeg("seg-staff")));
    if (els.readStaff) {
      els.readStaff.textContent = staff
        ? fmtNum(staff.staff.cost_per_period, 0) + "元 · 错件" +
          (staff.staff.error_rate * 100).toFixed(0) + "% · 服务" + staff.staff.service_quality +
          " · 不满" + (staff.staff.dissat * 100).toFixed(0) + "%"
        : "";
    }
    if (els.flowStaff) els.flowStaff.textContent = flowArrow(p, getSeg("seg-staff"), LEVELS);

    var dev = tierRow(tierIndex(getSeg("seg-device")));
    if (els.readDevice) {
      els.readDevice.textContent = dev
        ? fmtNum(dev.device.cost_per_period, 0) + "元 · " +
          dev.device.pickup_minutes.toFixed(1) + "分 · 不满" + (dev.device.dissat * 100).toFixed(0) + "%"
        : "";
    }
    if (els.flowDevice) els.flowDevice.textContent = flowArrow(d, getSeg("seg-device"), LEVELS);

    var st = tierRow(revIndex(getSeg("seg-storage")));
    if (els.readStorage) {
      els.readStorage.textContent = st
        ? st.storage.rate_per_piece.toFixed(2) + "元/件 · 不满" +
          (st.storage.dissat * 100).toFixed(0) + "% · 投诉" + st.storage.complaint
        : "";
    }
    if (els.flowStorage) els.flowStorage.textContent = flowArrow(ps, getSeg("seg-storage"), ["0", "1", "2"]);

    var ad = tierRow(revIndex(getSeg("seg-ad")));
    if (els.readAd) {
      els.readAd.textContent = ad
        ? "+" + fmtNum(ad.ad.income_per_period, 0) + "元 · 不满" +
          (ad.ad.dissat * 100).toFixed(0) + "% · 投诉" + ad.ad.complaint
        : "";
    }
    if (els.flowAd) els.flowAd.textContent = flowArrow(pa, getSeg("seg-ad"), ["0", "1", "2"]);

    // 单价：快递商单件利润的实时推导（纯公式，0.7 元临界点来自 config）
    if (els.ctlPriceFlow) {
      var pm = Number(els.ctlPrice.value);
      var up = 0.7 - pm;
      els.ctlPriceFlow.textContent = "快递商单件利润 " + up.toFixed(3) + " 元" +
        (up <= 0 ? " · 渠道退出" : (up < 0.05 ? " · 逼近临界" : ""));
      els.ctlPriceFlow.className = "ctl-flow" + (up <= 0.05 ? " is-risk" : "");
    }
  }

  /* 保本线推导：月成本 / 单件收入，全部由 manual 常量算出，标记为推导值 */
  function renderBreakEven() {
    if (!manualCache || !els.beList) return;
    var kp = manualCache.key_params || {};
    var fx = kp.fixed_cost || {};
    var ratio = (kp.break_even && kp.break_even.bill_ratio != null) ? kp.break_even.bill_ratio : 0.2;
    var days = (kp.period_semantics && kp.period_semantics.days_per_period) || 30;
    var base = Number(fx.total != null ? fx.total : 30400);

    var staff = tierRow(tierIndex(getSeg("seg-staff")));
    var dev = tierRow(tierIndex(getSeg("seg-device")));
    var stor = tierRow(revIndex(getSeg("seg-storage")));
    var staffCost = staff ? Number(staff.staff.cost_per_period) : 0;
    var devCost = dev ? Number(dev.device.cost_per_period) : 0;
    var storRate = stor ? Number(stor.storage.rate_per_piece) : 0;
    var pm = Number(els.ctlPrice.value);

    var monthCost = base + staffCost + devCost;
    var unitIncome = pm + storRate * ratio;      // 每件收入 = 派费 + 保管费按件计收
    var beQ = unitIncome > 0 ? monthCost / unitIncome : 0;
    var beDay = beQ / days;

    var rows = [
      { k: "月固定成本", v: fmtNum(monthCost, 0) + " 元" },
      { k: "每件收入", v: unitIncome.toFixed(3) + " 元" },
      { k: "保本月件量", v: fmtNum(beQ, 0) + " 件" },
      { k: "保本日均", v: fmtNum(beDay, 0) + " 件" }
    ];
    // 与上期实际日均对比，让"高定价低件量"的陷阱可见
    var last = lastResult();
    var lastQ = Number((last && last.Q_period) || 0);
    if (lastQ > 0) {
      var lastDay = lastQ / days;
      rows.push({
        k: "上期实际日均",
        v: fmtNum(lastDay, 0) + " 件",
        risk: lastDay < beDay
      });
    }
    els.beList.innerHTML = "";
    rows.forEach(function (r) {
      var d = document.createElement("div");
      var k = document.createElement("span");
      k.className = "be-k";
      k.textContent = r.k;
      var v = document.createElement("b");
      v.className = "be-v" + (r.risk ? " is-risk" : "");
      v.textContent = r.v;
      d.appendChild(k);
      d.appendChild(v);
      els.beList.appendChild(d);
    });

    // 结论行：把两个日均直接比出安全余量，玩家不用自己算
    if (lastQ > 0) {
      var margin = (lastDay - beDay) / beDay;
      var verdict = document.createElement("p");
      verdict.className = "be-verdict";
      verdict.dataset.tone = margin >= 0 ? "ok" : "bad";
      verdict.textContent = margin >= 0
        ? "安全余量 " + (margin * 100).toFixed(0) + "% · 高于保本线"
        : "缺口 " + Math.abs(margin * 100).toFixed(0) + "% · 低于保本线";
      els.beList.appendChild(verdict);
    }
  }

  function lastResult() {
    var hist = (state && state.history) || [];
    return hist.length ? hist[hist.length - 1].result : null;
  }

  function runPeriod() {
    if (busy) return;
    if (runStatus !== "active") {
      els.runNote.textContent = runStatus === "waiting" ? "等待老师开始本轮实训" : "本轮已结束出分，不能再提交";
      return;
    }
    busy = true;
    els.runNote.textContent = "";
    var body = {
      merchant_price: Number(els.ctlPrice.value),
      storage_level: Number(getSeg("seg-storage")),
      station_ad: Number(getSeg("seg-ad")),
      cabinet_hardware: getSeg("seg-device"),
      staff_budget: getSeg("seg-staff")
    };
    els.btnRun.disabled = true;
    /* 执行期的「正在思考」反馈：模型通常要 5-20 秒，按钮与提示都给出明确进行态 */
    els.btnRun.classList.add("is-busy");
    els.btnRun.textContent = "推理中";
    els.runNote.classList.add("is-thinking");
    els.runNote.textContent = "正在推演本期经营结果";
    var period = Math.min(state.period || 1, TOTAL_PERIODS);
    api("action", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
      .then(function (res) {
        var r = res.result || {};
        var st = res.state || {};
        state.history = state.history || [];
        state.history.push({ period: period, params: body, result: r });
        state.period = st.period != null ? st.period : period + 1;
        state.sat = st.sat != null ? st.sat : r.sat_new;
        state.cum_complaint = st.cum_complaint != null ? st.cum_complaint : r.cum_complaint_new;
        state.total_profit = st.total_profit != null ? st.total_profit : r.total_profit_new;
        state.consec_loss = st.consec_loss != null ? st.consec_loss : r.consec_loss;
        state.sat_low_streak = st.sat_low_streak != null ? st.sat_low_streak : r.sat_low_streak;
        state.device_floor = st.device_floor || state.device_floor || "低";
        state.terminated = !!st.terminated || !!r.game_over;
        state.final_round = !!st.final_round;
        renderAll();
        els.runNote.classList.remove("is-thinking");
        if (state.terminated) {
          els.runNote.textContent = "本局已出局：经营触及出局线。终期成绩以教师统一出分为准。";
        } else if (state.final_round) {
          els.runNote.textContent = "全部 7 期完成。终期成绩以教师统一出分为准。";
        } else {
          els.runNote.textContent = "";
        }
        scrollFeedToBottom();
        // 新一章开始：重新拉叙事层（章号已变，章首幕需要重生成）
        if (window.__story) {
          window.__story.load().then(function () {
            renderDecisionHints();
            renderBreakEven();
            maybePromptInterview();
          });
        }
      })
      .catch(function (err) {
        els.runNote.classList.remove("is-thinking");
        els.runNote.textContent = err.message || "执行失败，请重试";
      })
      .then(function () {
        busy = false;
        els.btnRun.classList.remove("is-busy");
        renderActionPanel();
      });
  }

  /* 旧前端自动出分已移除：终期分只在教师「结束本轮实训并出分」事务里统一计算。
     closed 公布视图由 showPublishedResult（overview 轮询驱动）渲染；
     这里保留一个兼容包装：公布结果里附带 detail 时补齐纪事与知识清单容器。 */
  function showFinal(score, period) {
    // 兼容入口：走与公布视图同一渲染，分数只来自后端公布数据
    showPublishedResult({
      final_score: score && score.final_score,
      unfinished: false,
      terminated: !!(score && score.terminated),
      rank: score && score.rank != null ? score.rank : null,
      detail: score || {}
    });
    var recapBox = document.getElementById("recap-block");
    var glossBox = document.getElementById("glossary-block");
    if (!recapBox && els.finalScreen.querySelector(".final-card")) {
      recapBox = document.createElement("div");
      recapBox.id = "recap-block";
      recapBox.className = "recap-block";
      els.finalScreen.querySelector(".final-card").appendChild(recapBox);
      glossBox = document.createElement("div");
      glossBox.id = "glossary-block";
      glossBox.className = "recap-block";
      els.finalScreen.querySelector(".final-card").appendChild(glossBox);
      loadRecap(recapBox);
      loadGlossary(glossBox);
    }
  }

  /* 知识清单：直接渲染课程组《知识清单简短》表 5-1（静态数据，不依赖模型），
     顶部提供《三课详细框架及知识》附件下载（复盘参考）。 */
  function loadGlossary(box) {
    box.innerHTML = "";
    var h = document.createElement("h3");
    h.className = "recap-h";
    h.textContent = "知识清单";
    box.appendChild(h);

    // 附件下载（详细版课程文档，复盘参考）
    var attach = document.createElement("p");
    attach.className = "gloss-attach";
    var a = document.createElement("a");
    a.href = "/docs/curriculum/驿站风云_三课详细框架及知识.docx";
    a.download = "驿站风云_三课详细框架及知识.docx";
    a.textContent = "附件：驿站风云 三课详细框架及知识（docx，复盘深度参考）";
    attach.appendChild(a);
    box.appendChild(attach);

    var data = window.KNOWLEDGE_TABLE;
    if (!data || !data.rows || !data.rows.length) {
      var p0 = document.createElement("p");
      p0.className = "recap-empty";
      p0.textContent = "知识清单数据未加载，请刷新页面重试。";
      box.appendChild(p0);
      return;
    }
    var note = document.createElement("p");
    note.className = "gloss-note";
    note.textContent = data.note || "";
    box.appendChild(note);

    var wrap = document.createElement("div");
    wrap.className = "gloss-table-wrap";
    var t = document.createElement("table");
    t.className = "gloss-table";
    var thead = document.createElement("thead");
    var trh = document.createElement("tr");
    (data.columns || []).forEach(function (col) {
      var th = document.createElement("th");
      th.textContent = col;
      trh.appendChild(th);
    });
    thead.appendChild(trh);
    t.appendChild(thead);
    var tbody = document.createElement("tbody");
    data.rows.forEach(function (row) {
      var tr = document.createElement("tr");
      row.forEach(function (cell, i) {
        var td = document.createElement(i === 0 ? "th" : "td");
        if (i === 0) td.scope = "row";
        td.textContent = cell;
        tr.appendChild(td);
      });
      tbody.appendChild(tr);
    });
    t.appendChild(tbody);
    wrap.appendChild(t);
    box.appendChild(wrap);
  }

  /* 终局纪事：Agent 生成叙事，C 的 build_final_review 提供课程复盘。
     没有模型时只显示接入提示，绝不拿模板填故事（验收 A1）。 */
  function loadRecap(box) {
    box.innerHTML = "";
    var loading = document.createElement("p");
    loading.className = "recap-loading";
    loading.textContent = "正在写这一局的纪事";
    box.appendChild(loading);

    api("story/recap").then(function (r) {
      box.innerHTML = "";
      var rc = r.recap;
      if (!rc) {
        appendRecapError(box, r.error || "尚未接入模型，纪事没有生成。请到「模型」页接入后重试。");
      } else {
        var h = document.createElement("h3");
        h.className = "recap-h";
        h.textContent = "七章纪事";
        box.appendChild(h);
        (rc.chronicle || []).forEach(function (line) {
          var p = document.createElement("p");
          p.className = "recap-p";
          p.textContent = line;
          box.appendChild(p);
        });

        var ed = rc.endings || {};
        if (Object.keys(ed).length) {
          var h2 = document.createElement("h3");
          h2.className = "recap-h";
          h2.textContent = "人物结局";
          box.appendChild(h2);
          [
            ["courier", "快递商"], ["student", "学生"], ["logistics", "后勤"]
          ].forEach(function (pair) {
            if (!ed[pair[0]]) return;
            var row = document.createElement("p");
            row.className = "recap-end";
            var b = document.createElement("b");
            b.textContent = pair[1];
            row.appendChild(b);
            row.appendChild(document.createTextNode(ed[pair[0]]));
            box.appendChild(row);
          });
        }

        var cs = rc.concepts || [];
        if (cs.length) {
          var h3 = document.createElement("h3");
          h3.className = "recap-h";
          h3.textContent = "这一局踩到的知识点";
          box.appendChild(h3);
          var ul = document.createElement("ul");
          ul.className = "recap-concepts";
          cs.forEach(function (c) {
            var li = document.createElement("li");
            li.textContent = c.name + (c.where ? "（" + c.where + "）" : "");
            ul.appendChild(li);
          });
          box.appendChild(ul);
        }
      }

      // C 的详细课程复盘（build_final_review），原样渲染 Markdown
      if (r.review) {
        var h4 = document.createElement("h3");
        h4.className = "recap-h";
        h4.textContent = "课程复盘";
        box.appendChild(h4);
        var md = document.createElement("div");
        md.className = "md recap-md";
        md.innerHTML = renderMarkdown(r.review);
        box.appendChild(md);
      }
    }).catch(function (err) {
      box.innerHTML = "";
      appendRecapError(box, err.message || "纪事读取失败");
    });
  }

  /* 纪事失败/为空：如实展示原因 + 一个「重新生成」按钮（只重新拉叙事，不重打分数）。 */
  function appendRecapError(box, message) {
    var p = document.createElement("p");
    p.className = "recap-empty";
    p.textContent = message;
    box.appendChild(p);
    var retry = document.createElement("button");
    retry.type = "button";
    retry.className = "btn-ghost recap-retry";
    retry.textContent = "重新生成纪事";
    retry.addEventListener("click", function () {
      retry.disabled = true;
      retry.textContent = "正在重新生成";
      loadRecap(box);
    });
    box.appendChild(retry);
  }

  /* 课堂模式没有「重开一局」：进度由教师轮次管理，旧 doReset 已移除。
     renderActionPanel 里的 run gate 会拦住非 active 状态的一切提交。 */

  /* 执行完一期后滚到最新结算块。
     注意：只应在「主动执行」后调用。页面重新载入时不该跳走，
     否则玩家一进来就被甩到页面中段，看不到体征和本章剧情。 */
  function scrollFeedToBottom() {
    var blocks = els.feed.querySelectorAll(".period-block");
    var target = blocks.length ? blocks[blocks.length - 1] : null;
    if (!target) return;
    // 顶部状态条是 sticky，用真实高度做补偿，避免标题被压在状态条下面
    var bar = document.querySelector(".status-bar");
    var offset = bar ? bar.getBoundingClientRect().height + 12 : 90;
    var top = target.getBoundingClientRect().top + window.pageYOffset - offset;
    window.scrollTo({ top: Math.max(0, top), behavior: "smooth" });
  }

  /* ================= 速查手册抽屉 ================= */

  var manualLoaded = false;

  function openManual() {
    els.drawerBackdrop.hidden = false;
    els.manualDrawer.classList.add("is-open");
    els.manualDrawer.setAttribute("aria-hidden", "false");
    if (!manualLoaded) {
      loadManual().then(function (m) {
        if (!m) throw new Error("手册数据读取失败");
        manualLoaded = true;
        renderManual(m);
      }).catch(function (err) {
        els.manualBody.innerHTML = "";
        var p = document.createElement("p");
        p.className = "drawer-empty";
        p.textContent = err.message || "手册数据读取失败";
        els.manualBody.appendChild(p);
      });
    }
  }

  function closeManual() {
    els.drawerBackdrop.hidden = true;
    els.manualDrawer.classList.remove("is-open");
    els.manualDrawer.setAttribute("aria-hidden", "true");
  }

  /* 内核 /manual 的分组字段统一是 {title, items} 或 {title, rows} 形态，
     早期前端按裸数组处理，一展开手册就抛 forEach is not a function。
     这里统一做一次解构，两种形态都吃。 */
  function groupOf(v, arrayKey) {
    if (!v) return { title: "", items: [] };
    if (Array.isArray(v)) return { title: "", items: v };
    return { title: String(v.title || ""), items: v[arrayKey || "items"] || [] };
  }

  function renderManual(m) {
    var body = els.manualBody;
    body.innerHTML = "";
    m = m || {};

    // ---- 出局线 ----
    var exitG = groupOf(m.exit_table || m.exit_lines, "rows");
    var exitRows = (exitG.items || []).map(function (r) {
      return [r.line || "", r.condition || ""];
    });
    if (exitRows.length) {
      appendH3(body, exitG.title || "出局线（任一命中即出局）");
      body.appendChild(makeTable(["线", "条件"], exitRows));
    }

    // ---- 档位速查 ----
    var tierG = groupOf(m.tiers_table || m.tier_table, "rows");
    if ((tierG.items || []).length) {
      appendH3(body, tierG.title || "档位速查（元/期）");
      var rows = tierG.items.map(function (t) {
        return [
          t.tier || "",
          t.staff_text || "", t.device_text || "",
          t.ad_text || "", t.storage_text || ""
        ];
      });
      body.appendChild(makeTable(["档位", "员工", "设备", "广告", "保管费"], rows));
    }

    // ---- 硬规则 ----
    var hardG = groupOf(m.hard_rules);
    if ((hardG.items || []).length) {
      appendH3(body, hardG.title || "硬规则");
      var ol = document.createElement("ol");
      hardG.items.forEach(function (rule) {
        var li = document.createElement("li");
        li.textContent = typeof rule === "string" ? rule : JSON.stringify(rule);
        ol.appendChild(li);
      });
      body.appendChild(ol);
    }

    // ---- 关键参数（对象：每项含 note 就展示 note）----
    var kp = m.key_params;
    if (kp && typeof kp === "object" && !Array.isArray(kp)) {
      appendH3(body, "关键参数");
      var kv = document.createElement("dl");
      kv.className = "manual-kv";
      Object.keys(kp).forEach(function (key) {
        var item = kp[key];
        if (!item || typeof item !== "object") return;
        var note = item.note || "";
        if (!note) return;
        var dt = document.createElement("dt");
        dt.textContent = MANUAL_LABEL[key] || key;
        var dd = document.createElement("dd");
        dd.textContent = note;
        kv.appendChild(dt);
        kv.appendChild(dd);
      });
      body.appendChild(kv);
    } else if (Array.isArray(kp)) {
      kp.forEach(function (group) {
        appendH3(body, group.group || "");
        var ul = document.createElement("ul");
        (group.items || []).forEach(function (it) {
          var li = document.createElement("li");
          li.textContent = it;
          ul.appendChild(li);
        });
        body.appendChild(ul);
      });
    }
  }

  var MANUAL_LABEL = {
    fixed_cost: "固定成本", break_even: "保本口径", period_semantics: "周期口径",
    demand_function: "需求函数", courier_participation: "快递商参与约束",
    score_weights: "评分权重", subjective_breakdown: "主观分构成",
    profit_benchmark: "满分线口径", sat_gate: "满意度折扣", sat_crash: "口碑崩塌",
    sat_exit: "满意度出局", bankruptcy: "破产线", reg_lines: "监管三线",
    finance_loss_tolerance: "财务分容差", storage_billing: "保管费计收",
    student_time_value: "学生时间价值", consumer_surplus: "消费者剩余",
    dissat_aggregation: "不满聚合", device_floor: "设备档棘轮", demand_cap: "需求上限与供给",
    cabinet_unlock: "快递柜解锁", recovery_bands: "满意度修复分段", sat_init: "期初满意度"
  };

  function appendH3(body, text) {
    var h = document.createElement("h3");
    h.textContent = text;
    body.appendChild(h);
  }

  function makeTable(head, rows) {
    var t = document.createElement("table");
    var tr = document.createElement("tr");
    head.forEach(function (h) {
      var th = document.createElement("th");
      th.textContent = h;
      tr.appendChild(th);
    });
    var thead = document.createElement("thead");
    thead.appendChild(tr);
    t.appendChild(thead);
    var tbody = document.createElement("tbody");
    rows.forEach(function (row) {
      var r = document.createElement("tr");
      row.forEach(function (cell) {
        var td = document.createElement("td");
        td.textContent = cell;
        r.appendChild(td);
      });
      tbody.appendChild(r);
    });
    t.appendChild(tbody);
    return t;
  }

  /* ================= 极简 Markdown 渲染（自写，不引三方库） ================= */

  var EMOJI_RE = /[\u{1F000}-\u{1FAFF}]|[\u{2600}-\u{27BF}]|[\u{FE00}-\u{FE0F}]|[\u{1F1E6}-\u{1F1FF}]|\u{2B00}-\u{2BFF}|\u{2190}-\u{21FF}|\u{2700}-\u{27BF}|\u{200D}|\u{20E3}/gu;

  function stripEmoji(text) {
    return text.replace(EMOJI_RE, "").replace(/[\u{10000}-\u{10FFFF}]/gu, function (ch) {
      // 保留 CJK 扩展区汉字，过滤其余增补平面符号
      var code = ch.codePointAt(0);
      if (code >= 0x20000 && code <= 0x323AF) return ch;
      return "";
    });
  }

  function escapeHtml(s) {
    return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function inline(s) {
    return s
      .replace(/`([^`]+)`/g, function (_, c) { return "<code>" + c + "</code>"; })
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  }

  function renderMarkdown(md) {
    var src = stripEmoji(String(md || "").replace(/\r\n/g, "\n"));
    var lines = src.split("\n");
    var out = [];
    var listOpen = false;
    var inCode = false;
    var codeBuf = [];
    var tableBuf = [];

    function closeList() { if (listOpen) { out.push("</ul>"); listOpen = false; } }
    function flushTable() {
      if (!tableBuf.length) return;
      var rows = tableBuf.filter(function (l) { return !/^\s*\|[\s:|-]+\|\s*$/.test(l); });
      if (rows.length) {
        var cells = function (l) { return l.replace(/^\s*\|/, "").replace(/\|\s*$/, "").split("|").map(function (c) { return c.trim(); }); };
        var t = ["<table><thead><tr>"];
        cells(rows[0]).forEach(function (h) { t.push("<th>" + inline(escapeHtml(h)) + "</th>"); });
        t.push("</tr></thead><tbody>");
        rows.slice(1).forEach(function (l) {
          t.push("<tr>");
          cells(l).forEach(function (c) { t.push("<td>" + inline(escapeHtml(c)) + "</td>"); });
          t.push("</tr>");
        });
        t.push("</tbody></table>");
        out.push(t.join(""));
      }
      tableBuf = [];
    }

    lines.forEach(function (raw) {
      var line = raw;
      if (/^\s*```/.test(line)) {
        if (inCode) { out.push("<pre><code>" + escapeHtml(codeBuf.join("\n")) + "</code></pre>"); codeBuf = []; inCode = false; }
        else { closeList(); flushTable(); inCode = true; }
        return;
      }
      if (inCode) { codeBuf.push(line); return; }
      if (/^\s*\|.*\|\s*$/.test(line)) { closeList(); tableBuf.push(line); return; }
      flushTable();
      var m;
      if ((m = line.match(/^\s*(#{1,6})\s+(.*)$/))) {
        closeList();
        var lvl = Math.min(m[1].length + 2, 5);
        out.push("<h" + lvl + ">" + inline(escapeHtml(m[2])) + "</h" + lvl + ">");
      } else if ((m = line.match(/^\s*[-*]\s+(.*)$/))) {
        if (!listOpen) { out.push("<ul>"); listOpen = true; }
        out.push("<li>" + inline(escapeHtml(m[1])) + "</li>");
      } else if ((m = line.match(/^\s*\d+[.、]\s+(.*)$/))) {
        // 有序列表按无序渲染（极简口径，避免双列表栈）
        if (!listOpen) { out.push("<ul>"); listOpen = true; }
        out.push("<li>" + inline(escapeHtml(m[1])) + "</li>");
      } else if (line.trim() === "") {
        closeList();
      } else {
        closeList();
        out.push("<p>" + inline(escapeHtml(line)) + "</p>");
      }
    });
    if (inCode && codeBuf.length) out.push("<pre><code>" + escapeHtml(codeBuf.join("\n")) + "</code></pre>");
    closeList();
    flushTable();
    return out.join("");
  }

  /* ================= 工具 ================= */

  function fmtNum(v, digits) {
    var n = Number(v);
    if (!isFinite(n)) return "-";
    return n.toLocaleString("zh-CN", { minimumFractionDigits: digits, maximumFractionDigits: digits });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }

  // 自测钩子（headless 断言用）
  window.__test = {
    getState: function () { return state; },
    getMockIndex: function () { return mockActionIndex; },
    setPrice: function (v) { els.ctlPrice.value = String(v); els.ctlPriceVal.textContent = Number(v).toFixed(2); },
    setSeg: setSeg,
    runPeriod: runPeriod,
    openManual: openManual,
    isDrawerOpen: function () { return els.manualDrawer.classList.contains("is-open"); },
    feedBlocks: function () { return els.feed.querySelectorAll(".period-block").length; },
    mdRender: renderMarkdown,
    stripEmoji: stripEmoji,
    api: api
  };
})();
