// 用 Chrome DevTools Protocol 在真实时间下打开验证页并截图。
//
// 为什么不用 `chrome --screenshot --virtual-time-budget`：
// 虚拟时间会把媒体管线卡住，getUserMedia 拿到轨道但永远不出第一帧，
// 截图里只剩"正在启动摄像头"的遮罩。这里改成真实等待 + CDP 取图。
//
// 用法（在 codex 目录下）：
//   node tools/shot_page.mjs <页面地址> <输出png> <等待毫秒>

import { spawn } from 'node:child_process';
import { writeFileSync, mkdirSync } from 'node:fs';
import { setTimeout as sleep } from 'node:timers/promises';
import { dirname } from 'node:path';

const CHROME = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const PORT = 9333;
const PROFILE = 'D:\\camera\\.cache\\chrome-cdp';
const FAKE_VIDEO = 'D:\\camera\\.cache\\fake_face.y4m';

const url = process.argv[2] || 'http://127.0.0.1:8080/verify/verify_live.html';
const out = process.argv[3] || 'verify_out/live_page.png';
const waitMs = Number(process.argv[4] || 14000);
const injectJs = process.argv[5] || '';
const viewport = process.argv[6] || '';

const chrome = spawn(
  CHROME,
  [
    '--headless=new',
    `--remote-debugging-port=${PORT}`,
    `--user-data-dir=${PROFILE}`,
    '--use-fake-ui-for-media-stream',
    '--use-fake-device-for-media-stream',
    `--use-file-for-fake-video-capture=${FAKE_VIDEO}`,
    '--autoplay-policy=no-user-gesture-required',
    '--disable-background-timer-throttling',
    '--disable-renderer-backgrounding',
    '--disable-backgrounding-occluded-windows',
    // 本地自签 CA，浏览器默认不认，测试时忽略证书错误
    '--ignore-certificate-errors',
    '--allow-running-insecure-content',
    '--window-size=1280,760',
    'about:blank',
  ],
  { stdio: 'ignore' },
);

async function cdpTarget() {
  for (let i = 0; i < 60; i += 1) {
    try {
      const response = await fetch(`http://127.0.0.1:${PORT}/json/list`);
      const list = await response.json();
      const page = list.find((item) => item.type === 'page');
      if (page) return page;
    } catch (error) {
      /* 端口还没起来 */
    }
    await sleep(250);
  }
  throw new Error('CDP 端口未就绪');
}

const target = await cdpTarget();
const socket = new WebSocket(target.webSocketDebuggerUrl);
let seq = 0;
const pending = new Map();

const send = (method, params = {}) =>
  new Promise((resolve, reject) => {
    const id = (seq += 1);
    pending.set(id, { resolve, reject });
    socket.send(JSON.stringify({ id, method, params }));
  });

await new Promise((resolve, reject) => {
  socket.addEventListener('open', resolve, { once: true });
  socket.addEventListener('error', reject, { once: true });
});

socket.addEventListener('message', (event) => {
  const message = JSON.parse(event.data);
  const slot = message.id && pending.get(message.id);
  if (!slot) return;
  pending.delete(message.id);
  if (message.error) slot.reject(new Error(JSON.stringify(message.error)));
  else slot.resolve(message.result);
});

await send('Page.enable');
await send('Runtime.enable');

// 可选：模拟手机视口（例如 390x844），用来检查移动端布局
if (viewport) {
  const [w, h] = viewport.split('x').map(Number);
  await send('Emulation.setDeviceMetricsOverride', {
    width: w,
    height: h,
    deviceScaleFactor: 2,
    mobile: true,
  });
  await send('Emulation.setTouchEmulationEnabled', { enabled: true, maxTouchPoints: 5 });
}

await send('Page.navigate', { url });

// 真实等待：先给页面初始化和建连的时间，再执行可选注入（比如点「实时摄像头」），
// 剩下时间留给摄像头出流和几轮推理往返（每帧约 1.3~1.9 秒）
await sleep(6000);

if (injectJs) {
  const injected = await send('Runtime.evaluate', {
    expression: injectJs,
    returnByValue: true,
    awaitPromise: true,
  });
  const shown = injected.exceptionDetails
    ? `异常: ${injected.exceptionDetails.text}`
    : JSON.stringify(injected.result && injected.result.value);
  console.log('inject ->', shown);
  await sleep(Math.max(2000, waitMs - 6000));
} else {
  await sleep(Math.max(0, waitMs - 6000));
}

const shot = await send('Page.captureScreenshot', { format: 'png' });
mkdirSync(dirname(out), { recursive: true });
writeFileSync(out, Buffer.from(shot.data, 'base64'));

const probe = await send('Runtime.evaluate', {
  expression: `(() => {
    const pick = (id) => {
      const el = document.getElementById(id);
      return el ? (el.textContent || '').trim() : null;
    };
    const logs = Array.from(document.querySelectorAll('#logBox .log-entry'))
      .slice(-8)
      .map((el) => (el.textContent || '').trim());
    return JSON.stringify({
      title: document.title,
      transportStatus: pick('transportStatusText'),
      note: pick('noteText'),
      presetCount: document.querySelectorAll('.preset-btn').length,
      canvasSize: (() => {
        const c = document.getElementById('previewCanvas');
        return c ? [c.width, c.height] : null;
      })(),
      wsUrl: (typeof WsClient !== 'undefined') ? WsClient.url : null,
      wsOpen: (typeof WsClient !== 'undefined' && WsClient.isOpen) ? WsClient.isOpen() : null,
      appliedSeq: (typeof TransportManager !== 'undefined') ? TransportManager.latestApplied : null,
      lastLogs: logs
    }, null, 1);
  })()`,
  returnByValue: true,
});

console.log('screenshot:', out);
console.log(probe.result.value);

chrome.kill();
process.exit(0);
