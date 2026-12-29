/* 多智能体快递驿站平台 · 本地开发服务器（Node ESM，无三方依赖）
 * 职责：
 *   1. 静态服务 station/ 目录（/ -> index.html；未命中 -> 骨架风格 404 页）
 *   2. /api/auth/*、/api/run/* 透明反代到内核 127.0.0.1:8790（FastAPI school 层：
 *      账号注册登录、session cookie、整轮控制、成绩公布全在内核 SQLite）。
 *      本文件不再保存任何用户资料或会话状态。
 *   3. 业务反代 /api/station/* -> 127.0.0.1:8790（游戏内核），cookie 透传，未登录 401
 *   4. 页面守卫：/teacher 仅教师（前端跳转 + 后端接口双重校验）；/play 学生入口
 *   5. /api/model-test：服务端探活 OpenAI 兼容 chat/completions（页面配置只存 localStorage，
 *      测试请求经这里转发以绕开浏览器 CORS；密钥不落盘、不回显）
 * 启动：node server.mjs   端口 8788（PORT 环境变量可覆盖）
 */
import http from 'node:http';
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
import zlib from 'node:zlib';
import { fileURLToPath } from 'node:url';

const ROOT = path.dirname(fileURLToPath(import.meta.url));
const PUBLIC_DIR = ROOT; // 静态根 = station/ 目录本身
const PORT = Number(process.env.PORT || 8788);
const HOST = String(process.env.HOST || '127.0.0.1').trim();
const KERNEL_BASE = String(process.env.STATION_KERNEL_BASE_URL || 'http://127.0.0.1:8790').trim().replace(/\/+$/, '');
const UPSTREAM_TIMEOUT_MS = 15000;
const MODEL_TEST_TIMEOUT_MS = Math.max(2000, Number(process.env.MODEL_TEST_TIMEOUT_MS || 20000));
const MODEL_TEST_LIMIT = Number(process.env.MODEL_TEST_MAX_CHARS || 8);
const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  '.jpeg': 'image/jpeg',
  '.webp': 'image/webp',
  '.gif': 'image/gif',
  '.ico': 'image/x-icon',
  '.woff': 'font/woff',
  '.woff2': 'font/woff2',
  '.ttf': 'font/ttf',
  '.txt': 'text/plain; charset=utf-8',
  '.map': 'application/json; charset=utf-8',
  '.csv': 'text/csv; charset=utf-8'
};

// ---- 通用小工具 ----
function json(res, status, value) {
  const body = JSON.stringify(value);
  res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8', 'Content-Length': Buffer.byteLength(body) });
  res.end(body);
}

function sendError(res, status, message) {
  json(res, status, { detail: message });
}

function readRequest(req, limit = 64 * 1024) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    let size = 0;
    req.on('data', (chunk) => {
      size += chunk.length;
      if (size > limit) {
        reject(new Error('请求体过大'));
        req.destroy();
        return;
      }
      chunks.push(chunk);
    });
    req.on('end', () => resolve(Buffer.concat(chunks)));
    req.on('error', reject);
  });
}

function parseJsonBody(body) {
  try {
    return JSON.parse(body.toString('utf8') || '{}');
  } catch {
    throw new Error('请求体不是合法 JSON');
  }
}

function redactSecrets(message, ...secrets) {
  let text = String(message || '未知错误');
  for (const secret of secrets) {
    const value = String(secret || '').trim();
    if (value.length >= 6) text = text.split(value).join('******');
  }
  return text;
}

/* 会话查询只经内核：读 session cookie -> /auth/session（cookie 透传）。 */
async function sessionOf(req) {
  try {
    const upstream = await fetch(`${KERNEL_BASE}/auth/session`, {
      headers: { cookie: req.headers.cookie || '', accept: 'application/json' },
      signal: AbortSignal.timeout(UPSTREAM_TIMEOUT_MS)
    });
    if (!upstream.ok) return null;
    const data = await upstream.json();
    return data && data.authenticated ? data.user : null;
  } catch {
    return null;
  }
}

