// station/tools/smtp.mjs · 零依赖 SMTP 客户端（TLS 直连 465，AUTH LOGIN）
// 由 server.mjs 的 sendMailCode 调用：真实发送验证码邮件。
// 用法：import { smtpSendMail } from '../tools/smtp.mjs'
//   await smtpSendMail({ host, port, user, pass, from, to, subject, text })
import tls from "node:tls";

class SmtpError extends Error {}

function readReply(sock, expect) {
  return new Promise((resolve, reject) => {
    let buf = "";
    const onData = (d) => {
      buf += d.toString("utf8");
      const lines = buf.split("\r\n");
      const last = lines[lines.length - 1];
      // 最后一行必须是不带续行符的状态码行（xxx 后跟空格）才表示该多行回复结束
      if (last === "" && lines.length >= 2) {
        const codeLine = lines[lines.length - 2];
        const m = /^(\d{3})([ -])/.exec(codeLine);
        if (m && m[2] === " ") {
          cleanup();
          const code = Number(m[1]);
          if (expect && !expect.includes(code)) {
            reject(new SmtpError("SMTP " + code + ": " + codeLine.slice(4)));
          } else {
            resolve(buf);
          }
        }
      }
    };
    const onErr = (e) => { cleanup(); reject(new SmtpError("连接错误: " + e.message)); };
    const onTimeout = () => { cleanup(); reject(new SmtpError("SMTP 响应超时")); };
    function cleanup() {
      sock.off("data", onData);
      sock.off("error", onErr);
      sock.off("timeout", onTimeout);
    }
    sock.on("data", onData);
    sock.on("error", onErr);
    sock.on("timeout", onTimeout);
    sock.setTimeout(20000);
  });
}

function b64(s) { return Buffer.from(s, "utf8").toString("base64"); }

/** 逐阶段自检：把 SMTP 握手每一步的真实响应回给调用方（用于「邮件通道」诊断）。
 *  不发送任何邮件，只在 AUTH 成功后 QUIT。 */
export async function smtpDiagnose({ host, port = 465, user, pass }) {
  const steps = [];
  const push = (name, ok, detail) => steps.push({ step: name, ok, detail: String(detail || "").slice(0, 200) });
  return await new Promise((resolve) => {
    let done = false;
    const finish = (ok, message) => {
      if (done) return;
      done = true;
      try { sock.destroy(); } catch { /* 已断开 */ }
      resolve({ ok, steps, message });
    };
    const sock = tls.connect({ host, port, servername: host }, async () => {
      try {
        let r = await readReply(sock, null);
        push("连接与问候", /^220/.test(r), r.trim());
        if (!/^220/.test(r)) return finish(false, "服务器没有正常问候");
        sock.write("EHLO station.local\r\n");
        r = await readReply(sock, null);
        push("EHLO", /^250/.test(r), r.trim());
        if (!/^250/.test(r)) return finish(false, "EHLO 被拒绝");
        sock.write("AUTH LOGIN\r\n");
        const a1 = await readReply(sock, null);
        push("请求登录", /^334/.test(a1), a1.trim());
        if (!/^334/.test(a1)) return finish(false, "服务器不接受 AUTH LOGIN");
        sock.write(b64(user) + "\r\n");
        const a2 = await readReply(sock, null);
        push("提交账号", /^334/.test(a2), a2.trim());
        if (!/^334/.test(a2)) return finish(false, "服务器拒绝了账号格式");
        sock.write(b64(pass) + "\r\n");
        const a3 = await readReply(sock, null);
        const ok = /^235/.test(a3);
        push("校验授权码", ok, a3.trim());
        if (!ok) return finish(false, "授权码未通过：" + a3.trim().slice(4, 120));
        sock.write("QUIT\r\n");
        finish(true, "SMTP 连通，授权码有效");
      } catch (e) {
        push("异常", false, e.message);
        finish(false, "握手异常：" + e.message);
      }
    });
    sock.on("error", (e) => { push("TLS 连接", false, e.message); finish(false, "TLS 连接失败：" + e.message); });
    sock.setTimeout(20000, () => { push("超时", false, "20 秒无响应"); finish(false, "SMTP 响应超时"); });
  });
}

export async function smtpSendMail({ host, port = 465, user, pass, from, from_name = "", to, subject, text }) {
  if (!host || !user || !pass || !from || !to) {
    throw new SmtpError("SMTP 配置不完整（host/user/pass/from/to）");
  }
  return await new Promise((resolve, reject) => {
    const sock = tls.connect({ host, port, servername: host }, async () => {
      try {
        await readReply(sock, [220]);
        sock.write("EHLO station.local\r\n");
        await readReply(sock, [250]);
        sock.write("AUTH LOGIN\r\n");
        await readReply(sock, [334]);
        sock.write(b64(user) + "\r\n");
        await readReply(sock, [334]);
        sock.write(b64(pass) + "\r\n");
        await readReply(sock, [235]);
        sock.write(`MAIL FROM:<${from}>\r\n`);
        await readReply(sock, [250]);
        sock.write(`RCPT TO:<${to}>\r\n`);
        await readReply(sock, [250, 251]);
        sock.write("DATA\r\n");
        await readReply(sock, [354]);
        const senderName = String(from_name || "").trim();
        const fromHeader = senderName
          ? `=?UTF-8?B?${b64(senderName)}?= <${from}>`
          : `<${from}>`;
        const headers =
          `From: ${fromHeader}\r\n` +
          `To: <${to}>\r\n` +
          `Subject: =?UTF-8?B?${b64(subject)}?=\r\n` +
          `MIME-Version: 1.0\r\n` +
          `Content-Type: text/plain; charset=UTF-8\r\n` +
          `Content-Transfer-Encoding: base64\r\n\r\n`;
        const body = b64(text).replace(/(.{76})/g, "$1\r\n");
        sock.write(headers + body + "\r\n.\r\n");
        await readReply(sock, [250]);
        sock.write("QUIT\r\n");
        sock.end();
        resolve({ ok: true });
      } catch (e) {
        try { sock.destroy(); } catch {}
        reject(e);
      }
    });
    sock.on("error", (e) => reject(new SmtpError("TLS 连接失败: " + e.message)));
  });
}
