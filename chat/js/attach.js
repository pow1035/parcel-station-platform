/* attach.js — composer 附件文本提取（test 边界清晰的纯函数层）。
 * 支持：txt/md/csv/json 直接 FileReader 读；pdf 用站点 vendor/pdf.min.mjs（pdf.js）逐页提取文本。
 * 红线约束：单文件文本上限 8000 字符，超出截断并回传提示；不支持的格式抛出可读错误。 */

export const FILE_MAX_CHARS = 8000;

const TEXT_EXT_RE = /\.(txt|md|csv|json)$/i;
const PDF_EXT_RE = /\.pdf$/i;
const SUPPORTED_RE = /\.(txt|md|csv|json|pdf)$/i;

export function isSupportedFile(name) {
  return SUPPORTED_RE.test(name);
}

export function unsupportedError(name) {
  return name + '：仅支持 txt/md/csv/json/pdf';
}

function bytesLabel(n) {
  if (n >= 1024 * 1024) return (n / 1024 / 1024).toFixed(1) + 'MB';
  if (n >= 1024) return (n / 1024).toFixed(1) + 'KB';
  return n + 'B';
}

/** 提取结果：{ name, text, sizeLabel, truncated, warning? } */
export async function extractFile(file) {
  const name = file.name || '未命名文件';
  if (!isSupportedFile(name)) throw new Error(unsupportedError(name));

  let text;
  if (PDF_EXT_RE.test(name)) {
    text = await extractPdfText(file);
  } else if (TEXT_EXT_RE.test(name)) {
    text = await readAsText(file);
  } else {
    throw new Error(unsupportedError(name));
  }

  text = String(text == null ? '' : text).replace(/\r\n/g, '\n').replace(/\u0000/g, '');
  let truncated = false;
  if (text.length > FILE_MAX_CHARS) {
    text = text.slice(0, FILE_MAX_CHARS);
    truncated = true;
  }
  const out = { name, text, sizeLabel: bytesLabel(file.size || 0), truncated };
  if (truncated) out.warning = name + '：文本超出 ' + FILE_MAX_CHARS + ' 字符，已截断';
  if (!text.trim()) out.warning = name + '：未能提取到文本内容';
  return out;
}

/** 批量提取：逐个捕获错误（单文件失败不阻塞其余），返回 { files, errors } */
export async function extractFiles(fileList) {
  const files = [];
  const errors = [];
  for (const file of Array.from(fileList || [])) {
    try {
      files.push(await extractFile(file));
    } catch (err) {
      errors.push(err && err.message ? err.message : String(err));
    }
  }
  return { files, errors };
}

function readAsText(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ''));
    reader.onerror = () => reject(new Error((file.name || '文件') + '：读取失败'));
    reader.readAsText(file);
  });
}

/** pdf.js 逐页提取文本（懒加载 vendor 模块，worker 走站点 vendor 路径）。 */
let pdfjsPromise = null;
function loadPdfjs() {
  if (!pdfjsPromise) {
    pdfjsPromise = import('/vendor/pdf.min.mjs').then((mod) => {
      const lib = mod.default && mod.default.GlobalWorkerOptions ? mod.default : mod;
      const GlobalWorkerOptions = lib.GlobalWorkerOptions || (globalThis.pdfjsLib && globalThis.pdfjsLib.GlobalWorkerOptions);
      if (GlobalWorkerOptions) {
        GlobalWorkerOptions.workerSrc = '/vendor/pdf.worker.min.mjs';
      }
      return lib;
    });
  }
  return pdfjsPromise;
}

async function extractPdfText(file) {
  const lib = await loadPdfjs();
  const data = await file.arrayBuffer();
  const doc = await lib.getDocument({ data }).promise;
  const parts = [];
  const pages = Math.min(doc.numPages, 60); /* 安全上限：超长 PDF 只取前 60 页（8000 字符截断仍会兜底） */
  for (let i = 1; i <= pages; i++) {
    const page = await doc.getPage(i);
    const content = await page.getTextContent();
    parts.push(content.items.map((it) => it.str || '').join(' '));
    if (parts.join('\n').length > FILE_MAX_CHARS) break; /* 已够上限，提前停 */
  }
  await doc.destroy();
  return parts.join('\n\n');
}

/* ————— node 侧可测试的纯函数（浏览器 DOM 不参与） ————— */

/** 附件消息正文包装：正文 + 附件清单段（发送与展示共用同一形态）。 */
export function composeMessageText(body, attachments) {
  const list = (attachments || []).map((a) => '[附件] ' + a.name + ' · ' + (a.sizeLabel || '')).join('\n');
  const content = String(body || '').trim();
  if (!list) return content;
  return (content ? content + '\n\n' : '') + list;
}