/* 把浏览器请求原样代理到内核（cookie / method / body 全透传），JSON 响应回写。 */
async function proxyToKernel(req, res, pathname, search, timeoutMs = 180000) {
  const target = `${KERNEL_BASE}${pathname}${search || ''}`;
  let requestBody;
  if (req.method === 'GET' || req.method === 'HEAD') {
    requestBody = undefined;
  } else {
    requestBody = await readRequest(req, 1024 * 1024);
  }
  const headers = { cookie: req.headers.cookie || '', accept: 'application/json' };
  if (requestBody !== undefined) headers['content-type'] = req.headers['content-type'] || 'application/json';
  let upstream;
  try {
    upstream = await fetch(target, { method: req.method, headers, body: requestBody, signal: AbortSignal.timeout(timeoutMs) });
  } catch (error) {
    const message = String(error.message || '');
    if (message.includes('fetch failed') || message.includes('ECONNREFUSED') || message.includes('ENOTFOUND')) {
      return sendError(res, 502, '内核服务暂时不可用（127.0.0.1:8790 未启动），请稍后再试');
    }
    if (error.name === 'TimeoutError') return sendError(res, 504, '内核服务响应超时');
    return sendError(res, 502, `内核服务转发失败：${message}`);
  }
  const text = await upstream.text();
  let out = text;
  try { out = JSON.stringify(JSON.parse(text)); } catch { /* 非 JSON 透传 */ }
  const headersOut = { 'Content-Type': upstream.headers.get('content-type') || 'application/json; charset=utf-8' };
  const setCookie = upstream.headers.get('set-cookie');
  if (setCookie) headersOut['Set-Cookie'] = setCookie;
  res.writeHead(upstream.status, headersOut);
  res.end(out);
  return upstream.status;
}

// ---- 平台层说明：账号/会话/轮次/成绩全部在内核 SQLite（school.py）----
// 本文件只做转发与页面守卫，不再保存任何用户资料或会话状态。

function upstreamErrorDetail(status, payloadText) {
  if (status === 401 || status === 403) return '密钥无效或没有访问该模型的权限';
  if (status === 404) return '接口地址或模型名不存在，请检查 Base URL 与模型 ID';
  if (status === 429) return '上游限流，请稍后再试';
  if (status >= 500) return `模型服务端错误（HTTP ${status}）`;
  let detail = '';
  try {
    const data = JSON.parse(payloadText || '{}');
    detail = data?.error?.message || data?.detail || data?.error || '';
    if (typeof detail !== 'string') detail = JSON.stringify(detail);
  } catch { detail = String(payloadText || '').slice(0, 200); }
  return detail ? `模型服务返回错误：${detail}` : `模型服务返回错误（HTTP ${status}）`;
}

