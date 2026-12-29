/* 模型页脚本（自助接入，平台不内置任何模型）
   - 当前接入：GET /api/station/provider（掩码密钥、模型名、Base URL）
   - 获取模型列表：POST /api/station/provider/models（服务端转发，绕开 CORS）
   - 测试连接：POST /api/station/provider/test（向所选模型真发一句话）
   - 保存并启用：POST /api/station/provider（写内核 data/provider.json，保存即热生效）
   - 断开接入：DELETE /api/station/provider
   单选：一个接入只对应一个模型名，避免「选了 76 个但只用得上一个」的错位。
   保存后立刻回填「当前接入」卡片并给出明确状态，不会停留在未保存的样子。 */
(function () {
  "use strict";

  var LEGACY_KEY = "station.models.service"; // 旧版本地缓存，读到就迁移后删除

  var form = document.querySelector("[data-service-form]");
  var statusEl = document.querySelector("[data-service-status]");
  var modelListBox = document.querySelector("[data-model-list]");
  var pickCount = document.querySelector("[data-pick-count]");
  var countEl = document.querySelector("[data-model-count]");
  if (!form) return;

  var baseUrlInput = form.querySelector('input[name="base_url"]');
  var apiKeyInput = form.querySelector('input[name="api_key"]');
  var fetchButton = form.querySelector("[data-fetch-models]");
  var testButton = form.querySelector("[data-test-connection]");
  var clearButton = document.querySelector("[data-provider-clear]");
  var currentModel = document.querySelector("[data-current-model]");
  var currentBase = document.querySelector("[data-current-base]");
  var currentKey = document.querySelector("[data-current-key]");
  var currentNote = document.querySelector("[data-current-note]");

  var knownModels = [];   // 最近一次拉取到的模型名
  var selected = "";      // 单选中的模型名
  var savedKey = "";      // 已保存密钥（不回显，只用于省略时复用）

  function api(path, options) {
    return fetch("/api/station" + path, options).then(function (res) {
      if (res.status === 401) { location.href = "/login/?next=/models/"; throw new Error("请先登录"); }
      return res.json().catch(function () { return {}; }).then(function (body) {
        if (!res.ok) throw new Error(body.detail || ("接口错误 " + res.status));
        return body;
      });
    });
  }

  function setStatus(message, kind) {
    if (!statusEl) return;
    statusEl.textContent = message || "";
    statusEl.classList.remove("is-ok", "is-bad", "is-busy", "is-hint");
    if (kind) statusEl.classList.add("is-" + kind);
  }

  function setDot(name, cls) {
    var dot = document.querySelector('[data-status-dot="' + name + '"]');
    if (dot) {
      dot.classList.remove("is-ok", "is-warn", "is-danger");
      if (cls) dot.classList.add(cls);
    }
    var value = document.querySelector('[data-status-value="' + name + '"]');
    if (value) value.textContent = cls === "is-ok" ? "是" : cls === "is-danger" ? "否" : "未知";
  }

  function updateCount() {
    if (countEl) countEl.textContent = String(selected ? 1 : 0);
  }

  function renderCurrent(cfg) {
    cfg = cfg || {};
    var on = !!cfg.configured;
    // source=default 表示正在用平台提供的默认模型；user 表示用户自己接的覆盖
    var isDefault = on && cfg.source === "default";
    var isUser = on && cfg.source === "user";

    if (currentModel) currentModel.textContent = on ? cfg.model : "尚未接入模型";
    if (currentBase) {
      var tail = cfg.updated_at
        ? " · 更新于 " + new Date(cfg.updated_at * 1000).toLocaleString("zh-CN") : "";
      currentBase.textContent = on
        ? cfg.base_url + tail + (isDefault ? " · 平台默认" : "")
        : "剧情与对话在接入之前不会生成任何内容。";
    }
    if (currentKey) currentKey.textContent = on && cfg.key_hint ? "Key " + cfg.key_hint : "";
    if (currentNote) {
      if (!on) currentNote.textContent = "尚未接入";
      else if (!cfg.available) currentNote.textContent = "已接入但当前不可用";
      else if (isDefault) currentNote.textContent = "使用平台默认模型，开箱即用；如需更强模型可在下方接入自己的服务";
      else currentNote.textContent = "模型通道就绪（你自己的接入）";
    }
    setDot("available", on ? (cfg.available ? "is-ok" : "is-danger") : "is-danger");
    // 只有用户自己的覆盖才需要「恢复默认」；用着默认时没有可清除的东西
    if (clearButton) {
      clearButton.hidden = !isUser;
      clearButton.textContent = "改回平台默认";
    }
  }

  function renderModelList() {
    if (!modelListBox) return;
    modelListBox.textContent = "";
    if (!knownModels.length) {
      var empty = document.createElement("p");
      empty.className = "model-pick-empty";
      empty.textContent = "还没有模型，请先填好 Base URL 与 API Key 再获取列表。";
      modelListBox.appendChild(empty);
      if (pickCount) pickCount.textContent = "先获取模型列表";
      updateCount();
      return;
    }
    knownModels.forEach(function (id) {
      var label = document.createElement("label");
      label.className = "model-option" + (id === selected ? " is-checked" : "");
      var box = document.createElement("input");
      box.type = "radio";
      box.name = "model_pick";
      box.value = id;
      box.checked = id === selected;
      box.addEventListener("change", function () {
        selected = id;
        Array.prototype.forEach.call(modelListBox.children, function (node) {
          node.classList.toggle("is-checked", node.querySelector("input").value === selected);
        });
        if (pickCount) pickCount.textContent = "已选 " + id + " / 共 " + knownModels.length + " 个";
        updateCount();
      });
      var text = document.createElement("span");
      text.textContent = id;
      label.appendChild(box);
      label.appendChild(text);
      modelListBox.appendChild(label);
    });
    if (pickCount) pickCount.textContent = "已选 " + selected + " / 共 " + knownModels.length + " 个";
    updateCount();
  }

  function busy(on, button) {
    if (button) button.disabled = on;
  }

  /* ---- 读取当前接入 + 迁移旧 localStorage ---- */
  function loadCurrent() {
    api("/provider").then(function (cfg) {
      renderCurrent(cfg);
      savedKey = ""; // 服务端不回传密钥，留空由后端复用
      if (cfg.configured) {
        if (baseUrlInput && !baseUrlInput.value) baseUrlInput.value = cfg.base_url;
        if (cfg.model) {
          selected = cfg.model;
          if (knownModels.indexOf(cfg.model) < 0) knownModels = [cfg.model].concat(knownModels);
        }
        renderModelList();
      } else {
        migrateLegacy();
      }
    }).catch(function (error) {
      renderCurrent(null);
      if (currentNote) currentNote.textContent = String(error.message || "读取失败");
    });
  }

  // 旧版本把配置放在浏览器里：读到就搬到服务端，搬完删掉本地副本
  function migrateLegacy() {
    var raw = null;
    try { raw = window.localStorage.getItem(LEGACY_KEY); } catch { return; }
    if (!raw) return;
    var data = {};
    try { data = JSON.parse(raw) || {}; } catch { data = {}; }
    var models = Array.isArray(data.models) ? data.models : [];
    if (!data.base_url || !models.length) {
      try { window.localStorage.removeItem(LEGACY_KEY); } catch { /* 忽略 */ }
      return;
    }
    if (baseUrlInput) baseUrlInput.value = data.base_url;
    selected = models[0];
    knownModels = knownModels.indexOf(selected) < 0 ? [selected].concat(knownModels) : knownModels;
    renderModelList();
    try { window.localStorage.removeItem(LEGACY_KEY); } catch { /* 忽略 */ }
    if (data.api_key) {
      setStatus("检测到旧版本地配置，点「保存并启用」即可搬到服务端生效", "hint");
      if (apiKeyInput) apiKeyInput.value = data.api_key;
    }
  }

  /* ---- 获取模型列表 ---- */
  if (fetchButton) {
    fetchButton.addEventListener("click", function () {
      var baseUrl = baseUrlInput ? baseUrlInput.value.trim() : "";
      if (!baseUrl) { setStatus("请先填写 Base URL", "hint"); return; }
      busy(true, fetchButton);
      setStatus("正在获取模型列表…", "busy");
      api("/provider/models", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ base_url: baseUrl, api_key: (apiKeyInput && apiKeyInput.value) || "" })
      }).then(function (payload) {
        knownModels = (payload.models || []).filter(function (id) { return typeof id === "string"; });
        if (selected && knownModels.indexOf(selected) < 0) selected = "";
        if (!selected && knownModels.length === 1) selected = knownModels[0];
        renderModelList();
        setStatus("获取到 " + knownModels.length + " 个模型，请在下方选一个", "ok");
      }).catch(function (error) {
        setStatus(String(error.message || "获取模型列表失败"), "bad");
      }).then(function () {
        busy(false, fetchButton);
      });
    });
  }

  /* ---- 测试连接 ---- */
  if (testButton) {
    testButton.addEventListener("click", function () {
      var baseUrl = baseUrlInput ? baseUrlInput.value.trim() : "";
      if (!baseUrl) { setStatus("请先填写 Base URL", "hint"); return; }
      if (!selected) { setStatus("请先获取模型列表并选一个模型", "hint"); return; }
      busy(true, testButton);
      setStatus("正在用 " + selected + " 测试连接…", "busy");
      api("/provider/test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ base_url: baseUrl, api_key: (apiKeyInput && apiKeyInput.value) || "", model: selected })
      }).then(function (payload) {
        var reply = String(payload.reply || "").trim();
        setStatus("连接成功：" + selected + " 回复「" + (reply ? reply.slice(0, 40) : "OK") + "」", "ok");
      }).catch(function (error) {
        setStatus(String(error.message || "连接失败"), "bad");
      }).then(function () {
        busy(false, testButton);
      });
    });
  }

  /* ---- 保存并启用 ---- */
  form.addEventListener("submit", function (event) {
    event.preventDefault();
    var baseUrl = baseUrlInput ? baseUrlInput.value.trim() : "";
    if (!baseUrl) { setStatus("请先填写 Base URL", "hint"); return; }
    if (!selected) { setStatus("请先获取模型列表并选一个模型", "hint"); return; }
    var submit = form.querySelector('button[type="submit"]');
    busy(true, submit);
    setStatus("正在保存并启用…", "busy");
    api("/provider", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        base_url: baseUrl,
        api_key: (apiKeyInput && apiKeyInput.value) || "",
        model: selected
      })
    }).then(function (cfg) {
      savedKey = "";
      if (apiKeyInput) apiKeyInput.value = "";   // 密钥不再留在页面上
      renderCurrent(cfg);
      setStatus("已启用 " + cfg.model + "，剧情与对话都由它生成", "ok");
    }).catch(function (error) {
      setStatus(String(error.message || "保存失败"), "bad");
    }).then(function () {
      busy(false, submit);
    });
  });

  /* ---- 断开接入 ---- */
  if (clearButton) {
    clearButton.addEventListener("click", function () {
      busy(true, clearButton);
      api("/provider", { method: "DELETE" }).then(function (cfg) {
        selected = "";
        renderCurrent(cfg);
        renderModelList();
        setStatus("已断开接入，剧情与对话暂停生成", "hint");
      }).catch(function (error) {
        setStatus(String(error.message || "断开失败"), "bad");
      }).then(function () {
        busy(false, clearButton);
      });
    });
  }

  renderModelList();
  updateCount();
  loadCurrent();
})();
