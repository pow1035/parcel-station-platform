/* dom.js — ConversationChat / ConversationRow 的 vanilla DOM 构造层（无 React）。
 * 类名与结构 1:1 对齐 gbot-ui：
 *   会话行  = baby-grok-bot-conversation-row gbot-conversation-row（ConversationRow.tsx）
 *   消息行  = conversation-chat-message / __origin / __name / __badge / __bubble
 *             （ConversationChat.tsx ConversationMessage）
 *   时间分隔 = conversation-chat-time（45 分钟规则同上游 TIMESTAMP_GAP_MS）
 * 所有文本渲染必须经过 stripEmoji（红线：全站禁 emoji）。 */

export const TIMESTAMP_GAP_MS = 45 * 60 * 1000;

export const ROLE_NAMES = {
  courier: '快递商',
  student: '学生',
  logistics: '后勤',
  coach: 'AI教练',
};

export const ROLE_CLASSES = {
  courier: 'chat-role-courier',
  student: 'chat-role-student',
  logistics: 'chat-role-logistics',
  coach: 'chat-role-coach',
  user: 'chat-role-user',
};

export const ROLE_DESCS = {
  courier: '驿站经营方，负责定价与成本决策',
  student: '本月站点的实习店长',
  logistics: '网点与仓储安排的执行视角',
  coach: '复盘方法与经营策略的引导者',
};

const AUTHOR_CLASS_ORDER = { courier: 0, student: 1, logistics: 2, coach: 3, user: 4 };

/* ————— emoji 过滤（红线：全站禁 emoji；用于所有消息渲染） ————— */

const EMOJI_RE = new RegExp(
  '[' +
  '\\u{1F000}-\\u{1FAFF}' +
  '\\u{2600}-\\u{27BF}' +
  '\\u{2B00}-\\u{2BFF}' +
  '\\u{FE00}-\\u{FE0F}' +
  '\\u{1D000}-\\u{1D0FF}' +
  '\\u{20D0}-\\u{20FF}' +
  '\\u{2190}-\\u{21FF}' +
  '\\u{2300}-\\u{23FF}' +
  '\\u{25A0}-\\u{25FF}' +
  '\\u{2900}-\\u{297F}' +
  '\\u{2B50}\\u{3030}\\u{303D}\\u{3297}\\u{3299}\\u{303E}\\u{327F}' +
  ']|\\u{200D}|\\u{FE0E}|\\u{FE0F}|\\u{20E3}',
  'gu',
);

