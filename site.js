/* 驿站平台 · 共享脚本：注入导航 / 登录按钮 / 登录态菜单 / 页脚
   用法：<header data-site-header></header> 占位（或无占位则自动注入到 body 顶部）。
   依赖：/api/auth/session（未登录返回 authenticated:false）。 */
(function () {
  "use strict";

  var NAV = [
    { href: "/", label: "首页" },
    { href: "/chapters/", label: "篇章" },
    { href: "/chat/", label: "对话" },
    { href: "/models/", label: "模型" },
    { href: "/about/", label: "关于" }
  ];

  function currentPath() {
    var p = location.pathname;
    if (p === "/" || p === "/index.html") return "/";
    return p.replace(/index\.html$/, "");
  }

  var isLoginPage = location.pathname.indexOf("/login") === 0;

  function buildHeader() {
    var here = currentPath();
    var links = NAV.map(function (item) {
      var active = here === item.href || (item.href !== "/" && here.indexOf(item.href) === 0);
      return '<a href="' + item.href + '"' + (active ? ' aria-current="page"' : "") + ">" + item.label + "</a>";
    }).join("");
    var header = document.createElement("header");
    header.className = "site-header tone-dark";
    header.setAttribute("data-site-header", "");
    header.innerHTML =
      '<nav class="nav-links" aria-label="主导航">' + links + "</nav>";
    if (!isLoginPage) document.body.prepend(header);
    if (isLoginPage) return; // 登录页：无导航药丸、无右上按钮

    var btn = document.createElement("button");
    btn.className = "admin-login-button tone-dark";
    btn.setAttribute("data-account-button", "");
    btn.setAttribute("data-mode", "login"); // 会话确认前的安全默认：点击直达登录页
    btn.setAttribute("aria-label", "登录或注册");
    btn.innerHTML =
      '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" data-account-icon>' +
      '<circle cx="12" cy="8" r="5"></circle><path d="M20 21a8 8 0 0 0-16 0"></path></svg>' +
      '<span class="admin-login-tooltip" data-account-tooltip>登录 / 注册</span>';
    document.body.appendChild(btn);

    var menu = document.createElement("div");
    menu.className = "account-menu";
    menu.setAttribute("data-account-menu", "");
    menu.innerHTML =
      '<div class="account-name" data-account-name></div>' +
      '<div class="account-email" data-account-email></div>' +
      '<a data-account-signup href="/login/" hidden>注册新账号</a>' +
      '<button data-account-signout hidden>退出登录</button>';
    document.body.appendChild(menu);

    btn.addEventListener("click", function () {
      if (btn.getAttribute("data-mode") === "login") {
        location.href = "/login/";
        return;
      }
      menu.classList.toggle("is-open");
    });
    document.addEventListener("click", function (e) {
      if (!menu.contains(e.target) && e.target !== btn && !btn.contains(e.target)) {
        menu.classList.remove("is-open");
      }
    });
    var signout = menu.querySelector("[data-account-signout]");
    if (signout) {
      signout.addEventListener("click", function () {
        fetch("/api/auth/logout", { method: "POST" }).then(function () { location.href = "/"; });
      });
    }
    refreshAccount();
  }

  function refreshAccount() {
    var btn = document.querySelector("[data-account-button]");
    if (!btn) return;
    fetch("/api/auth/session").then(function (r) { return r.json(); }).then(function (s) {
      var tooltip = document.querySelector("[data-account-tooltip]");
      var signup = document.querySelector("[data-account-signup]");
      var signout = document.querySelector("[data-account-signout]");
      var nameEl = document.querySelector("[data-account-name]");
      var emailEl = document.querySelector("[data-account-email]");
      var icon = document.querySelector("[data-account-icon]");
      if (s && s.authenticated) {
        var user = s.user || {};
        var name = user.name || "用户";
        var email = user.email || "";
        btn.setAttribute("data-mode", "account");
        document.documentElement.setAttribute("data-authed", "1");
        var headerEl = document.querySelector("[data-site-header]");
        if (headerEl) headerEl.style.display = ""; // 登录后显示导航药丸
        if (icon && !icon.style.display) icon.style.display = "none";
        var letter = document.createElement("span");
        letter.className = "avatar-letter";
        letter.textContent = name.slice(0, 1).toUpperCase();
        btn.prepend(letter);
        if (tooltip) tooltip.textContent = name;
        if (nameEl) nameEl.textContent = name;
        if (emailEl) emailEl.textContent = email;
        // 角色分流：教师才有教师端入口；学生端永不显示教师入口
        var teacherLink = document.querySelector("[data-account-teacher]");
        if (!teacherLink) {
          teacherLink = document.createElement("a");
          teacherLink.href = "/teacher/";
          teacherLink.setAttribute("data-account-teacher", "");
          teacherLink.textContent = "教师端控制台";
          teacherLink.style.display = "none";
          if (signout && signout.parentNode) signout.parentNode.insertBefore(teacherLink, signout);
        }
        if (teacherLink) teacherLink.style.display = (user.role === "teacher" || user.role === "admin") ? "" : "none";
        if (signup) { signup.hidden = true; }
        if (signout) signout.hidden = false;
      } else {
        btn.setAttribute("data-mode", "login");
        btn.setAttribute("aria-label", "登录或注册");
        if (tooltip) tooltip.textContent = "登录 / 注册";
        if (signup) signup.hidden = false;
        if (signout) signout.hidden = true;
        var teacherLink2 = document.querySelector("[data-account-teacher]");
        if (teacherLink2) teacherLink2.style.display = "none";
        var headerEl2 = document.querySelector("[data-site-header]");
        if (headerEl2) headerEl2.style.display = "none"; // 未登录隐藏导航药丸
      }
    }).catch(function () { /* 会话接口不可达时保持未登录外观 */ });
  }

  function buildFooter() {
    var footer = document.querySelector("footer[data-site-footer]");
    if (!footer) return;
    footer.className = "page-footer";
    footer.innerHTML =
      "<span>多智能体快递驿站平台</span>" +
      "<span>篇章 · 剧情层 · 交流层</span>" +
      "<time data-footer-year></time>";
    var y = footer.querySelector("[data-footer-year]");
    if (y) y.textContent = String(new Date().getFullYear());
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () { buildHeader(); buildFooter(); });
  } else {
    buildHeader(); buildFooter();
  }
})();