async function handleApi(req, res, url) {
  const pathname = url.pathname;

  if (req.method === 'GET' && pathname === '/api/health') {
    return json(res, 200, { ok: true, service: 'station-shell' });
  }

  // ---- 平台层（内核 school.py）：登录注册 / 整轮控制 / 成绩，全部透明代理 ----
  // /api/auth/login -> 内核 /auth/login；/api/run/state -> 内核 /run/state（前缀映射）
  if (pathname === '/api/auth' || pathname.startsWith('/api/auth/') ||
      pathname === '/api/run' || pathname.startsWith('/api/run/')) {
    const relative = pathname.startsWith('/api/auth')
      ? '/auth' + pathname.slice('/api/auth'.length)
      : '/run' + pathname.slice('/api/run'.length);
    return proxyToKernel(req, res, relative, url.search);
  }

  if (req.method === 'GET' && pathname === '/api/auth/config') {
    // 账号体系在平台内核：注册在登录页内完成，无外部注册地址
    return json(res, 200, { signup_url: null, local: true });
  }

  // 模型服务配置探活：POST {base_url, api_key, model} -> chat/completions 一发一收。
  // 密钥只经内存转发，不写日志、不落盘；页面本地仅存 localStorage。
  if (req.method === 'POST' && pathname === '/api/model-test') {
    const body = parseJsonBody(await readRequest(req));
    const rawBase = String(body.base_url || '').trim().replace(/\/+$/, '');
    const apiKey = String(body.api_key || '').trim();
    const model = String(body.model || '').trim();
    if (!rawBase) return sendError(res, 400, '请填写 Base URL');
    if (!model) return sendError(res, 400, '请先获取模型列表并选择一个模型');
    let base;
    try {
      base = new URL(rawBase);
    } catch {
      return sendError(res, 400, 'Base URL 不是合法地址');
    }
    if (!/^https?:$/.test(base.protocol)) return sendError(res, 400, 'Base URL 只支持 http/https');
    if (base.protocol === 'http:' && !/^127\.0\.0\.1$|^localhost$/.test(base.hostname)) {
      return sendError(res, 400, '暂只允许转发到本机地址的 http 接口，外部服务请使用 https');
    }
    const prompt = '连接测试，请回复：OK';
    let payload;
    try {
      const response = await fetch(`${base.toString()}/chat/completions`, {        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(apiKey ? { Authorization: `Bearer ${apiKey}` } : {})
        },
        body: JSON.stringify({ model, messages: [{ role: 'user', content: prompt }], max_tokens: MODEL_TEST_LIMIT, stream: false }),
        signal: AbortSignal.timeout(MODEL_TEST_TIMEOUT_MS)
      });
      const text = await response.text();
      if (!response.ok) return sendError(res, 502, upstreamErrorDetail(response.status, text));
      let data;
      try {
        data = JSON.parse(text);
      } catch {
        return sendError(res, 502, '模型服务返回了无法解析的内容');
      }
      const reply = String(data?.choices?.[0]?.message?.content || '').trim();
      return json(res, 200, { ok: true, model, reply });
    } catch (error) {
      const message = String(error.message || '');
      if (error.name === 'TimeoutError' || message.includes('TimeoutError')) return sendError(res, 504, '模型服务响应超时');
      if (message.includes('fetch failed') || message.includes('ECONNREFUSED') || message.includes('ENOTFOUND')) {
        return sendError(res, 502, '无法连接到模型服务，请检查 Base URL 与网络');
      }
      return sendError(res, 502, redactSecrets(message, apiKey));
    }
  }

  // 获取模型列表：POST {base_url, api_key} -> GET {base}/models，返回 {models:[id,...]}
  if (req.method === 'POST' && pathname === '/api/model-list') {
    const body = parseJsonBody(await readRequest(req));
    const rawBase = String(body.base_url || '').trim().replace(/\/+$/, '');
    const apiKey = String(body.api_key || '').trim();
    if (!rawBase) return sendError(res, 400, '请填写 Base URL');
    let base;
    try {
      base = new URL(rawBase);
    } catch {
      return sendError(res, 400, 'Base URL 不是合法地址');
    }
    if (!/^https?:$/.test(base.protocol)) return sendError(res, 400, 'Base URL 只支持 http/https');
    if (base.protocol === 'http:' && !/^127\.0\.0\.1$|^localhost$/.test(base.hostname)) {
      return sendError(res, 400, '暂只允许转发到本机地址的 http 接口，外部服务请使用 https');
    }
    try {
      const response = await fetch(`${base.toString()}/models`, {
        headers: { Accept: 'application/json', ...(apiKey ? { Authorization: `Bearer ${apiKey}` } : {}) },
        signal: AbortSignal.timeout(MODEL_TEST_TIMEOUT_MS)
      });
      const text = await response.text();
      if (!response.ok) return sendError(res, 502, upstreamErrorDetail(response.status, text));
      const data = JSON.parse(text);
      const models = Array.isArray(data?.data)
        ? data.data.map((item) => String(item?.id || '')).filter(Boolean)
        : Array.isArray(data?.models) ? data.models.map((item) => String(typeof item === 'string' ? item : item?.id || '')).filter(Boolean) : [];
      return json(res, 200, { models });
    } catch (error) {
      const message = String(error.message || '');
      if (error.name === 'TimeoutError') return sendError(res, 504, '模型服务响应超时');
      if (message.includes('fetch failed') || message.includes('ECONNREFUSED') || message.includes('ENOTFOUND')) {
        return sendError(res, 502, '无法连接到模型服务，请检查 Base URL 与网络');
      }
      if (message.includes('JSON')) return sendError(res, 502, '模型服务的模型列表不是合法 JSON，请确认这是 OpenAI 兼容接口');
      return sendError(res, 502, redactSecrets(message, apiKey));
    }
  }

  // /api/station/* -> FastAPI 内核（127.0.0.1:8790）；身份在内核由 session cookie 判定。
  if (pathname === '/api/station' || pathname.startsWith('/api/station/')) {
    const session = await sessionOf(req);
    if (!session) return sendError(res, 401, '请先登录后再使用驿站');
    // 页面守卫补充：教师控制台接口只对 teacher 放行（内核同样校验，双保险）
    if (pathname.startsWith('/api/station/run/') && !['/api/station/run/state', '/api/station/run/overview'].includes(pathname)) {
      if (session.role !== 'teacher') return sendError(res, 403, '仅教师账号可以执行该操作');
    }
    const relative = pathname.slice('/api/station'.length) || '/';
    const target = `${KERNEL_BASE}${relative}${url.search}`;
    const headers = { cookie: req.headers.cookie || '', Accept: 'application/json' };
    let requestBody;
    if (req.method === 'GET' || req.method === 'HEAD') {
      requestBody = undefined;
    } else {
      requestBody = await readRequest(req, 1024 * 1024);
      headers['Content-Type'] = req.headers['content-type'] || 'application/json';
    }
    try {
      // 内核真实 LLM 一期 60-80s，SSE 需流式透传：超时放宽到 180s，
      // text/event-stream 直接 pipe（readBody 缓冲会破坏逐字流式）
      const upstream = await fetch(target, { method: req.method, headers, body: requestBody, signal: AbortSignal.timeout(180000) });
      const contentType = upstream.headers.get('content-type') || '';
      if (contentType.includes('text/event-stream') && upstream.body) {
        res.writeHead(upstream.status, { 'Content-Type': 'text/event-stream; charset=utf-8', 'Cache-Control': 'no-cache', Connection: 'keep-alive' });
        const reader = upstream.body.getReader();
        try {
          for (;;) {
            const { done, value } = await reader.read();
            if (done) break;
            res.write(Buffer.from(value));
          }
        } finally {
          reader.releaseLock();
          res.end();
        }
        return;
      }
      const text = await upstream.text();
      let out = text;
      try {
        out = JSON.stringify(JSON.parse(text));
      } catch { /* 非 JSON 透传原文 */ }
      res.writeHead(upstream.status, { 'Content-Type': upstream.headers.get('content-type') || 'application/json; charset=utf-8' });
      res.end(out);
    } catch (error) {
      const message = String(error.message || '');
      if (message.includes('fetch failed') || message.includes('ECONNREFUSED') || message.includes('ENOTFOUND')) {
        return sendError(res, 502, '内核服务暂时不可用（127.0.0.1:8790 未启动），请稍后再试');
      }
      if (error.name === 'TimeoutError') return sendError(res, 504, '内核服务响应超时');
      return sendError(res, 502, `内核服务转发失败：${message}`);
    }
    return;
  }

  return sendError(res, 404, '接口不存在');
}

