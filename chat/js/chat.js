/* chat.js — 对话页应用控制器（vanilla ESM，无构建）。
 * 组件逻辑译自 PiBot gbot-ui 的 ConversationChat / ConversationRow：
 *   - 左侧会话行（圆形拼贴头像 + 名字 + 最后消息预览 + 时间 + 未读主色圆点 + 选中 primary-soft）
 *   - 开放阅读面（Agent 回复无气泡容器；仅用户小药丸与输入条有容器）
 *   - 群聊 @chips 与 @点名等价；流式逐字渲染（打字光标，完成后移除）
 * 数据：?mock=1 时走 js/mock.js（test-only）；否则走契约 REST + SSE，失败优雅降级为空态。 */

import {
  ROLE_NAMES,
  ROLE_DESCS,
  stripEmoji,
  el,
  buildConversationRow,
  buildGroupAvatar,
  buildRoleAvatar,
  buildMessageRow,
  maybeTimeDivider,
  renderMarkdown,
  toMs,
  isUserWho,
} from './dom.js';
import { composeMessageText, extractFiles } from './attach.js';
import * as api from './api.js';

const $ = (sel) => document.querySelector(sel);
const state = {
  conversations: [],
  currentId: null,
  streaming: null, // { convId, role }
  mockOn: false,
  transport: null, // api | mock
  attachments: [], // [{name, text, sizeLabel, truncated}]
};

function current() {
  return state.conversations.find((c) => c.id === state.currentId) || null;
}

function isGroup(conv) {
  return !!conv && conv.kind === 'group';
}

/* ————— 启动 ————— */

async function boot() {
  bindShell();
  const useMock = new URLSearchParams(location.search).has('mock');
  if (useMock) {
    const mod = await import('./mock.js');
    state.transport = mod.mock;
    state.mockOn = true;
  } else {
    state.transport = api;
  }
  const res = await state.transport.fetchConversations();
  if (!res || !res.ok) {
    showLoadError(res && res.error ? res.error.message : '服务暂不可达');
    renderList();
    return;
  }
  state.conversations = Array.isArray(res.data) ? res.data : [];
  if (state.conversations.length) {
    const params = new URLSearchParams(location.search);
    const openParam = params.get('open');
    let target = null;
    if (openParam === 'group') target = state.conversations.find((c) => c.kind === 'group');
    else if (openParam) target = state.conversations.find((c) => c.id === openParam);
    const firstUnread = state.conversations.find((c) => c.unread);
    openConversation((target || firstUnread || state.conversations[0]).id);
    /* test-only：mock 模式下 ?autosend=1 自动发送一条 @全体 消息，驱动完整流式 UI 流程 */
    if (state.mockOn && params.has('autosend')) {
      setTimeout(() => {
        const input = $('[data-composer-input]');
        if (!input) return;
        input.value = '@全体 各位同步一下这个月的经营节奏。';
        autoGrow(input);
        setSendState(false);
        sendCurrent();
      }, 300);
    }
  } else {
    renderList();
  }
}

function showLoadError(message) {
  const hint = $('[data-chat-error]');
  if (hint) {
    hint.hidden = false;
    hint.textContent = '加载失败：' + stripEmoji(String(message || ''));
  }
  const emptyTitle = $('.chat-empty h1');
  if (emptyTitle) emptyTitle.textContent = '会话不可用';
}

/* ————— 左侧会话栏 ————— */

function renderList() {
  const listEl = $('[data-conversation-list]');
  if (!listEl) return;
  listEl.textContent = '';
  if (!state.conversations.length) {
    listEl.appendChild(
      el('p', 'chat-list-empty', { text: '暂无会话，点击上方「新建群聊」开始。' }),
    );
    return;
  }
  for (const conv of state.conversations) {
    const row = buildConversationRow(conv, { selected: conv.id === state.currentId });
    row.addEventListener('click', (e) => {
      if (e.target.closest('[data-chat-row-delete]')) return;
      openConversation(conv.id);
    });
    const del = row.querySelector('[data-chat-row-delete]');
    if (del) {
      del.addEventListener('click', (e) => {
        e.stopPropagation();
        removeConversation(conv.id);
      });
      del.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          removeConversation(conv.id);
        }
      });
    }
    listEl.appendChild(row);
  }
}

