/* 章节叙事层 · 前端交互
   设计：docs/DESIGN-v4-chapter-game.md
   原则：叙事层只渲染 Agent 输出，绝不生成替代文案（验收 A1）。
        数字一律来自内核接口，前端不做任何结算计算。 */
(function () {
  "use strict";

  var ROLE_NAME = { courier: "快递商", student: "学生", logistics: "后勤" };
  var ROLE_TAG = { courier: "上游渠道", student: "需求侧", logistics: "监管方" };
  var ROLE_AVATAR = {
    courier: "/images/avatar_courier.webp",
    student: "/images/avatar_student.webp",
    logistics: "/images/avatar_logistics.webp"
  };
  // 关系值 → 头像状态（纯视觉反馈，数值本身仍只来自账本）
  function relTone(v) {
    var n = Number(v || 0);
    if (n >= 2) return "warm";
    if (n <= -2) return "cold";
    return "calm";
  }
  var STANCE_LABEL = { courier: "快递商", student: "学生", logistics: "后勤" };

  var S = {
    chapter: 1,
    total: 7,
    scene: null,
    briefing: null,
    offer: null,
    offerResponse: null,
    incident: null,
    interview: null,
    asksLeft: 2,
    relations: {},
    stance: null,
    chapterTitles: [],
    modelReady: false,
    started: false,
    manual: null,
    busy: {}
  };

  var api = null;       // 由 play.js 注入
  var hooks = {};       // 由 play.js 注入：onRefresh

  function $(id) { return document.getElementById(id); }

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = String(text);
    return n;
  }

  /* ================= 初始化 ================= */

  function init(opts) {
    api = opts.api;
    hooks = opts.hooks || {};
    bind();
  }

  function bind() {
    var g = function (id, fn) {
      var n = $(id);
      if (n && !n.__bound) { n.__bound = true; n.addEventListener("click", fn); }
    };
    g("btn-scene-gen", function () { genScene(); });
    g("btn-prepare-all", function () { prepareAll(); });
    g("btn-brief-gen", function () { genBriefing(); });
    g("btn-offer-gen", function () { genOffer(); });
    g("btn-incident-gen", function () { genIncident(); });
    g("btn-interview-gen", function () { genInterview(); });
    g("btn-offer-reject", function () { respondOffer("reject"); });
    g("btn-offer-accept", function () { respondOffer("accept"); });
    g("btn-offer-counter", function () { toggleCounter(); });
    g("btn-counter-send", function () { respondOffer("counter"); });
  }

  /* ================= 载入与渲染 ================= */

  function load() {
    return api("story/state").then(function (s) {
      S.started = !!s.started;
      S.chapter = s.chapter || 1;
      S.total = s.chapters || 7;
      S.scene = s.scene || null;
      S.briefing = s.briefing || null;
      S.offer = s.offer || null;
      S.offerResponse = s.offer_response || null;
      S.incident = s.incident || null;
      S.interview = s.interview || null;
      S.asksLeft = s.asks_left != null ? s.asks_left : 2;
      S.relations = s.relations || {};
      S.stance = s.stance || null;
      S.chapterTitles = s.chapter_titles || [];
      S.modelReady = !!s.model_ready;
      renderAll();
      return s;
    }).catch(function () {
      S.started = false;
      renderAll();
    });
  }

  function renderAll() {
    renderMap();
    renderScene();
    renderBriefing();
    renderOffer();
    renderIncident();
    renderInterview();
    renderRelations();
    renderAskQuota();
    // 生成入口是渲染时才建出来的按钮（空态模板），每次渲染后统一重挂一次
    bind();
    if (hooks.onSynced) hooks.onSynced(S);
  }

  /* ---- 章节地图（7 节点） ---- */
  function renderMap() {
    var box = $("chapter-map");
    if (!box) return;
    box.innerHTML = "";
    for (var i = 1; i <= S.total; i++) {
      var node = el("div", "cnode");
      var title = "";
      for (var k = 0; k < S.chapterTitles.length; k++) {
        if (Number(S.chapterTitles[k].chapter) === i) title = S.chapterTitles[k].title;
      }
      if (i < S.chapter) node.className = "cnode is-done";
      else if (i === S.chapter) node.className = "cnode is-now";
      node.appendChild(el("span", "cnode-no", String(i)));
      node.appendChild(el("span", "cnode-title",
        title || (i === S.chapter ? "待生成" : "未开启")));
      box.appendChild(node);
      if (i < S.total) {
        var line = el("span", "cline");
        if (i < S.chapter) line.className = "cline is-done";
        box.appendChild(line);
      }
    }
  }

  /* ---- I1 章首幕 ---- */
  function renderScene() {
    var box = $("scene-block");
    if (!box) return;
    box.innerHTML = "";
    var sc = S.scene;
    if (!sc) {
      box.appendChild(emptyBlock(
        "第 " + S.chapter + " 章还没有开场",
        S.modelReady
          ? "一次生成这一章的章首幕、三方会诊与要约，约 20 到 30 秒；也可只生成章首幕。"
          : "章节剧情全部由你自己的模型生成，请先到「模型」页接入。",
        "btn-prepare-all",
        S.busy.prepare ? "正在生成，请稍候" : "一键备章",
        !S.modelReady || S.busy.prepare,
        S.modelReady ? { id: "btn-scene-gen", text: "只生成章首幕", disabled: !!S.busy.scene } : null));
      return;
    }
    var head = el("div", "scene-head");
    head.appendChild(el("span", "scene-no", "第 " + S.chapter + " 章"));
    head.appendChild(el("h2", "scene-title", sc.title));
    box.appendChild(head);
    var body = el("div", "scene-body");
    (sc.opening || []).forEach(function (line) { body.appendChild(el("p", null, line)); });
    box.appendChild(body);
    if (sc.conflict) {
      var cf = el("div", "scene-conflict");
      cf.appendChild(el("span", "cf-k", "本期待解"));
      cf.appendChild(el("span", "cf-v", sc.conflict));
      box.appendChild(cf);
    }
    if (sc.warning) box.appendChild(el("p", "scene-warn", sc.warning));
    var meta = el("p", "scene-meta");
    meta.textContent = "教学锚 · " + (sc.anchor || "") + (sc.course ? "（" + sc.course + "）" : "");
    box.appendChild(meta);
  }

  /* ---- I2 会诊 ---- */
  function renderBriefing() {
    var box = $("briefing-block");
    if (!box) return;
    box.innerHTML = "";
    if (!S.briefing || !S.briefing.lines) {
      box.appendChild(emptyBlock(
        "执行前三方会诊",
        S.modelReady ? "让三方在你还未拍板时先表态，你会听到诉求、条件和警告。"
                     : "会诊由模型生成，请先接入模型服务。",
        "btn-brief-gen", "召开会诊", !S.modelReady || S.busy.briefing));
      return;
    }
    box.appendChild(sectionLabel("会诊", "执行前 · 三方表态"));
    var lines = S.briefing.lines;
    var replyTo = S.briefing.reply_to || {};
    ["courier", "student", "logistics"].forEach(function (role) {
      var t = lines[role];
      if (!t) return;
      // 被回应的那一位：加一个"接话"标记，让对话感出来（纯展示）
      var target = replyTo[role];
      var row = el("div", "diag-row");
      row.dataset.role = role;
      row.dataset.tone = relTone(S.relations[role]);
      var av = el("div", "diag-avatar");
      var img = document.createElement("img");
      img.src = ROLE_AVATAR[role];
      img.alt = "";
      img.loading = "lazy";
      av.appendChild(img);
      row.appendChild(av);
      var who = el("div", "diag-name");
      who.appendChild(document.createTextNode(ROLE_NAME[role]));
      who.appendChild(el("small", null, ROLE_TAG[role]));
      if (target && ROLE_NAME[target]) {
        var badge = el("span", "diag-relay", "回应" + ROLE_NAME[target]);
        who.appendChild(badge);
      }
      row.appendChild(who);
      var say = el("div", "diag-say");
      say.appendChild(el("div", "diag-text", t));
      row.appendChild(say);
      // 选「听谁的」：纯叙事，不改任何数字
      var pick = el("button", "diag-pick", S.stance === role ? "已站这边" : "听他的");
      pick.type = "button";
      pick.disabled = !!S.stance;
      if (S.stance === role) pick.className = "diag-pick is-on";
      pick.addEventListener("click", function () { takeStance(role); });
      row.appendChild(pick);
      box.appendChild(row);
    });
  }

  /* ---- I3 要约 ---- */
  function renderOffer() {
    var box = $("offer-block");
    if (!box) return;
    box.innerHTML = "";
    var o = S.offer;
    if (!o) {
      box.appendChild(emptyBlock(
        "还没有人向你提条件",
        S.modelReady ? "让利益相关方带着条件来找你，你可以接受、拒绝或还价。"
                     : "要约由模型生成，请先接入模型服务。",
        "btn-offer-gen", "听取要约", !S.modelReady || S.busy.offer));
      return;
    }
    box.appendChild(sectionLabel("要约", "带条件的交易 · 不改结算数字"));
    var card = el("div", "offer-card");
    card.dataset.role = o.from;
    var head = el("div", "offer-head");
    var oav = el("div", "offer-avatar");
    var oimg = document.createElement("img");
    oimg.src = ROLE_AVATAR[o.from] || "";
    oimg.alt = "";
    oimg.loading = "lazy";
    oav.appendChild(oimg);
    head.appendChild(oav);
    var ometa = el("div", "offer-meta");
    var l1 = el("div", "offer-fromline");
    l1.appendChild(el("span", "offer-from", o.from_name || ROLE_NAME[o.from] || ""));
    l1.appendChild(el("span", "offer-badge", "提出条件"));
    ometa.appendChild(l1);
    if (o.reason) ometa.appendChild(el("p", "offer-reason", o.reason));
    head.appendChild(ometa);
    card.appendChild(head);
    card.appendChild(el("p", "offer-ask", o.ask));
    if (o.condition_text) {
      var cond = el("p", "offer-cond");
      cond.appendChild(el("b", null, "条件"));
      cond.appendChild(document.createTextNode(" " + o.condition_text));
      card.appendChild(cond);
    }
    if (o.give) {
      var give = el("p", "offer-give");
      give.appendChild(el("b", null, "回报"));
      give.appendChild(document.createTextNode(" " + o.give));
      card.appendChild(give);
    }
    if (!S.offerResponse) {
      var acts = el("div", "offer-acts");
      var bA = el("button", "btn-solid sm", "接受");
      bA.type = "button"; bA.id = "btn-offer-accept";
      var bR = el("button", "btn-ghost sm", "拒绝");
      bR.type = "button"; bR.id = "btn-offer-reject";
      var bC = el("button", "btn-ghost sm", "还价");
      bC.type = "button"; bC.id = "btn-offer-counter";
      acts.appendChild(bA); acts.appendChild(bR); acts.appendChild(bC);
      card.appendChild(acts);
      var cb = el("div", "counter-box");
      cb.id = "counter-box";
      cb.hidden = true;
      var lab = el("label", null, "你的还价（结算单价，元）");
      lab.setAttribute("for", "counter-price");
      var inp = document.createElement("input");
      inp.type = "number"; inp.id = "counter-price"; inp.min = "0.30"; inp.max = "0.90";
      inp.step = "0.01"; inp.value = "0.50";
      var send = el("button", "btn-solid sm", "发出还价");
      send.type = "button"; send.id = "btn-counter-send";
      cb.appendChild(lab); cb.appendChild(inp); cb.appendChild(send);
      card.appendChild(cb);
    } else {
      var done = el("p", "offer-done");
      var map = { accept: "你接受了这则要约", reject: "你拒绝了这则要约", counter: "你还了价" };
      done.textContent = map[S.offerResponse.action] || "已回应";
      card.appendChild(done);
    }
    box.appendChild(card);
  }

  /* ---- I6 插曲 ---- */
  function renderIncident() {
    var box = $("incident-block");
    if (!box) return;
    box.innerHTML = "";
    var inc = S.incident;
    if (!inc) {
      box.appendChild(emptyBlock(
        "本章暂无插曲",
        S.modelReady ? "当经营出现特定状况时，系统会挑一场插曲让你当场应对。"
                     : "插曲由模型生成，请先接入模型服务。",
        "btn-incident-gen", "看看有没有插曲", !S.modelReady || S.busy.incident));
      return;
    }
    box.appendChild(sectionLabel("插曲 · " + (inc.title || ""), "当场应对"));
    var card = el("div", "incident-card");
    card.appendChild(el("p", "incident-scene", inc.scene));
    if (inc.choices && inc.choices.length) {
      var acts = el("div", "incident-acts");
      inc.choices.forEach(function (c) {
        var b = el("button", "incident-choice");
        b.type = "button";
        b.appendChild(el("span", "ic-label", c.label));
        if (c.say) b.appendChild(el("span", "ic-say", c.say));
        b.addEventListener("click", function () { chooseIncident(c); });
        acts.appendChild(b);
      });
      card.appendChild(acts);
    }
    box.appendChild(card);
  }

  /* ---- I5 约谈 ---- */
  function renderInterview() {
    var box = $("interview-block");
    if (!box) return;
    box.innerHTML = "";
    var iv = S.interview;
    if (!iv) {
      // 未越线时不显示生成入口，只在越线后由 play.js 触发
      if (S.cumOk()) {
        box.appendChild(emptyBlock(
          "投诉已越线，需要一次约谈",
          "后勤会就累计投诉发起正式约谈，你必须当场表态。",
          "btn-interview-gen", "进入约谈", !S.modelReady || S.busy.interview));
      }
      return;
    }
    box.appendChild(sectionLabel("约谈", iv.trigger || ""));
    var card = el("div", "interview-card");
    card.appendChild(el("p", "interview-open", iv.opening));
    var acts = el("div", "interview-acts");
    (iv.choices || []).forEach(function (c) {
      var b = el("button", "interview-choice");
      b.type = "button";
      b.appendChild(el("span", "iv-label", c.label));
      if (c.say) b.appendChild(el("span", "iv-say", c.say));
      if (c.note) b.appendChild(el("span", "iv-note", c.note));
      b.addEventListener("click", function () { chooseInterview(c); });
      acts.appendChild(b);
    });
    card.appendChild(acts);
    box.appendChild(card);
  }

  /* ---- 质询配额 + 三方关系 ---- */
  function renderAskQuota() {
    var box = $("ask-block");
    if (!box) return;
    box.innerHTML = "";
    box.appendChild(sectionLabel("质询", "本章剩余 " + S.asksLeft + " 次"));
    var wrap = el("div", "ask-wrap");
    ["courier", "student", "logistics"].forEach(function (role) {
      var b = el("button", "ask-btn");
      b.type = "button";
      b.dataset.role = role;
      b.textContent = "问" + ROLE_NAME[role];
      b.disabled = S.asksLeft <= 0 || !S.modelReady || !!S.busy.ask;
      b.addEventListener("click", function () { askRole(role); });
      wrap.appendChild(b);
    });
    box.appendChild(wrap);
    box.appendChild(el("p", "ask-note",
      "每章两次，问谁由你决定。他们掌握的隐藏信息不同，方向可靠、精度有限。"));
    var log = $("ask-log");
    if (log && log.children.length === 0) {
      log.appendChild(el("p", "ask-empty", "还没有质询记录。"));
    }
  }

  function renderRelations() {
    var box = $("rel-block");
    if (!box) return;
    box.innerHTML = "";
    box.appendChild(sectionLabel("三方对你的态度", "纯叙事，不影响结算"));
    var row = el("div", "rel-row");
    ["courier", "student", "logistics"].forEach(function (role) {
      var v = Number(S.relations[role] || 0);
      var cell = el("div", "rel-cell");
      cell.dataset.tone = v > 0 ? "up" : (v < 0 ? "down" : "flat");
      var cimg = document.createElement("img");
      cimg.className = "rel-face";
      cimg.src = ROLE_AVATAR[role];
      cimg.alt = "";
      cimg.loading = "lazy";
      cell.appendChild(cimg);
      cell.appendChild(el("span", "rel-name", ROLE_NAME[role]));
      cell.appendChild(el("b", "rel-val", (v > 0 ? "+" : "") + v));
      row.appendChild(cell);
    });
    box.appendChild(row);
  }

  /* ================= 动作 ================= */

  function busyOn(k) {
    S.busy[k] = true;
    refreshInline(k);
  }
  function busyOff(k) {
    S.busy[k] = false;
    renderAll();
  }

  function refreshInline(k) {
    var map = { scene: renderScene, brief: renderBriefing, briefing: renderBriefing,
                offer: renderOffer, incident: renderIncident, interview: renderInterview,
                ask: renderAskQuota };
    if (map[k]) map[k]();
  }

  function need() {
    if (!S.modelReady) {
      toast("尚未接入模型。请到「模型」页接入你自己的 OpenAI 兼容服务。");
      return false;
    }
    return true;
  }

  /* 一键备章：章首幕 + 会诊 + 要约 并行生成，省掉三次点击与三次串行等待。 */
  function prepareAll() {
    if (S.busy.prepare || !need()) return;
    S.busy.prepare = true;
    renderAll();
    var t0 = Date.now();
    api("story/prepare", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })
      .then(function (r) {
        if (r.scene) S.scene = r.scene;
        if (r.briefing) S.briefing = r.briefing;
        if (r.offer) S.offer = r.offer;
        var pe = r.partial_errors || {};
        var miss = [];
        if (!r.scene) miss.push("章首幕");
        if (!r.briefing) miss.push("会诊");
        if (!r.offer) miss.push("要约");
        toast(miss.length
          ? "已生成，但有部分没成功：" + miss.join("、") + "，可单独重试"
          : "本章已就绪 · 用时 " + ((Date.now() - t0) / 1000).toFixed(1) + " 秒");
      })
      .catch(showErr)
      .then(function () { S.busy.prepare = false; renderAll(); });
  }

  function genScene() {
    if (S.busy.scene || !need()) return;
    busyOn("scene");
    api("story/scene", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })
      .then(function (r) { S.scene = r.scene; })
      .catch(showErr)
      .then(function () { busyOff("scene"); });
  }

  function genBriefing() {
    if (S.busy.briefing || !need()) return;
    busyOn("briefing");
    api("story/briefing", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })
      .then(function (r) { S.briefing = r.briefing; })
      .catch(showErr)
      .then(function () { busyOff("briefing"); });
  }

  function takeStance(role) {
    if (S.stance) return;
    api("story/stance", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ stance: role })
    }).then(function () {
      S.stance = role;
      S.relations[role] = Number(S.relations[role] || 0) + 1;
      renderAll();
    }).catch(showErr);
  }

  function genOffer() {
    if (S.busy.offer || !need()) return;
    busyOn("offer");
    api("story/offer", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })
      .then(function (r) { S.offer = r.offer; S.offerResponse = null; })
      .catch(showErr)
      .then(function () { busyOff("offer"); });
  }

  function toggleCounter() {
    var cb = $("counter-box");
    if (cb) cb.hidden = !cb.hidden;
  }

  function respondOffer(action) {
    if (!S.offer || S.offerResponse) return;
    var body = { action: action };
    if (action === "counter") {
      var inp = $("counter-price");
      body.counter_price = inp ? Number(inp.value) : 0.5;
      if (body.counter_price < 0.30 || body.counter_price > 0.90) {
        toast("还价需在 0.30 到 0.90 元之间");
        return;
      }
    }
    api("story/offer/respond", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body)
    }).then(function () {
      S.offerResponse = body;
      if (action === "reject" && S.offer.from in S.relations) {
        S.relations[S.offer.from] = Number(S.relations[S.offer.from] || 0) - 1;
      }
      renderOffer(); renderRelations();
    }).catch(showErr);
  }

  function genIncident() {
    if (S.busy.incident || !need()) return;
    busyOn("incident");
    api("story/incident", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })
      .then(function (r) { S.incident = r.incident; })
      .catch(showErr)
      .then(function () { busyOff("incident"); });
  }

  function chooseIncident(c) {
    api("story/incident/choose", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ label: c.label })
    }).then(function () {
      toast("已选择：" + c.label);
    }).catch(showErr);
  }

  function genInterview() {
    if (S.busy.interview || !need()) return;
    busyOn("interview");
    api("story/interview", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })
      .then(function (r) { S.interview = r.interview; })
      .catch(showErr)
      .then(function () { busyOff("interview"); });
  }

  function chooseInterview(c) {
    api("story/interview/choose", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ key: c.key })
    }).then(function () {
      toast("你的表态：" + c.label);
      if (c.affects && c.affects in S.relations) {
        S.relations[c.affects] = Number(S.relations[c.affects] || 0) + Number(c.delta || 0);
        renderRelations();
      }
    }).catch(showErr);
  }

  function askRole(role) {
    if (S.busy.ask || S.asksLeft <= 0 || !need()) return;
    var q = window.prompt("问" + ROLE_NAME[role] + "一个问题（留空则问他现在最该注意什么）", "");
    if (q === null) return;
    busyOn("ask");
    api("story/ask", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ role: role, question: q })
    }).then(function (r) {
      S.asksLeft = r.asks_left != null ? r.asks_left : Math.max(0, S.asksLeft - 1);
      appendIntel(r.intel);
      renderAskQuota();
    }).catch(showErr).then(function () { S.busy.ask = false; });
  }

  function appendIntel(item) {
    var log = $("ask-log");
    if (!log || !item) return;
    var empty = log.querySelector(".ask-empty");
    if (empty) empty.remove();
    var row = el("div", "ask-item");
    row.dataset.role = item.source;
    var head = el("div", "ask-head");
    var aimg = document.createElement("img");
    aimg.className = "ask-face";
    aimg.src = ROLE_AVATAR[item.source] || "";
    aimg.alt = "";
    aimg.loading = "lazy";
    head.appendChild(aimg);
    head.appendChild(el("span", "ask-who", item.source_name || ROLE_NAME[item.source] || ""));
    if (item.confidence) head.appendChild(el("span", "ask-conf",
      item.confidence === "high" ? "把握大" : (item.confidence === "low" ? "只听到风声" : "大致如此")));
    if (item.direction_ok === false) head.appendChild(el("span", "ask-bad", "方向存疑"));
    row.appendChild(head);
    if (item.question) row.appendChild(el("p", "ask-q", "你问：" + item.question));
    row.appendChild(el("p", "ask-a", item.text));
    log.insertBefore(row, log.firstChild);
  }

  /* ================= 小件 ================= */

  function sectionLabel(t, note) {
    var d = el("div", "sec-label");
    d.appendChild(el("span", "sec-t", t));
    if (note) d.appendChild(el("span", "sec-note", note));
    return d;
  }

  function emptyBlock(title, desc, btnId, btnText, disabled, secondary) {
    var box = el("div", "empty-block");
    box.appendChild(el("p", "empty-title", title));
    box.appendChild(el("p", "empty-desc", desc));
    var row = el("div", "empty-actions");
    if (btnId) {
      var b = el("button", disabled ? "btn-ghost sm" : "btn-solid sm", btnText);
      b.type = "button";
      b.id = btnId;
      b.disabled = !!disabled;
      row.appendChild(b);
    }
    if (secondary) {
      var s2 = el("button", "btn-ghost sm", secondary.text);
      s2.type = "button";
      s2.id = secondary.id;
      s2.disabled = !!secondary.disabled;
      row.appendChild(s2);
    }
    if (row.children.length) box.appendChild(row);
    return box;
  }

  var toastTimer = null;
  function toast(msg) {
    var t = $("story-toast");
    if (!t) {
      t = el("div", "story-toast");
      t.id = "story-toast";
      document.body.appendChild(t);
    }
    t.textContent = msg;
    t.classList.add("is-on");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { t.classList.remove("is-on"); }, 3600);
  }

  function showErr(err) {
    toast(err && err.message ? err.message : "操作失败，请重试");
  }

  S.cumOk = function () { return !!(hooks.cumAtRisk && hooks.cumAtRisk()); };

  window.__story = {
    init: init, load: load, state: S, toast: toast,
    renderAll: renderAll,
    // 自测钩子
    _setModelReady: function (v) { S.modelReady = !!v; renderAll(); }
  };
})();
