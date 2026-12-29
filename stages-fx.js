/* 雨夜驿站 · 交互动效与氛围共享模块（零构建原生 ES Module） */

const MOOD_PRESETS = {
  calm: {
    count: 46,
    speedMin: 4.5,
    speedMax: 8.5,
    lenMin: 12,
    lenMax: 24,
    drift: -1.1,
    stroke: "rgba(155, 198, 232, 0.16)",
  },
  warm: {
    count: 28,
    speedMin: 3.2,
    speedMax: 6.2,
    lenMin: 10,
    lenMax: 18,
    drift: -0.6,
    stroke: "rgba(245, 195, 128, 0.14)",
  },
  alert: {
    count: 72,
    speedMin: 7.2,
    speedMax: 12.6,
    lenMin: 16,
    lenMax: 30,
    drift: -2.2,
    stroke: "rgba(236, 138, 128, 0.18)",
  },
};

let currentMood = "calm";
let rainInited = false;
let drops = [];

function spawnDrops(w, h, count) {
  const arr = [];
  for (let i = 0; i < count; i++) {
    arr.push({
      x: Math.random() * (w + 160) - 80,
      y: Math.random() * h,
      s: Math.random(),
      o: 0.35 + Math.random() * 0.65,
    });
  }
  return arr;
}

export function setMood(mood) {
  const next = MOOD_PRESETS[mood] ? mood : "calm";
  currentMood = next;
  document.body.dataset.mood = next;
  const preset = MOOD_PRESETS[next];
  if (drops.length !== preset.count && typeof window !== "undefined") {
    drops = spawnDrops(window.innerWidth || 1440, window.innerHeight || 900, preset.count);
  }
}

export function choiceCheck(selected) {
  return '<span class="choice-check' + (selected ? " is-on" : "") + '" aria-hidden="true">'
    + '<svg viewBox="0 0 18 18" width="18" height="18" focusable="false">'
    + '<circle cx="9" cy="9" r="8.25" fill="currentColor"/>'
    + '<path d="M5.2 9.2l2.5 2.5 5.1-5.3" fill="none" stroke="#101418" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>'
    + '</svg></span>';
}

function initSlidingTabs() {
  document.querySelectorAll(".stage-tabs").forEach((nav) => {
    const bar = document.createElement("span");
    bar.className = "stage-tab-indicator";
    bar.setAttribute("aria-hidden", "true");
    let ready = false;

    const update = () => {
      const active = nav.querySelector(".stage-tab.is-active");
      if (bar.parentNode !== nav) nav.appendChild(bar);
      if (!active || !active.offsetWidth) {
        nav.classList.remove("has-sliding-indicator");
        bar.style.opacity = "0";
        ready = false;
        return;
      }
      if (!ready) bar.style.transition = "none";
      bar.style.setProperty("--tab-x", active.offsetLeft + "px");
      bar.style.setProperty("--tab-y", (active.offsetTop + active.offsetHeight - 2) + "px");
      bar.style.width = active.offsetWidth + "px";
      bar.style.opacity = "1";
      nav.classList.add("has-sliding-indicator");
      if (!ready) {
        void bar.offsetWidth;
        bar.style.transition = "";
        ready = true;
      }
    };

    new MutationObserver((records) => {
      const relevant = records.some((r) => {
        if (r.type === "attributes") return r.target !== nav && r.target !== bar;
        return [...r.addedNodes, ...r.removedNodes].some((n) => n !== bar);
      });
      if (relevant) update();
    }).observe(nav, { childList: true, subtree: true, attributes: true, attributeFilter: ["class"] });

    if ("ResizeObserver" in window) new ResizeObserver(update).observe(nav);
    window.addEventListener("resize", update);
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(update);
    update();
  });
}

