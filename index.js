/* 首页打字机：逐字打出第二行、整行保留、再逐字删去，随后进入下一组。
   逻辑取自 Paper Workbench 快照 hoisted.hjpGrqBi.js 的 H 函数，去掉 Astro 依赖，
   组文案改由首页 data-typing-acts 内联注入。 */
(function () {
  "use strict";

  const DEFAULT_ACTS = [
    ["雨夜，校园，一千件快递的归宿。", "把一次结算，变成一堂经营课。"],
    ["雨还没停，取件的学生排到门口。", "定价、货架、宣传、人手，这一期怎么排。"]
  ];
  const TIMING = { typePrimary: 92, typeSecondary: 66, delPrimary: 38, delSecondary: 34, betweenLines: 220, holdFull: 3000, afterDelete: 150, betweenActs: 480 };

  function readActs() {
    const raw = document.querySelector("[data-typing-acts]")?.dataset.typingActs;
    if (!raw) return DEFAULT_ACTS;
    try {
      const parsed = JSON.parse(raw);
      if (!Array.isArray(parsed)) return DEFAULT_ACTS;
      const acts = parsed
        .filter((pair) => Array.isArray(pair) && typeof pair[0] === "string" && typeof pair[1] === "string")
        .map((pair) => [pair[0], pair[1]]);
      return acts.length ? acts : DEFAULT_ACTS;
    } catch {
      return DEFAULT_ACTS;
    }
  }

  function startTyping(controller) {
    const primaryEl = document.querySelector("[data-typing-primary]");
    const secondaryEl = document.querySelector("[data-typing-secondary]");
    if (!primaryEl || !secondaryEl) return;
    const acts = readActs();
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      primaryEl.textContent = acts[0][0];
      secondaryEl.textContent = acts[0][1];
      return;
    }
    const wait = (ms) => new Promise((resolve, reject) => {
      const signal = controller.signal;
      if (signal.aborted) return reject(new Error("aborted"));
      let timer = 0;
      const onAbort = () => {
        window.clearTimeout(timer);
        signal.removeEventListener("abort", onAbort);
        reject(new Error("aborted"));
      };
      signal.addEventListener("abort", onAbort, { once: true });
      timer = window.setTimeout(() => {
        signal.removeEventListener("abort", onAbort);
        resolve();
      }, ms);
    });
    async function typeInto(el, text, speed) {
      el.classList.add("is-active");
      el.textContent = "";
      for (const ch of text) {
        el.textContent += ch;
        await wait(speed);
      }
    }
    async function deleteFrom(el, speed) {
      while ((el.textContent ?? "").length > 0) {
        el.textContent = (el.textContent ?? "").slice(0, -1);
        await wait(speed);
      }
      el.classList.remove("is-active");
    }
    (async () => {
      let index = 0;
      try {
        for (;;) {
          const [firstLine, secondLine] = acts[index];
          await typeInto(primaryEl, firstLine, TIMING.typePrimary);
          primaryEl.classList.remove("is-active");
          await wait(TIMING.betweenLines);
          await typeInto(secondaryEl, secondLine, TIMING.typeSecondary);
          await wait(TIMING.holdFull);
          await deleteFrom(secondaryEl, TIMING.delSecondary);
          await wait(TIMING.afterDelete);
          primaryEl.classList.add("is-active");
          await deleteFrom(primaryEl, TIMING.delPrimary);
          await wait(TIMING.betweenActs);
          index = (index + 1) % acts.length;
        }
      } catch { /* 页面离开（controller abort）后静默结束 */ }
    })();
  }

  function start() {
    const controller = new AbortController();
    startTyping(controller);
    // 离开页面时停掉循环，避免后台计时器堆积
    window.addEventListener("pagehide", () => controller.abort(), { once: true });
  }

  // 未登录落地页形态：只保留雨夜场景 + 打字机 + 右上角登录/注册按钮；
  // 「篇章入口」区与页脚登录后才出现（导航药丸的显隐由 site.js 处理）。
  // 拖动规则：未登录落地页可拖场景；登录后首页不可拖（body[data-authed] 由 CSS 生效）。
  function applyAuthUi() {
    fetch("/api/auth/session", { cache: "no-store" }).then((r) => r.json()).then((session) => {
      const signedIn = !!(session && session.authenticated);
      document.querySelectorAll("[data-auth-gated]").forEach((el) => { el.hidden = !signedIn; });
      if (signedIn) {
        document.body.setAttribute("data-authed", "");
        document.body.removeAttribute("data-guest");
      } else {
        document.body.setAttribute("data-guest", "");
        document.body.removeAttribute("data-authed");
      }
    }).catch(() => {
      // 会话接口不可达时按未登录处理，保底可看场景
      document.querySelectorAll("[data-auth-gated]").forEach((el) => { el.hidden = true; });
      document.body.setAttribute("data-guest", "");
      document.body.removeAttribute("data-authed");
    });
  }

  /* iframe 场景随页面隐藏/恢复同步暂停与继续，避免后台白跑 GPU。 */
  function bindScenePause() {
    const frame = document.querySelector(".hero-scene");
    if (!frame) return;
    const post = (msg) => { try { frame.contentWindow?.postMessage(msg, location.origin); } catch { /* 跨域忽略 */ } };
    document.addEventListener("visibilitychange", () => {
      post(document.hidden ? "scene:pause" : "scene:resume");
    });
  }

  /* 空闲时段预取其它页面会用的重型资源：
     场景 iframe 已经在本页加载，这里只预热登录页/篇章页入口，让站内跳转命中缓存。 */
  function warmCache() {
    if (!("requestIdleCallback" in window)) return;
    requestIdleCallback(() => {
      // 场景已由本页 iframe 拉取并写入 HTTP 缓存，其它页面复访时直接命中 ETag/304
      fetch("/scene/", { cache: "force-cache" }).catch(() => {});
    }, { timeout: 4000 });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => { start(); applyAuthUi(); warmCache(); bindScenePause(); }, { once: true });
  } else {
    start();
    applyAuthUi();
    warmCache();
    bindScenePause();
  }
})();