/** 过滤字符串中的 emoji 字符（含变体选择符、零宽连接符、emoji 修饰符、键帽序列）。 */
export function stripEmoji(text) {
  if (typeof text !== 'string') return '';
  return text
    .replace(/[#*0-9]\uFE0F?\u20E3/g, '')
    .replace(EMOJI_RE, '')
    .replace(/[ \t]{2,}/g, ' ');
}

export function el(tag, className, attrs) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (attrs) {
    for (const [k, v] of Object.entries(attrs)) {
      if (v === undefined || v === null) continue;
      if (k === 'text') node.textContent = v;
      else node.setAttribute(k, v);
    }
  }
  return node;
}

const dayStart = (date) =>
  new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();

/** 时间归一化：内核用秒级浮点（如 1795768857.88），前端统一转毫秒；ISO 字符串与毫秒数兼容。 */
export function toMs(ts) {
  if (ts === null || ts === undefined || ts === '') return NaN;
  if (typeof ts === 'number') return ts < 1e11 ? ts * 1000 : ts;
  if (typeof ts === 'string' && /^\d+(\.\d+)?$/.test(ts.trim())) {
    const n = parseFloat(ts);
    return n < 1e11 ? n * 1000 : n;
  }
  return Date.parse(ts);
}

/** 内核用户消息 who 记作 "me"，mock 历史用 "user"，两者都视为用户侧。 */
export function isUserWho(who) {
  return who === 'user' || who === 'me';
}

/* ConversationRow.tsx formatConversationTime：今天 时:分，昨天「昨天」，7 天内星期，其余 月/日。 */
export function formatConversationTime(timestamp) {
  const ms = toMs(timestamp);
  if (!Number.isFinite(ms) || ms <= 0) return '';
  const date = new Date(ms);
  const now = new Date();
  const days = Math.round((dayStart(now) - dayStart(date)) / 86_400_000);
  if (days <= 0) return date.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  if (days === 1) return '昨天';
  if (days < 7) return date.toLocaleDateString([], { weekday: 'short' });
  const opts = { month: 'numeric', day: 'numeric' };
  if (date.getFullYear() !== now.getFullYear()) opts.year = '2-digit';
  return date.toLocaleDateString([], opts);
}

/* ConversationChat.tsx formatDividerTime：当天时刻、昨天、7 天内星期、其余月日。 */
function formatDividerTime(ms) {
  const date = new Date(ms);
  const now = new Date();
  const days = Math.round((dayStart(now) - dayStart(date)) / 86_400_000);
  const time = date.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  if (days <= 0) return time;
  if (days === 1) return '昨天 ' + time;
  if (days < 7) return date.toLocaleDateString([], { weekday: 'long' }) + ' ' + time;
  return date.toLocaleDateString([], { month: 'short', day: 'numeric' }) + ' ' + time;
}

/* ————— 头像：真实立绘（每角色一张，来自 /images/avatar_<role>.webp） ————— */

const ROLE_AVATARS = {
  courier: '/images/avatar_courier.webp',
  student: '/images/avatar_student.webp',
  logistics: '/images/avatar_logistics.webp',
  coach: '/images/avatar_coach.webp',
};

function avatarPiece(role, slot) {
  const piece = el('span', 'chat-avatar-piece ' + (ROLE_CLASSES[role] || 'chat-role-user'));
  piece.dataset.slot = String(slot);
  piece.setAttribute('aria-hidden', 'true');
  const src = ROLE_AVATARS[role];
  if (src) {
    piece.style.backgroundImage = 'url("' + src + '")';
    piece.classList.add('has-art');
  }
  return piece;
}

/** 群聊拼贴头像（gbot-group-avatar 位格语义：四格 = 快递商/学生/后勤/教练）。 */
export function buildGroupAvatar(size) {
  const wrap = el('span', 'chat-avatar');
  if (size) wrap.style.width = wrap.style.height = size;
  const surface = el('span', 'chat-avatar__surface');
  ['courier', 'student', 'logistics', 'coach'].forEach((role, i) => {
    surface.appendChild(avatarPiece(role, i));
  });
  wrap.appendChild(surface);
  return wrap;
}

/** 私聊单角色头像（立绘）。 */
export function buildRoleAvatar(role, size) {
  const wrap = el('span', 'chat-avatar');
  if (size) wrap.style.width = wrap.style.height = size;
  const single = el('span', 'chat-avatar-single ' + (ROLE_CLASSES[role] || 'chat-role-user'));
  single.setAttribute('aria-hidden', 'true');
  const src = ROLE_AVATARS[role];
  if (src) {
    single.style.backgroundImage = 'url("' + src + '")';
    single.classList.add('has-art');
  }
  wrap.appendChild(single);
  return wrap;
}

/** 消息名行旁的 mini 拼贴头像（群聊 Agent 发言人区分）。 */
export function buildMiniAvatar(roles, size) {
  const wrap = el('span', 'conversation-chat-message__mini-avatar');
  if (size) wrap.style.width = wrap.style.height = size;
  const list = (roles && roles.length ? roles : ['coach']).slice(0, 4);
  list.forEach((role, i) => wrap.appendChild(avatarPiece(role, i)));
  return wrap;
}

export function roleAuthorMeta(role) {
  return { cls: ROLE_CLASSES[role] || 'chat-role-user', order: AUTHOR_CLASS_ORDER[role] ?? 9 };
}

/* ————— 会话行（ConversationRow.tsx 结构：avatar / head(title+dot+time) / preview） ————— */

export function buildConversationRow(conv, opts) {
  const selected = !!(opts && opts.selected);
  const isGroup = conv.kind === 'group';
  const row = el(
    'button',
    'baby-grok-bot-conversation-row gbot-conversation-row',
    { type: 'button' },
  );
  row.dataset.id = conv.id;
  row.dataset.kind = isGroup ? 'group' : 'private';
  if (selected) row.setAttribute('data-active', '');
  if (conv.unread) row.setAttribute('data-unread', '');
  row.setAttribute('aria-current', selected ? 'page' : 'false');

  const avatar = isGroup
    ? buildGroupAvatar('42px')
    : buildRoleAvatar(conv.role || 'courier', '42px');
  avatar.classList.add('gbot-conversation-row__avatar');
  row.appendChild(avatar);

  const body = el('span', 'gbot-conversation-row__body');
  const head = el('span', 'gbot-conversation-row__head');
  const title = el('span', 'gbot-conversation-row__title', { text: stripEmoji(conv.title || '') });
  head.appendChild(title);
  if (conv.unread) head.appendChild(el('span', 'gbot-conversation-row__unread-dot'));
  const time = formatConversationTime(conv.updated_at);
  if (time) head.appendChild(el('span', 'gbot-conversation-row__time tabular-nums', { text: time }));
  body.appendChild(head);

  const last = conv.messages && conv.messages.length ? conv.messages[conv.messages.length - 1] : null;
  const preview = last ? stripEmoji(last.text || '').replace(/\s+/g, ' ').trim() : '';
  if (preview) body.appendChild(el('span', 'gbot-conversation-row__preview', { text: preview }));
  row.appendChild(body);

  const del = el('span', 'chat-row-delete');
  del.setAttribute('role', 'button');
  del.setAttribute('tabindex', '0');
  del.setAttribute('aria-label', '删除会话 ' + title.textContent);
  del.setAttribute('data-chat-row-delete', '');
  del.innerHTML =
    '<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M4.5 7h15"></path><path d="M9.5 7V5.2A1.2 1.2 0 0 1 10.7 4h2.6a1.2 1.2 0 0 1 1.2 1.2V7"></path><path d="M6.5 7l.9 11.6a1.4 1.4 0 0 0 1.4 1.3h6.4a1.4 1.4 0 0 0 1.4-1.3L17.5 7"></path></svg>';
  row.appendChild(del);
  return row;
}

/* ————— markdown 极简渲染（开放阅读面正文；先 stripEmoji 再转义，无 XSS 面） ————— */

function escapeHtml(text) {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

/* Markdown 渲染：优先用本地 vendor 的 marked（完整语法：标题/表格/列表/代码块/引用），
   不可用时降级到极简内建渲染器。两路都做 emoji 过滤与 XSS 转义。 */
let _marked = null;
try {
  if (typeof window !== 'undefined' && window.marked && typeof window.marked.parse === 'function') {
    window.marked.setOptions({ gfm: true, breaks: true });
    _marked = window.marked;
  }
} catch { /* ignore */ }

function mdEscapeHtml(s) {
  return s
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function renderSimple(text) {
  const src = mdEscapeHtml(stripEmoji(String(text == null ? '' : text)));
  const blocks = src.split(/\n{2,}/);
  const out = [];
  for (const block of blocks) {
    const raw = block.replace(/\n/g, ' ').trim();
    if (!raw) continue;
    let html;
    if (/^####\s+/.test(raw)) html = '<h4>' + raw.replace(/^####\s+/, '') + '</h4>';
    else if (/^###\s+/.test(raw)) html = '<h3>' + raw.replace(/^###\s+/, '') + '</h3>';
    else if (/^##\s+/.test(raw)) html = '<h2>' + raw.replace(/^##\s+/, '') + '</h2>';
    else if (/^#\s+/.test(raw)) html = '<h1>' + raw.replace(/^#\s+/, '') + '</h1>';
    else if (/^(-|[*-]|•)\s+/m.test(block)) {
      const items = block
        .split('\n')
        .map((line) => line.trim())
        .filter((line) => /^(-|[*-]|•)\s+/.test(line))
        .map((line) => '<li>' + inline(line.replace(/^(-|[*-]|•)\s+/, '')) + '</li>');
      html = '<ul>' + items.join('') + '</ul>';
    } else html = '<p>' + inline(raw) + '</p>';
    out.push(html);
  }
  return out.join('');
}

export function renderMarkdown(text) {
  const clean = stripEmoji(String(text == null ? '' : text));
  if (_marked) {
    try {
      // marked 只负责结构化；XSS 防护：先转义原文本再交给 marked 会破坏语法，
      // 这里用 marked 输出后做「白名单净化」：禁 script/iframe/事件属性/协议外链接
      const html = _marked.parse(clean);
      return sanitizeHtml(html);
    } catch { /* fallthrough */ }
  }
  return renderSimple(clean);
}

/* 极简白名单净化：允许常用排版标签，剔除脚本向量（同 marked 建议的 sanitize 思路） */
function sanitizeHtml(html) {
  let s = String(html);
  // 剔除危险标签整体
  s = s.replace(/<(script|iframe|object|embed|style|form|input|button)[^>]*>[\s\S]*?<\/\1>/gi, '');
  s = s.replace(/<(script|iframe|object|embed|style|form|input|button)[^>]*\/?>/gi, '');
  // 剔除事件属性与 javascript: 协议
  s = s.replace(/\son\w+\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)/gi, '');
  s = s.replace(/href\s*=\s*("|')\s*(javascript|vbscript|data):[^"']*\1/gi, 'href="#"');
  return s;
}

function inline(s) {
  return s
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/`([^`]+)`/g, '<code>$1</code>');
}

/* ————— 消息行（ConversationMessage.tsx 结构；开放阅读面：Agent 无气泡容器） —————
 * opts: { showName(bool), miniRoles([role]) or authorCls, streaming(bool), side('user'|'agent'),
 *         attachments([{name,sizeLabel}]), tools(str), thinking(bool) } */

/** 「正在思考」占位：模型还没吐第一个字时占住位置，让等待有明确反馈。
 *  纯 CSS 三点呼吸，无渐变无发光，符合全站视觉红线。 */
export function buildThinking(text) {
  const box = el('span', 'chat-thinking');
  box.appendChild(el('span', 'chat-thinking__label', { text: text || '正在思考' }));
  const dots = el('span', 'chat-thinking__dots');
  dots.setAttribute('aria-hidden', 'true');
  for (let i = 0; i < 3; i++) dots.appendChild(el('span', ''));
  box.appendChild(dots);
  return box;
}

export function buildMessageRow(text, opts) {
  const o = opts || {};
  const isUser = o.side === 'user';
  const row = el(
    'div',
    'conversation-chat-message' + (isUser ? ' conversation-chat-message--user' : ''),
  );
  row.dataset.side = isUser ? 'user' : 'agent';
  if (o.msgId) row.dataset.msgId = o.msgId;

  if (o.showName) {
    const origin = el('div', 'conversation-chat-message__origin');
    if (o.miniRoles) origin.appendChild(buildMiniAvatar(o.miniRoles, '18px'));
    origin.appendChild(el('span', 'conversation-chat-message__name', { text: stripEmoji(o.authorName || '') }));
    const badgeText = isUser ? '' : 'BOT';
    if (badgeText) origin.appendChild(el('span', 'conversation-chat-message__badge', { text: badgeText }));
    /* start.tools 引用徽标（如「联网搜索（bocha，5 条结果）」）：名行旁小 pill，克制。
       o.tools 传 {text, full}（超 20 字截断，full 做 title）；兼容直接传字符串。 */
    if (o.tools) {
      const label = typeof o.tools === 'string' ? { text: o.tools, full: null } : o.tools;
      const tool = el('span', 'chat-msg-tool', { text: stripEmoji(label.text || '') });
      if (label.full) tool.title = stripEmoji(label.full);
      origin.appendChild(tool);
    }
    row.appendChild(origin);
  } else if (o.tools) {
    /* 无名行（私聊）时徽标放正文上方 */
    const toolRow = el('div', 'chat-msg-attach');
    const label = typeof o.tools === 'string' ? { text: o.tools, full: null } : o.tools;
    const tool = el('span', 'chat-msg-tool', { text: stripEmoji(label.text || '') });
    if (label.full) tool.title = stripEmoji(label.full);
    toolRow.appendChild(tool);
    row.appendChild(toolRow);
  }

  /* 附件名徽标（用户消息发送时携带的文件） */
  if (o.attachments && o.attachments.length) {
    const attach = el('div', 'chat-msg-attach');
    for (const a of o.attachments) {
      attach.appendChild(el('span', '', { text: a.name + (a.sizeLabel ? ' · ' + a.sizeLabel : '') }));
    }
    row.appendChild(attach);
  }

  const body = el('div', 'conversation-chat-message__body');
  const bubble = el('div', 'conversation-chat-message__bubble');
  const md = el('div', 'markdown');
  if (o.thinking) {
    md.appendChild(buildThinking(o.thinkingLabel));
  } else {
    md.innerHTML = renderMarkdown(text);
    if (o.streaming) md.appendChild(el('span', 'chat-cursor'));
  }
  bubble.appendChild(md);
  body.appendChild(bubble);
  row.appendChild(body);
  return row;
}

/* ————— 时间分隔（45 分钟规则，同上游 shouldShowTimestamp） ————— */

export function maybeTimeDivider(tsText, prevTsText) {
  const ms = toMs(tsText);
  if (!Number.isFinite(ms) || ms <= 0) return null;
  if (prevTsText) {
    const prevMs = toMs(prevTsText);
    if (Number.isFinite(prevMs) && prevMs > 0 && ms - prevMs < TIMESTAMP_GAP_MS) return null;
  }
  return el('div', 'conversation-chat-time tabular-nums', {
    role: 'separator',
    text: formatDividerTime(ms),
  });
}
