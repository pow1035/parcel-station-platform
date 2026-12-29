#!/usr/bin/env node
// station/tools/cdp.mjs · 轻量 Chrome DevTools 协议驱动（零依赖，Node 24 内置 WebSocket）
// 用法：import { launchChrome, openPage, evalJS, waitJs, shot, closeAll } from '../tools/cdp.mjs'
import { spawn } from "node:child_process";
import { writeFileSync } from "node:fs";

const DEBUG_PORT = process.env.E2E_CDP_PORT || "9224";
const CHROME = process.env.CHROME_PATH || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";

export async function launchChrome() {
  const proc = spawn(CHROME, [
    "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
    `--remote-debugging-port=${DEBUG_PORT}`,
    "--user-data-dir=/tmp/chrome-e2e-profile-" + Date.now(),
    "--window-size=1440,900", "about:blank",
  ], { stdio: "ignore" });
  // 等 DevTools 端口就绪
  for (let i = 0; i < 40; i++) {
    try {
      const r = await fetch(`http://127.0.0.1:${DEBUG_PORT}/json/version`);
      if (r.ok) return proc;
    } catch {}
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error("Chrome DevTools 端口未就绪");
}

export async function openPage(url) {
  const r = await fetch(`http://127.0.0.1:${DEBUG_PORT}/json/new?${encodeURIComponent(url)}`, { method: "PUT" });
  const info = await r.json();
  const ws = new WebSocket(info.webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
  let id = 0;
  const pending = new Map();
  ws.onmessage = (m) => {
    const d = JSON.parse(m.data);
    if (d.id && pending.has(d.id)) { pending.get(d.id)(d); pending.delete(d.id); }
  };
  const send = (method, params = {}) => new Promise((res) => {
    const mid = ++id;
    pending.set(mid, res);
    ws.send(JSON.stringify({ id: mid, method, params }));
  });
  await send("Page.enable");
  await send("Runtime.enable");
  return {
    ws,
    send,
    async goto(target, waitMs = 3000) {
      await send("Page.navigate", { url: target });
      await new Promise((r) => setTimeout(r, waitMs));
    },
    async eval(expression) {
      const d = await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true });
      if (d.result?.exceptionDetails) throw new Error("eval 异常: " + JSON.stringify(d.result.exceptionDetails.exception?.description || d.result.exceptionDetails).slice(0, 300));
      return d.result?.result?.value;
    },
    async shot(file, fullPage = false) {
      if (fullPage) { try { await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 20000, deviceScaleFactor: 1, mobile: false }); await new Promise(r => setTimeout(r, 400)); } catch {} }
      const d = await send("Page.captureScreenshot", { format: "png" });
      writeFileSync(file, Buffer.from(d.result.data, "base64"));
      if (fullPage) { try { await send("Emulation.clearDeviceMetricsOverride"); } catch {} }
      return file;
    },
    async close() { try { ws.close(); } catch {} },
  };
}

export async function waitJs(page, expression, timeoutMs = 10000, intervalMs = 250) {
  const t0 = Date.now();
  for (;;) {
    let v;
    try { v = await page.eval(expression); } catch { v = false; }
    if (v) return v;
    if (Date.now() - t0 > timeoutMs) throw new Error("waitJs 超时: " + expression.slice(0, 120));
    await new Promise((r) => setTimeout(r, intervalMs));
  }
}

export async function closeAll(pages, proc) {
  for (const p of pages) await p.close();
  if (proc) try { proc.kill("SIGKILL"); } catch {}
}
