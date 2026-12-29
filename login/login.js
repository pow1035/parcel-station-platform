/* 登录页脚本：登录/注册双视图（同一卡片内切换，注册不跳外链）。
   - 登录：POST /api/auth/login {email,password} -> 按角色分流 teacher:/teacher/ student:/play/
   - 注册：POST /api/auth/signup {name,email,password} -> 仅限学校邮箱 @buct.edu.cn，
     成功即自动登录进入 /play/；验证码通道已下线（平台不再需要邮箱验证）。
   - 账号与角色全部在平台内核（school.py，SQLite）；密码哈希存储。 */
(function () {
  "use strict";

  var SCHOOL_SUFFIX = "@buct.edu.cn";

  function nextTarget(role) {
    // next 参数优先，但 teacher 只落 /teacher/，学生只落 /play/
    var fallback = role === "teacher" ? "/teacher/" : "/play/";
    var next = new URLSearchParams(location.search).get("next") || fallback;
    if (!next.startsWith("/") || /^[\\/]{2}|^\/\\/.test(next) || next.includes("\\")) return fallback;
    return next;
  }

  function setStatus(el, inputs, message, kind) {
    if (!el) return;
    el.textContent = message;
    el.classList.toggle("is-error", kind === "error");
    el.classList.toggle("is-ok", kind === "ok");
    const invalid = kind === "error";
    for (const input of inputs) {
      if (!input) continue;
      if (invalid) input.setAttribute("aria-invalid", "true");
      else input.removeAttribute("aria-invalid");
    }
  }

  function clearStatusOnEdit(form, statusEl, inputs) {
    if (!form) return;
    form.addEventListener("input", () => {
      if (!statusEl || !statusEl.classList.contains("is-error")) return;
      setStatus(statusEl, inputs, "", "");
    });
  }

  function shakeForm(form) {
    if (!form) return;
    form.classList.remove("has-error");
    void form.offsetWidth;
    form.classList.add("has-error");
    window.setTimeout(() => form.classList.remove("has-error"), 400);
  }

  function bindPasswordToggle(toggle, input) {
    if (!toggle || !input) return;
    toggle.addEventListener("click", () => {
      const visible = input.type === "text";
      input.type = visible ? "password" : "text";
      toggle.classList.toggle("is-visible", !visible);
      const label = visible ? "显示密码" : "隐藏密码";
      toggle.setAttribute("aria-label", label);
      toggle.setAttribute("title", label);
    });
  }

  function init() {
    const signinForm = document.querySelector("[data-login-form]");
    const signupForm = document.querySelector("[data-signup-form]");
    if (!signinForm || !signupForm) return;

    const titleEl = document.querySelector("[data-view-title]");
    const kickerEl = document.querySelector("[data-heading-kicker]");
    const hintEl = document.querySelector("[data-auth-hint]");
    const tabs = Array.prototype.slice.call(document.querySelectorAll("[data-view-tab]"));

    // ---- 视图切换 ----
    function switchView(view) {
      const signin = view !== "signup";
      signinForm.hidden = !signin;
      signupForm.hidden = signin;
      tabs.forEach((tab) => {
        const active = (tab.dataset.viewTab === "signin") === signin;
        tab.setAttribute("aria-selected", active ? "true" : "false");
      });
      if (titleEl) titleEl.textContent = signin ? "登录" : "注册新账号";
      if (kickerEl) kickerEl.textContent = signin ? "Station account" : "Create your account";
      if (hintEl) {
        hintEl.textContent = signin
          ? "密码经加密存储在本站，不会外发。"
          : "仅限学校邮箱（" + SCHOOL_SUFFIX + "）注册；注册后身份为学生，成绩由平台统一记录。";
      }
      const firstInput = signin ? document.querySelector("#login-email") : document.querySelector("#signup-name");
      if (firstInput) firstInput.focus();
    }
    tabs.forEach((tab) => tab.addEventListener("click", () => switchView(tab.dataset.viewTab)));

    // 支持 /login/?view=signup 直接落在注册视图
    if (new URLSearchParams(location.search).get("view") === "signup") switchView("signup");

    const loginEmail = document.querySelector("#login-email");
    const loginPassword = document.querySelector("#login-password");
    const loginSubmit = document.querySelector("#login-submit");
    const loginStatus = document.querySelector("[data-login-status]");
    const loginInputs = [loginEmail, loginPassword];
    bindPasswordToggle(document.querySelector("[data-password-toggle]"), loginPassword);
    clearStatusOnEdit(signinForm, loginStatus, loginInputs);

    // ---- 登录提交 ----
    signinForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const email = (loginEmail && loginEmail.value.trim().toLowerCase()) || "";
      const password = (loginPassword && loginPassword.value) || "";
      if (!email || !password) {
        setStatus(loginStatus, loginInputs, "请输入邮箱和密码", "error");
        shakeForm(signinForm);
        (email ? loginPassword : loginEmail)?.focus();
        return;
      }
      if (loginSubmit) loginSubmit.disabled = true;
      setStatus(loginStatus, loginInputs, "正在验证…");
      try {
        const response = await fetch("/api/auth/login", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ email, password })
        });
        const payload = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(payload.detail || "登录失败，请稍后再试");
        const role = payload.user && payload.user.role;
        setStatus(loginStatus, loginInputs, "已登录 " + ((payload.user && (payload.user.name || payload.user.email)) || "") + "，正在进入…", "ok");
        location.replace(nextTarget(role));
      } catch (error) {
        if (loginSubmit) loginSubmit.disabled = false;
        setStatus(loginStatus, loginInputs, String(error.message || "登录失败，请稍后再试"), "error");
        shakeForm(signinForm);
        if (loginPassword) { loginPassword.focus(); loginPassword.select(); }
      }
    });

    // ---- 注册提交（仅学校邮箱；无验证码）----
    const signupName = document.querySelector("#signup-name");
    const signupEmail = document.querySelector("#signup-email");
    const signupPassword = document.querySelector("#signup-password");
    const signupPassword2 = document.querySelector("#signup-password2");
    const signupSubmit = document.querySelector("#signup-submit");
    const signupStatus = document.querySelector("[data-signup-status]");
    const signupInputs = [signupName, signupEmail, signupPassword, signupPassword2];
    bindPasswordToggle(document.querySelector("[data-signup-password-toggle]"), signupPassword);
    clearStatusOnEdit(signupForm, signupStatus, signupInputs);
    // 隐藏验证码相关控件（如果模板里还有残留）
    document.querySelectorAll("[data-send-code], #signup-code, [data-code-status]").forEach((n) => {
      n.closest("label") ? n.closest("label").hidden = true : (n.hidden = true);
    });

    signupForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const email = (signupEmail && signupEmail.value.trim().toLowerCase()) || "";
      const password = (signupPassword && signupPassword.value) || "";
      const password2 = (signupPassword2 && signupPassword2.value) || "";
      const name = (signupName && signupName.value.trim()) || "";
      if (!email || !password) {
        setStatus(signupStatus, signupInputs, "请输入邮箱和密码", "error");
        shakeForm(signupForm);
        (email ? signupPassword : signupEmail)?.focus();
        return;
      }
      if (!email.endsWith(SCHOOL_SUFFIX) || email.indexOf("@") !== email.lastIndexOf("@")) {
        setStatus(signupStatus, signupInputs, "请使用学校邮箱注册，否则无法记录成绩", "error");
        shakeForm(signupForm);
        if (signupEmail) { signupEmail.focus(); signupEmail.select(); }
        return;
      }
      if (password !== password2) {
        setStatus(signupStatus, signupInputs, "两次输入的密码不一致，请重新确认", "error");
        shakeForm(signupForm);
        if (signupPassword2) { signupPassword2.focus(); signupPassword2.select(); }
        return;
      }
      if (signupSubmit) signupSubmit.disabled = true;
      setStatus(signupStatus, signupInputs, "正在创建账号…");
      try {
        const response = await fetch("/api/auth/signup", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name, email, password })
        });
        const payload = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(payload.detail || "注册失败，请稍后再试");
        const who = (payload.user && (payload.user.name || payload.user.email)) || name;
        setStatus(signupStatus, signupInputs, "账号已创建，" + who + "，正在进入…", "ok");
        location.replace(nextTarget((payload.user && payload.user.role) || "student"));
      } catch (error) {
        if (signupSubmit) signupSubmit.disabled = false;
        setStatus(signupStatus, signupInputs, String(error.message || "注册失败，请稍后再试"), "error");
        shakeForm(signupForm);
        if (signupPassword) { signupPassword.focus(); signupPassword.select(); }
      }
    });

    window.__loginReady = true;   // 监听器已全部挂好（自动化测试与防误提交用）

    // 已有会话时按角色直接进入，避免重复登录/注册
    fetch("/api/auth/session", { cache: "no-store" }).then((r) => r.json()).then((session) => {
      if (session && session.authenticated) {
        const role = session.user && session.user.role;
        setStatus(loginStatus, loginInputs, "已有会话，正在进入…", "ok");
        location.replace(nextTarget(role));
      }
    }).catch(() => { /* 认证服务不可达时保持页面可用 */ });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init, { once: true });
  } else {
    init();
  }
})();