export function initRainAmbiance(initialMood = "calm") {
  setMood(initialMood);
  if (rainInited || typeof document === "undefined") return;
  if (document.body.classList.contains("stage-page")) initSlidingTabs();
  rainInited = true;

  const wrap = document.createElement("div");
  wrap.className = "rain-ambiance";
  wrap.setAttribute("aria-hidden", "true");
  wrap.innerHTML = '<div class="rain-glow"></div><canvas class="rain-canvas"></canvas>';
  document.body.prepend(wrap);

  const reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (reduced) return;

  const canvas = wrap.querySelector(".rain-canvas");
  const ctx = canvas.getContext("2d");
  if (!ctx) return;

  let w = 0;
  let h = 0;
  const resize = () => {
    const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    w = window.innerWidth || 1440;
    h = window.innerHeight || 900;
    canvas.width = Math.floor(w * dpr);
    canvas.height = Math.floor(h * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    drops = spawnDrops(w, h, MOOD_PRESETS[currentMood].count);
  };
  resize();
  window.addEventListener("resize", resize, { passive: true });

  let last = 0;
  const tick = (ts) => {
    requestAnimationFrame(tick);
    if (document.hidden) return;
    if (ts - last < 33) return; // 约 30fps，极低占用
    last = ts;

    const p = MOOD_PRESETS[currentMood] || MOOD_PRESETS.calm;
    ctx.clearRect(0, 0, w, h);
    ctx.lineWidth = 1;
    ctx.lineCap = "round";

    for (let i = 0; i < drops.length; i++) {
      const d = drops[i];
      const spd = p.speedMin + d.s * (p.speedMax - p.speedMin);
      const len = p.lenMin + d.s * (p.lenMax - p.lenMin);
      ctx.strokeStyle = p.stroke;
      ctx.globalAlpha = d.o;
      ctx.beginPath();
      ctx.moveTo(d.x, d.y);
      ctx.lineTo(d.x + p.drift * 2.2, d.y + len);
      ctx.stroke();

      d.x += p.drift;
      d.y += spd;
      if (d.y > h + 20) {
        d.y = -len - Math.random() * 40;
        d.x = Math.random() * (w + 160) - 80;
      }
      if (d.x < -100) d.x = w + 60;
    }
    ctx.globalAlpha = 1;
  };
  requestAnimationFrame(tick);
}

/* KPI 数字平滑跳动（tabular-nums + easeOutCubic） */
export function animateCountUp(rootEl, duration = 560) {
  if (!rootEl) return;
  const reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const els = rootEl.querySelectorAll("[data-count-to]");
  els.forEach((el) => {
    const target = Number(el.dataset.countTo);
    if (!Number.isFinite(target)) return;
    const decimals = Number(el.dataset.decimals || 0);
    const prefix = el.dataset.prefix || "";
    const suffix = el.dataset.suffix || "";
    const comma = el.dataset.comma === "1";

    const fmt = (v) => {
      const fixed = decimals > 0 ? v.toFixed(decimals) : String(Math.round(v));
      if (!comma) return prefix + fixed + suffix;
      const parts = fixed.split(".");
      parts[0] = Number(parts[0]).toLocaleString("zh-CN");
      return prefix + parts.join(".") + suffix;
    };

    if (reduced || duration <= 0) {
      el.textContent = fmt(target);
      return;
    }

    const startVal = Number(el.dataset.countFrom || 0);
    const startTs = performance.now();
    const step = (now) => {
      const p = Math.min(1, (now - startTs) / duration);
      const eased = 1 - Math.pow(1 - p, 3);
      el.textContent = fmt(startVal + (target - startVal) * eased);
      if (p < 1) requestAnimationFrame(step);
      else el.textContent = fmt(target);
    };
    requestAnimationFrame(step);
  });
}

function escHtml(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

/* 自动推断角色情绪标签 */
export function inferTone(text, stance = "") {
  const s = (String(text || "") + " " + String(stance || "")).toLowerCase();
  if (/亏损|清退|约谈|停供|爆仓|风险高|无法|拒绝|过高|严重|投诉|流失|预警|不足|吃紧|偏高|崩|降/.test(s)) {
    return { cls: "tone-alert", label: "预警" };
  }
  if (/满意|认可|稳健|优秀|可观|支持|合理|顺畅|领先|提升|达成|盈利|回本快|点赞|充裕/.test(s)) {
    return { cls: "tone-ok", label: "认可" };
  }
  return { cls: "tone-calm", label: "平稳" };
}

/* 驿站对讲频道（Walkie-Talkie Live Feedback Feed） */
export function renderIntercomFeed(items, opts = {}) {
  if (!items || !items.length) return "";
  const title = opts.title || "驿站对讲频道 · 前线实时回传";
  const channelCode = opts.channelCode || "CH-01 LIVE";
  const animate = Boolean(opts.animate);

  const rows = items.map((it, idx) => {
    const tone = it.tone || inferTone(it.text, it.stance);
    const channel = it.channel || "现场频道";
    const stanceTxt = it.stance ? " · " + it.stance : "";
    return '<div class="intercom-msg ' + (animate ? "is-anim" : "") + '" style="--stagger-idx:' + idx + '">'
      + '<div class="intercom-avatar-wrap">'
      + '<img class="intercom-avatar" src="' + escHtml(it.avatar) + '" alt="">'
      + '<span class="intercom-dot ' + tone.cls + '" aria-hidden="true"></span>'
      + '</div>'
      + '<div class="intercom-bubble">'
      + '<div class="intercom-meta">'
      + '<span class="intercom-name">' + escHtml(it.name) + escHtml(stanceTxt) + '</span>'
      + '<span class="intercom-chan">' + escHtml(channel) + '</span>'
      + '<span class="intercom-badge ' + tone.cls + '">' + escHtml(tone.label) + '</span>'
      + '</div>'
      + '<div class="intercom-text">' + escHtml(it.text) + '</div>'
      + '</div>'
      + '</div>';
  }).join("");

  return '<div class="intercom-panel">'
    + '<div class="intercom-head">'
    + '<div class="intercom-head-left"><span class="intercom-live-dot" aria-hidden="true"></span><strong>' + escHtml(title) + '</strong></div>'
    + '<span class="intercom-code">' + escHtml(channelCode) + '</span>'
    + '</div>'
    + '<div class="intercom-list">' + rows + '</div>'
    + '</div>';
}
