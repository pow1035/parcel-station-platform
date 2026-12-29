/* mock.js — TEST-ONLY 本地 mock（无构建静态自测用）。
 * 启用条件：URL 带 ?mock=1。用内置假数据与定时器驱动的假 SSE 跑通完整 UI 流程，
 * 与真实 /api/station/* 契约同形：conversations 数组、start/delta/end 事件结构一致。
 * 生产/部署路径完全不加载此文件（chat.js 仅在 mock 开关打开时 dynamic import）。 */

const now = Date.now();
const min = 60 * 1000;

const state = {
  seq: 3,
  conversations: [
    {
      id: 'c-group',
      kind: 'group',
      title: '经营群聊',
      updated_at: new Date(now - 4 * min).toISOString(),
      unread: false,
      messages: [
        { who: 'user', text: '各位看看这个月的定价策略，运费 2.4 元一单合适吗？', ts: new Date(now - 46 * min).toISOString() },
        { who: 'courier', text: '2.4 元贴着盈亏线，建议先看仓储档位。STAFF 中档加 DEVICE 中档的组合，固定成本会吃掉约三成毛利。', ts: new Date(now - 44 * min).toISOString() },
        { who: 'student', text: '需求函数是 P=2.0-0.0005Q，定价 2.4 时日均单量大概落在 900 件附近，得看满意度权重。', ts: new Date(now - 42 * min).toISOString() },
        { who: 'logistics', text: '仓储如果上高档，爆仓投诉会明显下降，但要盯中转排班，否则时效投诉会抬头。', ts: new Date(now - 40 * min).toISOString() },
        { who: 'coach', text: '先别急着定数。把「满意度 50 / 利润 50」的权重记住：前期 6 期不评分，可以用低定价换满意度基本盘。', ts: new Date(now - 38 * min).toISOString() },
        { who: 'user', text: '那前 6 期我压低价格抢满意度，第 7 期开始提价收利润。', ts: new Date(now - 4 * min).toISOString() },
      ],
    },
    {
      id: 'c-courier',
      kind: 'private',
      role: 'courier',
      title: '快递商',
      updated_at: new Date(now - 3 * 60 * min).toISOString(),
      unread: false,
      messages: [
        { who: 'user', text: '单件成本怎么估比较稳？', ts: new Date(new Date(now - 3 * 60 * min).getTime() - 2 * min).toISOString() },
        { who: 'courier', text: '把人工预算和设备档位换算成每单固定成本，再加每单耗材。报价低于这个数就是裸亏。', ts: new Date(now - 3 * 60 * min).toISOString() },
      ],
    },
    {
      id: 'c-coach',
      kind: 'private',
      role: 'coach',
      title: 'AI教练',
      updated_at: new Date(now - 26 * 60 * min).toISOString(),
      unread: true,
      messages: [
        { who: 'user', text: '上一期连亏三期之后应该先动哪个档位？', ts: new Date(new Date(now - 26 * 60 * min).getTime() - 3 * min).toISOString() },
        { who: 'coach', text: '先降人力预算到低档止血，设备保持中档别动。连亏时最容易犯的错是同时动三个档位，变量失控。', ts: new Date(now - 26 * 60 * min).toISOString() },
      ],
    },
  ],
};

const groupRoles = ['courier', 'student', 'logistics', 'coach'];
let lastToolsFlag = false; /* test-only：记录最近一次 sendMessage 是否带 tools，供假 SSE 回带 tools 标签 */

function replierRole(id) {
  const conv = state.conversations.find((c) => c.id === id);
  if (!conv) return 'coach';
  return conv.kind === 'group' ? null : conv.role || 'coach';
}

function offlineNotice() {
  /* 模拟后端 LLM 不可用降级文本（原文含 emoji，前端 stripEmoji 负责过滤） */
  return '（大模型当前不可用，以下为离线提示）\n\ud83d\udea7 网络或模型服务暂时不可用 \ud83d\ude4f 请稍后重试，对话线程不会崩溃。';
}