/* gzip 结果按 ETag 缓存：scene/index.html 1.5MB，压缩一次约 30-50ms CPU，
   每次都压会成为并发瓶颈。文件不变就复用上次的压缩产物。 */
const gzipCache = new Map();   // cacheKey -> Buffer
const GZIP_CACHE_MAX = 40;
/* 缓存键必须同时包含 ETag 与实际字节数。
   只用 ETag 会踩到一个隐蔽的坑：ETag 由「文件大小 + mtime」拼成，
   若某次编辑后大小恰好不变而 mtime 精度又落在同一毫秒，键就不变，
   于是返回上一次的压缩产物，表现为「改了代码但浏览器拿到旧页面」。 */
function gzipCached(etag, data) {
  const key = `${etag}:${data.length}`;
  const hit = gzipCache.get(key);
  if (hit && hit.length) return hit;
  const gz = zlib.gzipSync(data, { level: 6 });
  if (gzipCache.size >= GZIP_CACHE_MAX) {
    const oldest = gzipCache.keys().next().value;
    if (oldest) gzipCache.delete(oldest);
  }
  gzipCache.set(key, gz);
  return gz;
}

// ---- 静态服务（station/ 目录 + 骨架风格 404）----
function load404Page() {
  try {
    return fs.readFileSync(path.join(PUBLIC_DIR, '404.html'), 'utf8');
  } catch {
    return '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>404</title></head><body style="background:#101617;color:#f3f8f9;font-family:monospace;display:grid;place-items:center;height:100vh">404 · 页面不存在</body></html>';
  }
}