function touchConversation(conv, previewText) {
  conv.updated_at = new Date().toISOString();
  if (previewText !== undefined) {
    conv.messages.push({ who: 'user', text: previewText, ts: conv.updated_at });
  }
  conv.unread = false;
  state.conversations.sort((a, b) => toMs(b.updated_at || 0) - toMs(a.updated_at || 0));
  renderList();
}

/* ————— 打开会话 / 渲染消息 ————— */

function openConversation(id) {
  const conv = state.conversations.find((c) => c.id === id);
  if (!conv) return;
  state.currentId = id;
  conv.unread = false;

  const shell = $('[data-chat-shell]');
  const empty = $('[data-chat-empty]');
  const panel = $('[data-chat-panel]');
  shell.dataset.view = 'chat';
  empty.hidden = true;
  panel.hidden = false;

  $('[data-chat-title]').textContent = stripEmoji(conv.title || '');
  $('[data-chat-subtitle]').textContent = isGroup(conv)
    ? '群聊 · 快递商 / 学生 / 后勤 / AI教练'
    : '私聊 · ' + (ROLE_NAMES[conv.role] || 'Agent') + ' · 不读写计分状态';

  const avatarHost = $('[data-chat-avatar]');
  avatarHost.textContent = '';
  avatarHost.appendChild(
    isGroup(conv) ? buildGroupAvatar('30px') : buildRoleAvatar(conv.role || 'coach', '30px'),
  );

  const chips = $('[data-chips]');
  if (chips) chips.hidden = !isGroup(conv);

  const input = $('[data-composer-input]');
  if (input) {
    input.value = '';
    autoGrow(input);
    input.placeholder = '给 ' + stripEmoji(conv.title || '') + ' 发消息';
  }
  setSendState(false);

  renderMessages(conv);
  renderList();
  const msgs = $('[data-messages]');
  if (msgs) msgs.scrollTop = msgs.scrollHeight;
  if (!isGroup(conv) && window.matchMedia('(min-width: 861px)').matches && input) input.focus();
}

function renderMessages(conv, opts) {
  const host = $('[data-messages]');
  if (!host) return;
  host.textContent = '';
  let prevTs = null;
  const msgs = conv.messages || [];
  for (let i = 0; i < msgs.length; i++) {
    const msg = msgs[i];
    const divider = maybeTimeDivider(msg.ts, prevTs);
    if (divider) host.appendChild(divider);
    prevTs = msg.ts;
    const isUser = isUserWho(msg.who);
    /* 约定：who 为 'user' 或角色键（courier/student/logistics/coach） */
    const roleKey = isUser ? null : msg.role || msg.who || 'coach';
    /* 仅最后一条用户消息带附件徽标（发送瞬间的 opts 传入） */
    const lastUser = opts && opts.lastUserAttachments && isUser && i === msgs.length - 1;
    host.appendChild(
      buildMessageRow(msg.text, {
        side: isUser ? 'user' : 'agent',
        msgId: msg.id,
        showName: isGroup(conv),
        authorName: isUser ? '我' : ROLE_NAMES[roleKey] || 'Agent',
        miniRoles: !isUser && isGroup(conv) ? [roleKey || 'coach'] : null,
        attachments: lastUser ? opts.lastUserAttachments : null,
        tools: !isUser && msg.tools ? msg.tools : null,
      }),
    );
  }
}

/* ————— 发送 / 流式 ————— */

