/* api.js — 对话层 REST + SSE 客户端（契约：CONTRACT.md「对话层」节）。
 * - GET  /api/station/chat/conversations          列表
 * - POST /api/station/chat/conversations          新建 {kind:"group"|"private", role?}
 * - DELETE /api/station/chat/conversations/{id}   删除
 * - POST /api/station/chat/conversations/{id}/messages  发送 {text}（@语法随文本原样传后端）
 * - GET  /api/station/chat/conversations/{id}/stream?ticket=<id>  SSE（start/delta/end）
 * fetch 失败一律 resolve(null) 式优雅降级：调用方展示空态，对话线程不崩。 */

const BASE = '/api/station/chat';

async function jsonOrThrow(resp) {
  if (!resp.ok) {
    let detail = 'HTTP ' + resp.status;
    try {
      const data = await resp.json();
      if (data && data.detail) detail = String(data.detail);
    } catch { /* 非 JSON 错误体保持状态码文案 */ }
    const err = new Error(detail);
    err.status = resp.status;
    throw err;
  }
  return resp.json();
}

async function safeJson(promise) {
  try {
    return { ok: true, data: await jsonOrThrow(await promise) };
  } catch (err) {
    /* 未登录/会话过期：整页跳登录页（带回跳），对话线程任何静默失败都归于此因时优先处理 */
    if (err && err.status === 401 && !/\/chat\//.test(location.search || '')) {
      location.href = '/login/?next=/chat/';
    }
    return { ok: false, error: err };
  }
}

export function fetchConversations() {
  return safeJson(fetch(BASE + '/conversations', { headers: { Accept: 'application/json' } }));
}

export function createConversation(body) {
  return safeJson(
    fetch(BASE + '/conversations', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }),
  ).then((res) => {
    /* 内核返回包一层 {"conversation": {...}}：解包为平铺会话对象（保持 {ok, data} 结构） */
    if (res.ok && res.data && res.data.conversation) res.data = res.data.conversation;
    return res;
  });
}

export function deleteConversation(id) {
  return safeJson(fetch(BASE + '/conversations/' + encodeURIComponent(id), { method: 'DELETE' }));
}

/** 发消息：HTTP 立即返回 {planner?, replies}；回复正文走 SSE 流。
 * body 可选扩展 {tools:{web_search,files}}（不传 = 不用工具，向后兼容）。 */
export function sendMessage(id, text, body) {
  const payload = body && typeof body === 'object' ? body : { text };
  return safeJson(
    fetch(BASE + '/conversations/' + encodeURIComponent(id) + '/messages', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  );
}

/**
 * 消费 SSE 流：event: start {role,name} / delta {role,text} / end {role}。
 * handlers: { onStart(startEvt), onDelta(deltaEvt), onEnd(endEvt), onError(err) }
 * 返回 close()。数据行按 SSE 规范以空行分帧解析（data: 为 JSON）。
 */
export function openStream(id, ticket, handlers) {
  const ctrl = new AbortController();
  (async () => {
    try {
      const url =
        BASE + '/conversations/' + encodeURIComponent(id) + '/stream?ticket=' + encodeURIComponent(ticket);
      const resp = await fetch(url, { headers: { Accept: 'text/event-stream' }, signal: ctrl.signal });
      if (!resp.ok || !resp.body) throw new Error('HTTP ' + resp.status);
      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      let eventName = 'message';
      let dataLines = [];
      const flush = () => {
        if (!dataLines.length && eventName === 'message') return;
        let payload = null;
        const raw = dataLines.join('\n');
        dataLines = [];
        try {
          payload = raw ? JSON.parse(raw) : {};
        } catch {
          payload = { text: raw };
        }
        if (eventName === 'start' && handlers.onStart) handlers.onStart(payload);
        else if (eventName === 'delta' && handlers.onDelta) handlers.onDelta(payload);
        else if (eventName === 'end' && handlers.onEnd) handlers.onEnd(payload);
        eventName = 'message';
      };
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let idx;
        while ((idx = buffer.indexOf('\n')) >= 0) {
          const line = buffer.slice(0, idx).replace(/\r$/, '');
          buffer = buffer.slice(idx + 1);
          if (line === '') {
            flush();
          } else if (line.startsWith(':')) {
            /* SSE 注释心跳（内核 : ping ...），忽略 */
          } else if (line.startsWith('event:')) {
            eventName = line.slice(6).trim();
          } else if (line.startsWith('data:')) {
            dataLines.push(line.slice(5).trim());
          }
        }
      }
      flush();
      if (handlers.onEnd) handlers.onEnd({});
    } catch (err) {
      if (!ctrl.signal.aborted && handlers.onError) handlers.onError(err);
    }
  })();
  return function close() {
    ctrl.abort();
  };
}