async function serveStatic(req, res, url) {
  if (req.method !== 'GET' && req.method !== 'HEAD') {
    res.writeHead(405, { 'Content-Type': 'text/plain; charset=utf-8' });
    return res.end('Method Not Allowed');
  }
  let pathname = url.pathname;
  try {
    pathname = decodeURIComponent(pathname);
  } catch {
    return sendError(res, 400, '路径不合法');
  }
  if (pathname === '/' || pathname === '/index.html') pathname = '/index.html';
  // 路径穿越防护：先把路径段剪掉再拼接（normalize 会把 station 外的 .. 折进前缀），
  // 再用 fs.realpath 兜底校验解析后的真实路径仍在静态根内。
  const segments = pathname.split('/').filter((seg) => seg && seg !== '.' && seg !== '..');
  const file = path.join(PUBLIC_DIR, ...segments);
  let real = file;
  try {
    real = await fsp.realpath(file);
  } catch { /* 不存在的路径交给 404；realpath 失败时保持拼接结果参与前缀校验 */ }
  if (real !== PUBLIC_DIR && !real.startsWith(PUBLIC_DIR + path.sep)) {
    return sendError(res, 403, 'Forbidden');
  }
  try {
    const stat = await fsp.stat(file);
    let target = file;
    if (stat.isDirectory()) {
      target = path.join(file, 'index.html');
      await fsp.access(target); // 目录无 index.html 时落到 404
    }
    const ext = path.extname(target).toLowerCase();
    // mtime 取到亚毫秒（mtimeMs 本身是浮点），避免同一毫秒内的两次写入撞出同一个 ETag
    const etag = `W/"${stat.size.toString(16)}-${Math.floor(stat.mtimeMs * 1000).toString(16)}"`;

    /* 缓存策略：命中 ETag 直接 304，避免 1.5MB 场景文件每次重下（原来统一 no-cache，
       首页刷新、登录往返都会把场景整份重拉一遍，这就是「加载慢且重复加载」的根因）。
       图片/字体/媒体是内容固定的资源给长缓存；HTML 与脚本保持协商缓存，改版即生效。 */
    const isMedia = /^\.(webp|png|jpg|jpeg|gif|ico|woff2?|ttf|otf)$/.test(ext);
    const cacheControl = isMedia ? 'public, max-age=604800'
      : (ext === '.html' ? 'no-store, max-age=0' : 'public, max-age=0, must-revalidate');

    if (req.headers['if-none-match'] === etag) {
      res.writeHead(304, { ETag: etag, 'Cache-Control': cacheControl });
      return res.end();
    }

    const data = await fsp.readFile(target);
    const type = MIME[ext] || 'application/octet-stream';
    const headers = { 'Content-Type': type, ETag: etag, 'Cache-Control': cacheControl, Vary: 'Accept-Encoding' };

    /* 文本资源压缩：scene/index.html 1.5MB 单文件，gzip 后约 300KB。
       纯无损压缩，画质与字节内容完全一致。 */
    const compressible = /text|javascript|json|svg|css/.test(type) && data.length > 1400;
    const ae = String(req.headers['accept-encoding'] || '');
    if (compressible && /\bgzip\b/.test(ae)) {
      const gz = gzipCached(etag, data);
      headers['Content-Encoding'] = 'gzip';
      headers['Content-Length'] = gz.length;
      res.writeHead(200, headers);
      if (req.method === 'HEAD') return res.end();
      return res.end(gz);
    }

    headers['Content-Length'] = data.length;
    res.writeHead(200, headers);
    if (req.method === 'HEAD') return res.end();
    return res.end(data);
  } catch {
    const page = load404Page();
    res.writeHead(404, { 'Content-Type': 'text/html; charset=utf-8', 'Content-Length': Buffer.byteLength(page), 'Cache-Control': 'no-store' });
    return res.end(page);
  }
}

// ---- 入口 ----
const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, `http://${req.headers.host || 'localhost'}`);
  const startedAt = Date.now();
  try {
    if (url.pathname.startsWith('/api/')) {
      await handleApi(req, res, url);
      const line = `${req.method} ${url.pathname} ${res.statusCode} ${Date.now() - startedAt}ms`;
      if (res.statusCode >= 400) console.warn(line); // 日志克制：API 4xx/5xx 才记一行
      return;
    }
    // 页面守卫：/teacher 教师专属（未登录或学生 -> 跳登录/跳学生端）
    // 内核接口另有角色校验，这里只是让页面分流更友好，不作为安全边界。
    if (url.pathname === '/teacher' || url.pathname === '/teacher/' || url.pathname === '/teacher/index.html') {
      const session = await sessionOf(req);
      if (!session) {
        res.writeHead(302, { Location: '/login/?next=' + encodeURIComponent('/teacher/') });
        return res.end();
      }
      if (session.role !== 'teacher' && session.role !== 'admin') {
        res.writeHead(302, { Location: '/play/' });
        return res.end();
      }
      url.pathname = '/teacher/index.html';
    }
    await serveStatic(req, res, url);
  } catch (error) {
    console.error(`${req.method} ${url.pathname} failed:`, error);
    const isBadRequest = /不是合法 JSON|请求体过大/.test(error.message || '');
    if (!res.headersSent) sendError(res, isBadRequest ? 400 : 500, error.message || '服务器内部错误');
  }
});

/* 直接运行（node server.mjs）才监听端口；被 import 时不监听。
   Node 20 没有 import.meta.main，用 argv 比对兼容 20 与 24。 */
const isMain = process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url);

if (isMain) {
  server.listen(PORT, HOST, () => {
    console.log(`快递驿站平台 ui-shell running at http://${HOST}:${PORT} (static: ${PUBLIC_DIR})`);
    console.log(`auth: 内核平台层（SQLite） · kernel upstream: ${KERNEL_BASE}`);
  });
}

export { server };