function setSendState(streaming) {
  const btn = $('[data-composer-send]');
  const panel = $('[data-chat-panel]');
  if (!btn) return;
  btn.disabled = !streaming && !(($('[data-composer-input]') && $('[data-composer-input]').value.trim()) || (state.attachments && state.attachments.length));
  panel.classList.toggle('chat-streaming', !!streaming);
  btn.setAttribute('aria-label', streaming ? '停止' : '发送');
}

async function sendCurrent() {
  if (state.streaming) {
    stopStream();
    return;
  }
  const conv = current();
  const input = $('[data-composer-input]');
  if (!conv || !input) return;
  const text = input.value.trim();
  const attachments = state.attachments || [];
  if (!text && !attachments.length) return;

  /* 组装请求体：tools 字段向后兼容（不传 = 不用工具）；files 携带提取后的纯文本 */
  const body = { text };
  const webOn = $('[data-chat-web-toggle]') && $('[data-chat-web-toggle]').getAttribute('aria-pressed') === 'true';
  if (attachments.length || webOn) body.tools = {};
  if (webOn) body.tools.web_search = true;
  if (attachments.length) {
    body.tools.files = attachments.map((a) => ({ name: a.name, text: a.text }));
  }

  const res = await state.transport.sendMessage(conv.id, text, body);
  if (!res || !res.ok) {
    appendNotice('发送失败：' + stripEmoji(String(res && res.error ? res.error.message : '未知错误')));
    return;
  }

  /* 本地记录正文带上附件清单段（与 composeMessageText 形态一致），气泡用徽标展示 */
  const sentAttachments = attachments.map((a) => ({ name: a.name, sizeLabel: a.sizeLabel }));
  const localText = composeMessageText(text, sentAttachments);
  touchConversation(conv, localText);
  renderMessages(conv, { lastUserAttachments: sentAttachments });
  input.value = '';
  autoGrow(input);
  clearAttachments();
  setSendState(false);
  const msgs = $('[data-messages]');
  if (msgs) msgs.scrollTop = msgs.scrollHeight;

  /* 内核 POST messages 立即返回 {ticket, planner, replies}；stream 端点严格校验该工单。
   * mock 路径返回无 ticket 字段，继续用自造 ticket（mock.openStream 不校验，自行保证一致）。 */
  const ticket = (res.data && res.data.ticket) || 't-' + Date.now();

  /* 等待期占位：POST 已返回、模型还没吐字。先就地摆一条「正在思考」，
     群聊里谁接话由 start 事件决定，接话后这条占位直接转成该角色的正式行，
     不会出现「发了消息界面一点反应没有」的空窗。 */
  const messagesHost = $('[data-messages]');
  const pending = { row: null, timer: null };
  const beginPending = () => {
    if (!messagesHost) return;
    const row = buildMessageRow('', {
      side: 'agent',
      showName: isGroup(conv),
      authorName: isGroup(conv) ? '群聊' : ROLE_NAMES[conv.role] || conv.title,
      miniRoles: isGroup(conv) ? ['coach'] : null,
      thinking: true,
      thinkingLabel: '正在思考',
    });
    row.dataset.pending = '1';
    messagesHost.appendChild(row);
    messagesHost.scrollTop = messagesHost.scrollHeight;
    pending.row = row;
    /* 等待超过 8 秒换一句更具体的话，避免用户以为卡死 */
    pending.timer = window.setTimeout(() => {
      const label = row.querySelector('.chat-thinking__label');
      if (label) label.textContent = '正在思考，回复较长的模型会慢一些';
    }, 8000);
  };
  const clearPending = () => {
    if (pending.timer) { window.clearTimeout(pending.timer); pending.timer = null; }
    if (pending.row) { pending.row.remove(); pending.row = null; }
  };

  /* 每个角色一条独立行：并行群聊时多路 delta 交错到达，
     必须按 role 分流到各自的行，否则四个角色的字会挤进同一行。 */
  const rows = new Map();     // role -> { node, text, tools }
  const startedRoles = [];
  const finishRole = (role) => {
    const rec = rows.get(role);
    if (!rec) return;
    rec.node.removeAttribute('data-streaming');
    const cursor = rec.node.querySelector('.chat-cursor');
    if (cursor) cursor.remove();
  };

  const startStream = (role, name, tools) => {
    if (!messagesHost) return;
    if (rows.has(role)) return;                    // 同一角色重复 start：忽略
    clearPending();
    const label = toolsLabel(tools);
    const node = buildMessageRow('', {
      side: 'agent',
      showName: isGroup(conv),
      authorName: name || (role ? ROLE_NAMES[role] : conv.title),
      miniRoles: isGroup(conv) ? [role || 'coach'] : null,
      streaming: false,
      thinking: true,
      thinkingLabel: '正在思考',
      tools: label ? { text: label.text, full: label.full } : null,
    });
    node.dataset.streaming = '1';
    node.dataset.role = role || '';
    messagesHost.appendChild(node);
    messagesHost.scrollTop = messagesHost.scrollHeight;
    rows.set(role, { node, text: '', tools: tools || null, timer: null });
    startedRoles.push(role);
  };

  const applyDelta = (delta) => {
    const role = delta && delta.role;
    const rec = rows.get(role) || rows.get(startedRoles[startedRoles.length - 1]);
    if (!rec) return;
    rec.text += String(delta.text || '');
    const md = rec.node.querySelector('.markdown');
    if (!md) return;
    /* 第一个字到了：把「正在思考」换成正文 + 光标 */
    const thinking = md.querySelector('.chat-thinking');
    if (thinking) thinking.remove();
    md.innerHTML = renderMarkdown(rec.text);
    const cursor = document.createElement('span');
    cursor.className = 'chat-cursor';
    md.appendChild(cursor);
    if (messagesHost) messagesHost.scrollTop = messagesHost.scrollHeight;
  };

  const finishAll = (interrupted) => {
    clearPending();
    for (const role of startedRoles) {
      finishRole(role);
      const rec = rows.get(role);
      if (!rec) continue;
      /* 停止或中断：正文为空则不要留下空白行 */
      if (!rec.text.trim()) { rec.node.remove(); continue; }
      appendAssistantRecord(conv, { role, text: rec.text, tools: rec.tools });
    }
    rows.clear();
    state.streaming = null;
    setSendState(false);
    if (interrupted) {
      const last = startedRoles[startedRoles.length - 1];
      const rec = last ? rows.get(last) : null;
      if (rec && rec.text.trim()) rec.node.classList.add('is-interrupted');
    }
  };

  state.streaming = { convId: conv.id, close: null, rows, finishAll };
  setSendState(true);
  beginPending();
  /* 等 POST 回来期间也要有反馈：发送瞬间就摆上占位。 */
  const close = state.transport.openStream(
    conv.id,
    ticket,
    {
      onStart: (evt) => { startStream(evt.role, evt.name, evt.tools); },
      onDelta: applyDelta,
      onEnd: () => { finishAll(false); },
      onError: (err) => {
        clearPending();
        appendNotice('连接中断：' + stripEmoji(String(err && err.message ? err.message : '')));
        finishAll(true);
      },
    },
  );
  if (state.streaming) state.streaming.close = close;
}