function roleReply(conv, text, role) {
  if (conv.kind === 'group') {
    if (text.indexOf('@教练') >= 0 && role === 'coach') return '教练视角：你的 @点名我收到了。先把五条硬规则背下来，再谈节奏：满意度连续两期过低会触发出局线。';
    if (text.indexOf('@快递商') >= 0 && role === 'courier') return '快递商视角：收到 @点名。这单报价扣掉固定成本后净剩不到 0.3 元，建议提价 0.2 元试试需求弹性。';
    if (text.indexOf('@学生') >= 0 && role === 'student') return '学生视角：我算了一下，@点名 的方案在 900 单附近会把满意度拉到 0.72，刚好压着 0.70 的约束线。';
    if (text.indexOf('@后勤') >= 0 && role === 'logistics') return '后勤视角：@点名 提价之前先把仓储档位确认了，爆仓一次投诉抵三天利润。';
    if (text.indexOf('@全体') >= 0) {
      return {
        courier: '快递商视角：@全体 收到，我先报成本底线。',
        student: '学生视角：@全体 收到，我补需求侧测算。',
        logistics: '后勤视角：@全体 收到，排班与仓储我来盯。',
        coach: '教练视角：@全体 收到，最终节奏我来把关。',
      }[role];
    }
    return {
      courier: '快递商视角：从成本端看，这个月固定开销已经锁死，定价动作要在毛利空间里做。',
      student: '学生视角：从需求端看，价格每升 0.1 元，单量大约掉 40 件，弹性偏敏感。',
      logistics: '后勤视角：从履约端看，档位切换有滞后，提前一期布局更稳。',
      coach: '教练视角：把「满意度 50 / 利润 50」权重放进决策，先守住 0.70 约束再谈利润。',
    }[role];
  }
  if (role === 'courier') return '快递商视角：单件成本按「人工预算 + 设备折旧 + 耗材」三段拆开估，定价低于合计就是裸亏。';
  if (role === 'student') return '学生视角：需求函数 P=2.0-0.0005Q 代入你的定价就能反推单量，再乘单件毛利看利润。';
  if (role === 'logistics') return '后勤视角：仓储档位决定爆仓概率，人员预算决定中转时效，两件事分开盯。';
  return '教练视角：复盘节奏建议一期只动一个变量，连续亏损时先降人力预算止血。';
}

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export const mock = {
  enabled() {
    try {
      return new URLSearchParams(location.search).has('mock');
    } catch {
      return false;
    }
  },

  async fetchConversations() {
    await wait(220);
    return { ok: true, data: JSON.parse(JSON.stringify(state.conversations)) };
  },

  async createConversation(body) {
    await wait(260);
    const kind = body && body.kind === 'private' ? 'private' : 'group';
    const conv =
      kind === 'group'
        ? { id: 'c-' + ++state.seq, kind: 'group', title: '经营群聊', updated_at: new Date().toISOString(), unread: false, messages: [] }
        : {
            id: 'c-' + ++state.seq,
            kind: 'private',
            role: body.role || 'coach',
            title: { courier: '快递商', student: '学生', logistics: '后勤', coach: 'AI教练' }[body.role || 'coach'],
            updated_at: new Date().toISOString(),
            unread: false,
            messages: [],
          };
    state.conversations.unshift(conv);
    return { ok: true, data: JSON.parse(JSON.stringify(conv)) };
  },

  async deleteConversation(id) {
    await wait(180);
    state.conversations = state.conversations.filter((c) => c.id !== id);
    return { ok: true, data: { removed: id } };
  },

  async sendMessage(id, text, body) {
    await wait(200);
    const conv = state.conversations.find((c) => c.id === id);
    if (!conv) return { ok: false, error: new Error('会话不存在') };
    conv.messages.push({ who: 'user', text, ts: new Date().toISOString() });
    conv.updated_at = new Date().toISOString();
    /* test-only：模拟 tools 透传（真实内核由 start 事件回带 tools 字符串） */
    const toolsFlag = body && body.tools;
    lastToolsFlag = !!toolsFlag;
    let planner;
    if (conv.kind === 'group') {
      const mentioned = ['@快递商', '@学生', '@后勤', '@教练'].filter((m) => text.indexOf(m) >= 0);
      const order = mentioned.length
        ? groupRoles.filter((r) => mentioned.some((m) => m.indexOf({ courier: '快递商', student: '学生', logistics: '后勤', coach: '教练' }[r]) >= 0))
        : groupRoles.slice();
      planner = order;
    }
    return {
      ok: true,
      data: { planner, replies: [{ role: conv.kind === 'group' ? null : conv.role, name: conv.title }], tools_used: !!toolsFlag },
    };
  },

  /** 假 SSE：start -> 多个 delta -> end，逐字推送（定时器驱动，与真实事件结构一致）。 */
  openStream(id, ticket, handlers) {
    let closed = false;
    (async () => {
      try {
        const conv = state.conversations.find((c) => c.id === id);
        if (!conv) throw new Error('会话不存在');
        await wait(240);
        if (closed) return;
        /* test-only：模拟 start.tools（真实内核由搜索后端决定文案） */
        const lastToolsLabel = lastToolsFlag ? '联网搜索（duckduckgo，3 条结果）' : null;
        const convRoles = conv.kind === 'group' ? plannerOrder(conv, ticket) : [conv.role || 'coach'];
        for (const role of convRoles) {
          if (closed) return;
          const name = { courier: '快递商', student: '学生', logistics: '后勤', coach: 'AI教练' }[role];
          handlers.onStart && handlers.onStart({ role, name, tools: lastToolsLabel });
          const text =
            ticket === 'ticket-offline' ? offlineNotice() : roleReply(conv, lastUserText(conv), role);
          for (const piece of chunks(text)) {
            if (closed) return;
            await wait(26);
            handlers.onDelta && handlers.onDelta({ role, text: piece });
          }
          if (closed) return;
          handlers.onEnd && handlers.onEnd({ role });
          if (conv.kind === 'group') await wait(160);
        }
      } catch (err) {
        if (!closed && handlers.onError) handlers.onError(err);
      }
    })();
    return function close() {
      closed = true;
    };
  },
};

function plannerOrder(conv, ticket) {
  const last = conv.messages[conv.messages.length - 1] || { text: '' };
  const mentioned = ['@快递商', '@学生', '@后勤', '@教练'].filter((m) => last.text.indexOf(m) >= 0);
  void ticket;
  if (mentioned.length) {
    const key = { '@快递商': 'courier', '@学生': 'student', '@后勤': 'logistics', '@教练': 'coach' };
    return mentioned.map((m) => key[m]);
  }
  return groupRoles.slice();
}

function lastUserText(conv) {
  for (let i = conv.messages.length - 1; i >= 0; i--) {
    if (conv.messages[i].who === 'user') return conv.messages[i].text;
  }
  return '';
}

/** 按 2-4 字符切片模拟逐字流式。 */
function chunks(text) {
  const arr = [];
  let i = 0;
  while (i < text.length) {
    const step = 2 + Math.floor(Math.random() * 3);
    arr.push(text.slice(i, i + step));
    i += step;
  }
  return arr;
}

export default mock;