let appendAssistantRecord = function (conv, streamingMsg) {
  const target = state.conversations.find((c) => c.id === conv.id);
  if (target) {
    target.messages.push({
      who: 'agent',
      role: streamingMsg.role || target.role,
      text: streamingMsg.text,
      tools: streamingMsg.tools || null,
      ts: new Date().toISOString(),
    });
    target.updated_at = new Date().toISOString();
    renderList();
  }
};

function stopStream() {
  const s = state.streaming;
  if (s && s.close) s.close();
  /* 停止时把已收到的正文落进会话，未完的行去掉光标 */
  if (s && typeof s.finishAll === 'function') s.finishAll(true);
  else {
    finishStreamingRow();
    state.streaming = null;
    setSendState(false);
  }
}

function finishStreamingRow() {
  const rows = document.querySelectorAll('[data-messages] [data-streaming]');
  Array.prototype.forEach.call(rows, (row) => {
    row.removeAttribute('data-streaming');
    const cursor = row.querySelector('.chat-cursor');
    if (cursor) cursor.remove();
  });
  /* 等待期占位也要清掉：停止时不能留下一条永远「正在思考」 */
  const pending = document.querySelectorAll('[data-messages] [data-pending]');
  Array.prototype.forEach.call(pending, (row) => row.remove());
}

function appendNotice(text) {
  /* 页面级 toast：新建/删除在会话未打开时消息区不可见，提示必须全局可见 */
  const existing = document.querySelector('[data-chat-toast]');
  if (existing) existing.remove();
  const toast = el('div', 'chat-toast', { text: stripEmoji(text), role: 'status' });
  toast.setAttribute('data-chat-toast', '');
  document.body.appendChild(toast);
  setTimeout(() => toast.classList.add('is-visible'), 10);
  setTimeout(() => {
    toast.classList.remove('is-visible');
    setTimeout(() => toast.remove(), 300);
  }, 3600);
}

/* ————— composer：chips / @输入 / 附件 / 联网开关 / 自适应高度 ————— */

function renderAttachments() {
  const row = $('[data-attach-row]');
  const item = $('[data-attach-item]');
  if (!row || !item) return;
  item.textContent = '';
  const list = state.attachments;
  row.hidden = !list.length;
  for (const a of list) {
    const badge = el('span', 'chat-attach-badge');
    badge.appendChild(el('span', '', { text: a.name + ' · ' + a.sizeLabel }));
    if (a.truncated) badge.appendChild(el('em', '', { text: '已截断' }));
    const del = document.createElement('button');
    del.type = 'button';
    del.setAttribute('aria-label', '移除附件 ' + a.name);
    del.textContent = '×';
    del.addEventListener('click', () => {
      state.attachments = state.attachments.filter((x) => x !== a);
      renderAttachments();
      setSendState(!!state.streaming);
    });
    badge.appendChild(del);
    item.appendChild(badge);
  }
}

/** start.tools 徽标文案：超 20 字截断加 title 提示（完整文案见 title）。 */
function toolsLabel(str) {
  const s = String(str || '').trim();
  if (!s) return null;
  if (s.length > 20) return { text: s.slice(0, 20) + '…', full: s };
  return { text: s, full: null };
}

function clearAttachments() {
  state.attachments = [];
  renderAttachments();
}

async function handleFiles(fileList) {
  const res = await extractFiles(fileList);
  for (const err of res.errors) appendNotice(err);
  for (const warn of res.files) if (warn.warning) appendNotice(warn.warning);
  if (res.files.length) {
    state.attachments = state.attachments.concat(res.files);
    renderAttachments();
    setSendState(!!state.streaming);
  }
}

function bindComposer(conv) {
  const input = $('[data-composer-input]');
  const send = $('[data-composer-send]');
  if (!input || !send) return;

  /* 联网搜索开关：纯前端记住本次会话选择（aria-pressed 即真值来源） */
  const webToggle = $('[data-chat-web-toggle]');
  if (webToggle) {
    webToggle.addEventListener('click', () => {
      const on = webToggle.getAttribute('aria-pressed') !== 'true';
      webToggle.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
  }

  /* 回形针按钮触发隐藏的 file input */
  const clip = $('[data-chat-attach]');
  const fileInput = $('[data-chat-file-input]');
  if (clip && fileInput) {
    clip.addEventListener('click', () => fileInput.click());
    fileInput.addEventListener('change', () => {
      const fl = fileInput.files;
      if (fl && fl.length) handleFiles(fl);
      fileInput.value = ''; /* 允许重复选同一文件 */
    });
  }

  input.addEventListener('input', () => {
    autoGrow(input);
    setSendState(!!state.streaming);
    const v = input.value;
    const at = v.lastIndexOf('@');
    if (at >= 0 && /^\s*$/.test(v.slice(at + 1))) {
      const chip = document.querySelector('[data-chip-mention="' + CSS.escape(v.slice(at)) + '"]');
      if (chip) chip.classList.add('is-pending');
    }
  });

  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      sendCurrent();
    }
  });

  send.addEventListener('click', sendCurrent);

  document.querySelectorAll('[data-chip-mention]').forEach((chip) => {
    chip.addEventListener('click', () => {
      const target = chip.dataset.chipMention;
      if (!target) return;
      const v = input.value;
      const at = v.lastIndexOf('@');
      if (at >= 0 && /^\s*$/.test(v.slice(at))) {
        input.value = v.slice(0, at) + target + ' ';
      } else {
        input.value = (v && !/\s$/.test(v) ? v + ' ' : v) + target + ' ';
      }
      input.focus();
      setSendState(!!state.streaming);
    });
  });
}

function autoGrow(input) {
  input.style.height = 'auto';
  input.style.height = Math.min(input.scrollHeight, 110) + 'px';
  input.classList.toggle('is-empty', input.value.length === 0);
}

/* ————— 新建 / 删除 ————— */

async function newConversation(body) {
  const res = await state.transport.createConversation(body);
  if (!res || !res.ok) {
    appendNotice('新建失败：' + stripEmoji(String(res && res.error ? res.error.message : '')));
    return;
  }
  const conv = res.data;
  if (conv && conv.id) {
    const exists = state.conversations.findIndex((c) => c.id === conv.id);
    if (exists >= 0) state.conversations[exists] = conv;
    else state.conversations.unshift(conv);
    renderList();
    openConversation(conv.id);
  }
}

async function removeConversation(id) {
  const res = await state.transport.deleteConversation(id);
  if (!res || !res.ok) {
    appendNotice('删除失败：' + stripEmoji(String(res && res.error ? res.error.message : '')));
    return;
  }
  state.conversations = state.conversations.filter((c) => c.id !== id);
  if (state.currentId === id) {
    state.currentId = null;
    const shell = $('[data-chat-shell]');
    const empty = $('[data-chat-empty]');
    const panel = $('[data-chat-panel]');
    shell.dataset.view = 'list';
    panel.hidden = true;
    empty.hidden = false;
    if (state.conversations.length) openConversation(state.conversations[0].id);
    else renderList();
  } else {
    renderList();
  }
}

/* ————— 事件绑定 / 启动 ————— */

function bindShell() {
  $('[data-chat-new-group]').addEventListener('click', () => newConversation({ kind: 'group' }));
  $('[data-chat-new-private]').addEventListener('click', () => {
    const layer = $('[data-role-layer]');
    const host = $('[data-role-options]');
    host.textContent = '';
    for (const role of ['courier', 'student', 'logistics', 'coach']) {
      const opt = el('button', 'chat-role-option', { type: 'button' });
      opt.appendChild(buildRoleAvatar(role, '34px'));
      const text = el('span');
      text.style.display = 'flex';
      text.style.flexDirection = 'column';
      text.appendChild(el('span', 'chat-role-name', { text: ROLE_NAMES[role] }));
      text.appendChild(el('span', 'chat-role-desc', { text: ROLE_DESCS[role] }));
      opt.appendChild(text);
      opt.addEventListener('click', () => {
        layer.hidden = true;
        newConversation({ kind: 'private', role });
      });
      host.appendChild(opt);
    }
    layer.hidden = false;
  });
  document.querySelectorAll('[data-role-close]').forEach((btn) => {
    btn.addEventListener('click', () => {
      $('[data-role-layer]').hidden = true;
    });
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') $('[data-role-layer]').hidden = true;
  });

  $('[data-chat-back]').addEventListener('click', () => {
    $('[data-chat-shell]').dataset.view = 'list';
  });
  $('[data-chat-delete]').addEventListener('click', () => {
    if (state.currentId) removeConversation(state.currentId);
  });

  bindComposer();
}

boot();
