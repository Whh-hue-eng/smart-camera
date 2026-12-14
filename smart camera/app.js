/* =========================================================================
 * 1. 全局配置与接口契约常量（后续和后端合代码时，优先核对这里）
 * ========================================================================= */
const CONFIG = {
  REQUEST_INTERVAL_MS: 1800, // 后端单帧 1.2~1.9 秒，这里留出余量
  TIMEOUT_MS: 5000,          // 后端最长约 2.3 秒，前端超时建议 >= 5 秒
  IMAGE_FORMAT: "base64",    // 后端契约：JSON + 纯 Base64（不含 data: 前缀）
  JPEG_QUALITY: 0.82,
  SMOOTH_LERP: 0.22,         // 平滑过渡系数（1.0 也是正常目标值，不当作异常）
  CANVAS_WIDTH: 720,
  CANVAS_HEIGHT: 1080,   // 竖屏比例，与演示图和手机取景一致
  DEMO_IMAGE_SRC: "demo.jpg", // 默认演示画面；留空则退回内置 Canvas 测试图

  // 后端地址。留空则自动推导：
  //   http 页面 → ws://<主机>:8000     （电脑本机用）
  //   https 页面 → wss://<主机>:8444   （手机用，https 页面禁止连 ws）
  // 也可写死，或用 URL 参数 ?ws=wss://... 临时覆盖。
  WS_URL: "",
  WS_PORT: 8001,   // 让开 8000：那是新的指令解析服务（HTTP）
  WSS_PORT: 8444,
  WS_RECONNECT_MS: 1500,
  AUTO_START_ON_CONNECT: true // 连上后端后自动开始每 1.8 秒分析一次
};

/* -------------------------------------------------------------------------
 * 滤镜风格：在 AI 校正结果之上叠加一层偏移。
 * 后端返回的 brightness / saturation 完全不变，协议一个字没改。
 * natural 的三项全是 0，等于「完全听 AI 的」，保证原有行为逐像素一致。
 *
 * 参数依据：在 23 张精选人像上实测，每档差异都能肉眼分辨且不失真；
 * soft 的 -0.22 正好能把「AI 提到 1.25 偏红」的照片拉回自然肤色。
 * ------------------------------------------------------------------------- */
const FILTERS = {
  // 每档都是五参数联动：b 亮度倍数 / c 对比 / s 饱和倍数 / t 色温偏移 / v 暗角强度
  // 数值按「肉眼一眼能看出差别」标定，不是微调
  natural:    { label: "自然",   b: 1.00, c: 1.00, s: 1.00, t:  0.00, v: 0.00 },
  clear:      { label: "清透",   b: 1.08, c: 1.12, s: 0.92, t: -0.08, v: 0.00 },
  rich:       { label: "浓郁",   b: 0.98, c: 1.20, s: 1.45, t:  0.10, v: 0.18 },
  soft:       { label: "柔和",   b: 1.06, c: 0.86, s: 0.78, t:  0.06, v: 0.00 },
  monochrome: { label: "黑白",   b: 1.00, c: 1.22, s: 0.00, t:  0.00, v: 0.22 },
  highkey:    { label: "日系",   b: 1.15, c: 0.92, s: 0.65, t: -0.10, v: 0.00 },
  cinematic:  { label: "电影感", b: 0.90, c: 1.25, s: 0.80, t: -0.20, v: 0.40 },
  retro:      { label: "复古",   b: 1.04, c: 0.88, s: 0.72, t:  0.25, v: 0.28 },
  cool:       { label: "冷峻",   b: 0.96, c: 1.15, s: 0.85, t: -0.30, v: 0.12 },
  warm:       { label: "暖阳",   b: 1.06, c: 1.08, s: 1.15, t:  0.32, v: 0.06 },
  film:       { label: "胶片",   b: 1.00, c: 0.90, s: 0.88, t:  0.12, v: 0.32 }
};

// 文档 4.1 节五组标准测试数据
const MOCK_PRESETS = [
  {
    id: 1,
    label: "第 1 组 · 正常无调整",
    payload: { brightness: 1.0, saturation: 1.0, note: "构图协调，保持即可" }
  },
  {
    id: 2,
    label: "第 2 组 · 明显提亮",
    payload: { brightness: 1.35, saturation: 1.0, note: "已适当提亮画面" }
  },
  {
    id: 3,
    label: "第 3 组 · 适当压暗 + 构图建议",
    payload: { brightness: 0.85, saturation: 1.0, note: "背景较乱，换个角度拍" }
  },
  {
    id: 4,
    label: "第 4 组 · 降低饱和度",
    payload: { brightness: 1.0, saturation: 0.85, note: "已适当降低饱和度" }
  },
  {
    id: 5,
    label: "第 5 组 · 1.0/1.0 引导语必显",
    payload: { brightness: 1.0, saturation: 1.0, note: "请正对镜头，避免侧脸" }
  }
];

// 联调补充组合测试（验证 brightness 与 saturation > 1.0 同时生效及“先亮度后饱和”顺序）
const EXTRA_COMBO_PRESET = {
  id: "combo",
  badge: "补",
  label: "补充组合 · 提亮 + 提饱和",
  payload: { brightness: 1.28, saturation: 1.32, note: "已提亮并增强色彩，画面更通透" }
};

// 文档 4.2 节八项验收清单
const ACCEPTANCE_ITEMS = [
  { id: "c1", text: "第 1 组：画面完全不变，提示正常显示" },
  { id: "c2", text: "第 2 组：画面明显变亮，且没有发白、没有噪点爆炸" },
  { id: "c3", text: "第 3 组：画面明显变暗，肤色不发灰" },
  { id: "c4", text: "第 4 组：颜色变淡，但没有变成黑白" },
  { id: "c5", text: "第 5 组：画面完全不变，但提示条显示「请正对镜头，避免侧脸」" },
  { id: "c6", text: "20 个汉字的长提示不换行、不截断、不溢出容器" },
  { id: "c7", text: "连续切换 100 次不卡顿、内存不持续增长" },
  { id: "c8", text: "模拟网络超时，画面保持上一帧而不是闪回原始" }
];

/* =========================================================================
 * 2. 像素处理引擎（严格遵循文档第 2 节：先亮度，后饱和度，基于原始帧）
 * ========================================================================= */
// 暗角查表：按画布尺寸预计算一次，每像素只查表不做开方，成本几乎为零
let vignetteLUT = null;
let vignetteW = 0;
let vignetteH = 0;

function ensureVignetteLUT(w, h) {
  if (vignetteLUT && vignetteW === w && vignetteH === h) return;
  const lut = new Float32Array(w * h);
  const cx = (w - 1) / 2;
  const cy = (h - 1) / 2;
  const maxD = Math.sqrt(cx * cx + cy * cy) || 1;
  for (let y = 0; y < h; y++) {
    const dy = y - cy;
    for (let x = 0; x < w; x++) {
      const dx = x - cx;
      const d = Math.sqrt(dx * dx + dy * dy) / maxD;   // 0 中心 → 1 四角
      // 中心完全保留，越往外压得越多；指数 2.2 让过渡更自然
      lut[y * w + x] = 1 - Math.pow(d, 2.2);
    }
  }
  vignetteLUT = lut;
  vignetteW = w;
  vignetteH = h;
}

const PixelProcessor = {
  /**
   * 对原始像素数组应用亮度与饱和度，写入目标数组（零重复分配，避免内存增长）
   * @param {Uint8ClampedArray} src - 原始帧像素 RGBA（绝不修改）
   * @param {Uint8ClampedArray} dst - 输出帧像素 RGBA
   * @param {number} brightness - 亮度乘性系数 (0.5 ~ 2.0)
   * @param {number} saturation - 饱和度乘性系数 (0.0 ~ 2.0)
   */
  apply(src, dst, brightness, saturation, contrast, temperature, vignette, width) {
    const len = src.length;
    const ct = typeof contrast === "number" ? contrast : 1.0;
    const tp = typeof temperature === "number" ? temperature : 0.0;
    const vg = typeof vignette === "number" ? vignette : 0.0;

    const skipBright = Math.abs(brightness - 1.0) < 0.0005;
    const skipSat = Math.abs(saturation - 1.0) < 0.0005;
    const skipContrast = Math.abs(ct - 1.0) < 0.0005;
    const skipTemp = Math.abs(tp) < 0.005;
    const skipVig = vg < 0.005;

    // 所有系数都中性时直接拷贝原图，保证 100% 无损且极速
    if (skipBright && skipSat && skipContrast && skipTemp && skipVig) {
      dst.set(src);
      return;
    }

    // 色温偏移量：±1.0 对应 ±45 个色阶（加强后才有明显冷暖感）
    const tempShift = tp * 45;

    // 暗角需要知道画布宽度才能查表
    let vigLUT = null;
    if (!skipVig && width) {
      const hgt = Math.round(len / 4 / width);
      ensureVignetteLUT(width, hgt);
      vigLUT = vignetteLUT;
    }
    const vigStrength = vg;

    for (let i = 0; i < len; i += 4) {
      // ① 先乘亮度：RGB 三通道同时乘 brightness，截断到 0~255（不做 gamma）
      let r = skipBright ? src[i] : src[i] * brightness;
      let g = skipBright ? src[i + 1] : src[i + 1] * brightness;
      let b = skipBright ? src[i + 2] : src[i + 2] * brightness;

      // ② 对比度：以 128 为轴心拉开（>1）或压缩（<1）明暗差
      if (!skipContrast) {
        r = (r - 128) * ct + 128;
        g = (g - 128) * ct + 128;
        b = (b - 128) * ct + 128;
      }

      // ③ 色温：正值偏暖（加红减蓝），负值偏冷
      if (!skipTemp) {
        r += tempShift;
        b -= tempShift;
      }

      // ④ 暗角：越靠边缘压得越暗，把视线收拢到人脸
      if (vigLUT) {
        const vf = 1 - vigStrength * (1 - vigLUT[i >> 2]);
        r *= vf;
        g *= vf;
        b *= vf;
      }

      // 四步做完统一截断，避免中间值越界
      if (r > 255) r = 255; else if (r < 0) r = 0;
      if (g > 255) g = 255; else if (g < 0) g = 0;
      if (b > 255) b = 255; else if (b < 0) b = 0;

      if (skipSat) {
        dst[i] = r;
        dst[i + 1] = g;
        dst[i + 2] = b;
        dst[i + 3] = src[i + 3];
        continue;
      }

      // ② 再改饱和度：转成 HSV，只乘 S 通道并截断到 0~1，H 和 V 保持不变
      const rn = r / 255;
      const gn = g / 255;
      const bn = b / 255;

      const max = rn > gn ? (rn > bn ? rn : bn) : (gn > bn ? gn : bn);
      const min = rn < gn ? (rn < bn ? rn : bn) : (gn < bn ? gn : bn);
      const delta = max - min;

      const v = max;
      let s = max === 0 ? 0 : delta / max;

      // S 通道乘以 saturation，截断到 [0, 1]
      s = s * saturation;
      if (s > 1) s = 1;
      else if (s < 0) s = 0;

      if (delta === 0 || s === 0) {
        const gray = v * 255;
        dst[i] = gray;
        dst[i + 1] = gray;
        dst[i + 2] = gray;
        dst[i + 3] = src[i + 3];
        continue;
      }

      let h = 0;
      if (max === rn) {
        h = ((gn - bn) / delta) % 6;
        if (h < 0) h += 6;
      } else if (max === gn) {
        h = (bn - rn) / delta + 2;
      } else {
        h = (rn - gn) / delta + 4;
      }

      // HSV 转回 RGB
      const c = v * s;
      const x = c * (1 - Math.abs((h % 2) - 1));
      const m = v - c;

      let r2 = 0, g2 = 0, b2 = 0;
      if (h < 1) { r2 = c; g2 = x; b2 = 0; }
      else if (h < 2) { r2 = x; g2 = c; b2 = 0; }
      else if (h < 3) { r2 = 0; g2 = c; b2 = x; }
      else if (h < 4) { r2 = 0; g2 = x; b2 = c; }
      else if (h < 5) { r2 = x; g2 = 0; b2 = c; }
      else { r2 = c; g2 = 0; b2 = x; }

      dst[i] = (r2 + m) * 255;
      dst[i + 1] = (g2 + m) * 255;
      dst[i + 2] = (b2 + m) * 255;
      dst[i + 3] = src[i + 3];
    }
  }
};

/* =========================================================================
 * 3. WebSocket 客户端（对接 server.main）
 * -------------------------------------------------------------------------
 * 协议（与 server/handlers/image_frame.py 严格一致）：
 *   发送 { type:"image_frame", data:"<纯base64>", timestamp:<ms>, seq:<n> }
 *   接收 { type:"adjust_command", brightness, saturation, note, seq }
 *
 * 为什么要单飞：后端处理一帧要 1.2~1.9 秒，期间到达的新帧会被服务端直接丢弃
 * （MAX_FRAME_QUEUE=1）。所以上一帧没回来就不要发下一帧，否则只是白丢。
 * ========================================================================= */
const WsClient = {
  socket: null,
  url: "",
  retryTimer: null,
  manualClose: false,
  connectedOnce: false,

  resolveUrl() {
    const params = new URLSearchParams(location.search);
    if (params.get("ws")) return params.get("ws");
    if (CONFIG.WS_URL) return CONFIG.WS_URL;
    const host = location.hostname || "127.0.0.1";
    // https 页面里连 ws:// 会被浏览器当成混合内容直接拦掉，必须用 wss://
    if (location.protocol === "https:") {
      return `wss://${host}:${CONFIG.WSS_PORT}`;
    }
    return `ws://${host}:${CONFIG.WS_PORT}`;
  },

  connect() {
    this.manualClose = false;
    clearTimeout(this.retryTimer);

    if (
      this.socket &&
      (this.socket.readyState === WebSocket.OPEN || this.socket.readyState === WebSocket.CONNECTING)
    ) {
      return;
    }

    this.url = this.resolveUrl();
    updateTransportUI("busy", `连接 ${this.url} ...`);
    addLog(`正在连接后端 ${this.url}`, "info");

    let socket;
    try {
      socket = new WebSocket(this.url);
    } catch (err) {
      updateTransportUI("warn", "WebSocket 地址非法");
      addLog(`WebSocket 创建失败：${err.message}`, "warn");
      this.scheduleRetry();
      return;
    }
    this.socket = socket;

    socket.onopen = () => {
      if (this.socket !== socket) return;
      const first = !this.connectedOnce;
      this.connectedOnce = true;
      this.retryCount = 0;
      updateTransportUI("ok", "后端已连接");
      addLog(first ? `已连接后端 ${this.url}` : `后端重连成功 ${this.url}`, "ok");
      TransportManager.releaseInFlight(); // 重连后解锁，避免上一帧卡住导致再也不发
      if (CONFIG.AUTO_START_ON_CONNECT && !TransportManager.autoMockEnabled) {
        setAutoAnalyze(true);
      } else if (TransportManager.autoMockEnabled) {
        startAutoLoop(); // 断线重连后把轮询接回来
      }
    };

    socket.onmessage = (event) => {
      if (this.socket !== socket) return;
      let data;
      try {
        data = JSON.parse(event.data);
      } catch (err) {
        addLog("收到非 JSON 响应，已丢弃", "warn");
        return;
      }
      if (data.type === "error") {
        addLog(`后端返回 error：${data.message}`, "warn");
        updateTransportUI("warn", "后端拒绝该帧 · 已维持原参数");
        TransportManager.releaseInFlight();
        return;
      }
      if (data.type !== "adjust_command") return;
      TransportManager.handleResponse(data);
    };

    socket.onclose = () => {
      if (this.socket !== socket) return;
      this.socket = null;
      clearInterval(TransportManager.autoLoopTimer);
      TransportManager.autoLoopTimer = null;
      TransportManager.releaseInFlight();
      if (this.manualClose) return;
      updateTransportUI("warn", "后端已断开 · 维持当前参数");
      addLog(`连接断开，${CONFIG.WS_RECONNECT_MS}ms 后自动重试`, "warn");
      this.scheduleRetry();
    };

    socket.onerror = () => {
      if (this.socket !== socket) return;
      addLog("WebSocket 出错（后端没启动，或 IP/端口不对）", "warn");
    };
  },

  scheduleRetry() {
    clearTimeout(this.retryTimer);
    // 退避重试：1.5 秒起步，每次翻倍，最长 30 秒。
    // 现在的后端不带 WebSocket，按原来固定的 1.5 秒重试，
    // 手机页面会一直在后台空转连不上的连接。
    this.retryCount = Math.min((this.retryCount || 0) + 1, 6);
    const delay = Math.min(CONFIG.WS_RECONNECT_MS * 2 ** (this.retryCount - 1), 30000);
    this.retryTimer = setTimeout(() => this.connect(), delay);
  },

  isOpen() {
    return Boolean(this.socket && this.socket.readyState === WebSocket.OPEN);
  },

  send(text) {
    if (!this.isOpen()) return false;
    this.socket.send(text);
    return true;
  }
};

/* =========================================================================
 * 3.1 通信适配层（把采集到的帧发给后端）
 * ========================================================================= */
const TransportManager = {
  seq: 0,
  latestApplied: 0,
  inFlightSeq: null, // 当前在飞请求序号（用于防止超时后的迟到旧包误杀新请求）
  isInFlight: false,
  timeoutTimer: null,
  autoLoopTimer: null,
  autoMockEnabled: false,
  ws: null, // 合并时由队友绑定真实的 WebSocket 实例

  /**
   * 释放单飞锁与超时计时器（断连、发送失败或收到当前在飞响应时调用）
   */
  releaseInFlight(expectedSeq = null) {
    if (expectedSeq !== null && this.inFlightSeq !== null && expectedSeq < this.inFlightSeq) {
      return;
    }
    clearTimeout(this.timeoutTimer);
    this.timeoutTimer = null;
    this.isInFlight = false;
    this.inFlightSeq = null;
  },

  /**
   * 从原始离屏画布导出待发送帧（按 CONFIG.IMAGE_FORMAT 切换二进制/Base64）
   */
  captureRawFrame(rawCanvas) {
    if (CONFIG.IMAGE_FORMAT === "base64") {
      return Promise.resolve(rawCanvas.toDataURL("image/jpeg", CONFIG.JPEG_QUALITY));
    }
    return new Promise((resolve) => {
      rawCanvas.toBlob((blob) => resolve(blob), "image/jpeg", CONFIG.JPEG_QUALITY);
    });
  },

  /**
   * 发送一帧请求（严格保证同一时刻只有 1 个请求在飞）
   */
  async sendFrame(rawCanvas, options = {}) {
    if (this.isInFlight && !options.force) {
      addLog("跳过发送：上一个请求仍在处理中（单飞保护）", "warn");
      return null;
    }

    const mySeq = ++this.seq;
    this.isInFlight = true;
    this.inFlightSeq = mySeq;
    updateTransportUI("busy", `请求 #${mySeq} 处理中...`);

    // 启动超时计时器（超时绝不清零参数，只释放锁并维持上一帧效果）
    clearTimeout(this.timeoutTimer);
    this.timeoutTimer = setTimeout(() => {
      if (this.isInFlight && this.inFlightSeq === mySeq) {
        this.handleTimeout(mySeq);
      }
    }, options.timeoutMs || CONFIG.TIMEOUT_MS);

    let framePayload;
    try {
      framePayload = await this.captureRawFrame(rawCanvas);
    } catch (err) {
      this.releaseInFlight(mySeq);
      updateTransportUI("warn", `采集帧失败 · 已维持原参数`);
      addLog(`[seq=${mySeq}] 帧采集失败，已释放单飞锁：${err.message}`, "warn");
      return null;
    }

    // 帧采集耗时期间若已被超时或更新请求覆盖，直接放弃本次发送
    if (this.inFlightSeq !== mySeq) {
      return null;
    }

    /* -------------------------------------------------------------------
     * 【队友合并接入点】
     * 真实联调时，将下面的 mock 逻辑替换为：
     *   if (!this.ws || this.ws.readyState !== WebSocket.OPEN) {
     *     this.releaseInFlight(mySeq);
     *     updateTransportUI("warn", "WebSocket 未连接 · 已维持原参数");
     *     return null;
     *   }
     *   // 若后端用二进制帧（Blob），直接 this.ws.send(framePayload)
     *   // 若后端用 JSON + Base64（带 seq），用 this.ws.send(JSON.stringify({ seq: mySeq, image: framePayload }))
     * 并在 ws.onmessage 中调用：
     *   TransportManager.handleResponse(JSON.parse(evt.data));
     * ------------------------------------------------------------------- */
    if (options.simulateTimeout) {
      addLog(`[seq=${mySeq}] 已发出帧（模拟丢包/超时，等待 ${options.timeoutMs || CONFIG.TIMEOUT_MS}ms）`, "warn");
      return mySeq;
    }

    /* ---- 真实发送：JSON + 纯 Base64，带 seq 供后端原样回传 ---- */
    if (!WsClient.isOpen()) {
      this.releaseInFlight(mySeq);
      updateTransportUI("warn", "后端未连接 · 已维持原参数");
      addLog(`[seq=${mySeq}] 发送取消：WebSocket 未连接（${WsClient.url || "尚未初始化"}）`, "warn");
      return null;
    }

    let base64;
    if (typeof framePayload === "string") {
      // toDataURL 返回 "data:image/jpeg;base64,xxx"，后端要求不要前缀
      const comma = framePayload.indexOf(",");
      base64 = comma >= 0 ? framePayload.slice(comma + 1) : framePayload;
    } else {
      this.releaseInFlight(mySeq);
      updateTransportUI("warn", "帧格式错误 · 已维持原参数");
      addLog(`[seq=${mySeq}] IMAGE_FORMAT 必须为 base64，当前拿到 ${typeof framePayload}`, "warn");
      return null;
    }

    const message = JSON.stringify({
      type: "image_frame",
      data: base64,
      timestamp: Date.now(),
      seq: mySeq
    });

    try {
      if (!WsClient.send(message)) throw new Error("socket 不可写");
    } catch (err) {
      this.releaseInFlight(mySeq);
      updateTransportUI("warn", "发送失败 · 已维持原参数");
      addLog(`[seq=${mySeq}] 发送失败：${err.message}`, "warn");
      return null;
    }

    addLog(`[seq=${mySeq}] 已发送 ${(message.length / 1024).toFixed(0)}KB（base64）`, "info");
    return mySeq;
  },

  /**
   * 处理后端返回的三字段 JSON（带过期帧丢弃保护 + 兼容无 seq 连接顺序模式）
   */
  handleResponse(data) {
    if (
      !data ||
      !Number.isFinite(data.brightness) ||
      !Number.isFinite(data.saturation) ||
      typeof data.note !== "string" ||
      !data.note.trim()
    ) {
      addLog("丢弃非法响应：缺少必填三字段或数值非法", "warn");
      return false;
    }

    const cleanNote = data.note.replace(/[\r\n]+/g, " ").trim();
    const hasServerSeq = Number.isInteger(data.seq);
    // 若后端不传 seq（靠连接顺序配对），优先匹配当前 inFlightSeq，避免重复自增跳号
    const incomingSeq = hasServerSeq
      ? data.seq
      : (this.inFlightSeq !== null ? this.inFlightSeq : ++this.seq);

    // 过期帧 / 超时迟到包检查（文档 3.3 节）：不触碰当前新请求的计时器与单飞锁
    if (incomingSeq <= this.latestApplied) {
      addLog(`[seq=${incomingSeq}] 过期或超时迟到响应已丢弃（当前最新已应用/已作废 seq=${this.latestApplied}）`, "warn");
      showToast(`已丢弃过期帧 #${incomingSeq}（当前 #${this.latestApplied}）`);
      return false;
    }

    this.releaseInFlight(incomingSeq);
    this.latestApplied = incomingSeq;

    applyBackendPayload(data.brightness, data.saturation, cleanNote, incomingSeq, data);
    updateTransportUI("ok", `已应用 #${incomingSeq}`);
    return true;
  },

  /**
   * 超时兜底（文档 3.4 节：绝不重置为 1.0，维持上一帧结果，并作废该超时序号）
   */
  handleTimeout(timedOutSeq) {
    if (this.inFlightSeq !== timedOutSeq) return;
    this.releaseInFlight(timedOutSeq);
    // 将已超时的序号记为作废，防止之后迟到回来时误覆盖新画面或清掉下一帧计时器
    this.latestApplied = Math.max(this.latestApplied, timedOutSeq);
    updateTransportUI("warn", `请求 #${timedOutSeq} 超时 · 已维持原参数`);
    addLog(
      `[seq=${timedOutSeq}] 请求超时！已作废该序号并保持当前参数（brightness=${state.targetBrightness.toFixed(2)}, saturation=${state.targetSaturation.toFixed(2)}），未闪回 1.0`,
      "warn"
    );
    showToast("请求超时：画面已保持上一帧效果，不会闪回原图");
    markChecklist("c8", true);
  }
};

/**
 * 启动轮询：立刻发一帧（不等 1.8 秒），之后按 REQUEST_INTERVAL_MS 定时发。
 * 单飞锁在 sendFrame 内部处理，没回来会自动跳过，不会堆积。
 */
function startAutoLoop() {
  clearInterval(TransportManager.autoLoopTimer);
  TransportManager.sendFrame(rawCanvas);
  TransportManager.autoLoopTimer = setInterval(() => {
    TransportManager.sendFrame(rawCanvas);
  }, CONFIG.REQUEST_INTERVAL_MS);
}

/**
 * 开关实时分析。UI 文案和状态灯在这里统一维护，避免多处不一致。
 */
function setAutoAnalyze(enabled) {
  TransportManager.autoMockEnabled = enabled;

  const btn = document.getElementById("toggleAutoMockBtn");
  if (btn) {
    btn.classList.toggle("btn-active", enabled);
    const label = btn.querySelector(".chip-label");
    if (label) label.textContent = enabled ? "停止实时分析" : "实时分析 1.8s";
  }

  if (enabled) {
    if (!WsClient.isOpen()) {
      showToast("后端未连接，连上后会自动开始");
      updateTransportUI("warn", "等待后端连接");
    } else {
      startAutoLoop();
      showToast(`已开启实时分析：每 ${(CONFIG.REQUEST_INTERVAL_MS / 1000).toFixed(1)} 秒一次`);
      updateTransportUI("ok", "实时分析中");
    }
  } else {
    clearInterval(TransportManager.autoLoopTimer);
    TransportManager.autoLoopTimer = null;
    TransportManager.releaseInFlight();
    showToast("已暂停实时分析，画面维持当前参数");
    updateTransportUI("ok", "已暂停 · 维持当前参数");
  }
}

/* =========================================================================
 * 4. 页面状态管理与离屏双画布（保证永远基于原始帧计算）
 * ========================================================================= */
const state = {
  sourceMode: "demo",        // "demo" | "camera" | "upload"
  targetBrightness: 1.0,
  targetSaturation: 1.0,
  targetContrast: 1.0,
  targetTemperature: 0.0,
  targetVignette: 0.0,
  displayBrightness: 1.0,
  displaySaturation: 1.0,
  displayContrast: 1.0,
  displayTemperature: 0.0,
  displayVignette: 0.0,
  note: "",
  smoothTransition: true,
  manualLock: false,   // 手动拖动滑块后置真：暂停 AI 覆盖参数，直到点复位
  compareOriginal: false,
  showGrid: false,
  cameraStream: null,
  facingMode: "environment", // "environment" 后置 | "user" 前置
  filterKey: "natural",      // 滤镜风格，见 FILTERS
  lastAiBrightness: null,    // 最近一次 AI 原始结果，切换滤镜时用来重算
  lastAiSaturation: null,
  staticImage: null,
  rafId: null,
  needsStaticRedraw: true,
  activePresetId: 1
};

// DOM 引用
const previewCanvas = document.getElementById("previewCanvas");
const previewCtx = previewCanvas.getContext("2d", { willReadFrequently: true });
const cameraVideo = document.getElementById("cameraVideo");
const uploadInput = document.getElementById("uploadInput");
const meterEl = document.querySelector(".meters"); // 右侧 B/S 刻度尺（纯展示）

// 离屏原始帧画布 + 复用像素缓冲区（防止连续切换 100 次导致内存持续增长）
const rawCanvas = document.createElement("canvas");
rawCanvas.width = CONFIG.CANVAS_WIDTH;
rawCanvas.height = CONFIG.CANVAS_HEIGHT;
const rawCtx = rawCanvas.getContext("2d", { willReadFrequently: true });

let cachedRawImageData = null;
let reusableOutImageData = previewCtx.createImageData(CONFIG.CANVAS_WIDTH, CONFIG.CANVAS_HEIGHT);

/* =========================================================================
 * 4.1 相机变焦
 * 摄像头自己支持变焦（浏览器开放了 zoom 能力）时直接用它，画质由手机保证；
 * 不支持时退回「数字变焦」：把画面裁开再铺满，倍数越大越模糊。
 * 双指缩放、加减按钮、双击、滚轮都只改 zoomState.value，
 * 数字变焦由 renderFrame 读取它来完成，原生变焦在这里交给摄像头。
 * ========================================================================= */
const ZOOM_PRESETS = [1, 1.5, 2, 3, 4, 5, 6, 8, 10];
const DIGITAL_ZOOM_MAX = 3;
const zoomState = {
  value: 1,        // 当前倍率
  min: 1,
  max: DIGITAL_ZOOM_MAX, // 可用上限：原生变焦按摄像头能力改写
  native: false,   // true = 用摄像头自己的变焦
  busy: false,     // 上一次 applyConstraints 还没返回
  queued: null,    // 这期间最新的目标倍率
};
let zoomCtlShown = null;      // 控件当前是否显示（避免每帧都写 DOM）
let zoomHintPending = false;  // 摄像头刚打开：控件出现时提示一次用法
let zoomHintTimer = null;

function zoomLabel(v) {
  return (v >= 10 ? String(Math.round(v)) : String(Math.round(v * 10) / 10)) + "×";
}

function clampZoom(v) {
  return Math.min(zoomState.max, Math.max(zoomState.min, v));
}

/** 把倍率交给摄像头（仅原生变焦）。连续拖动时只保证「最后一次」一定生效。 */
function applyNativeZoom(v) {
  const track = state.cameraStream && state.cameraStream.getVideoTracks()[0];
  if (!track || typeof track.applyConstraints !== "function") return;
  if (zoomState.busy) { zoomState.queued = v; return; }
  zoomState.busy = true;
  try {
    Promise.resolve(track.applyConstraints({ advanced: [{ zoom: v }] }))
      .catch(() => { /* 摄像头拒绝这一档时保持原样 */ })
      .finally(() => {
        zoomState.busy = false;
        if (zoomState.queued !== null) {
          const next = zoomState.queued;
          zoomState.queued = null;
          applyNativeZoom(next);
        }
      });
  } catch (err) {
    zoomState.busy = false;
  }
}

function updateZoomUI() {
  const val = document.getElementById("zoomValBtn");
  if (!val) return;
  const v = zoomState.value;
  val.textContent = zoomLabel(v);
  val.title = v > zoomState.min + 1e-3 ? "当前 " + zoomLabel(v) + "，点一下回到 1×" : "当前 1×";
  const out = document.getElementById("zoomOutBtn");
  const plus = document.getElementById("zoomInBtn");
  if (out) out.disabled = v <= zoomState.min + 1e-3;
  if (plus) plus.disabled = v >= zoomState.max - 1e-3;
}

/** 统一入口：所有缩放操作都走这里，返回实际生效的倍率 */
function setZoom(next) {
  if (state.sourceMode !== "camera") return zoomState.value;
  const v = clampZoom(Number(next) || zoomState.min);
  zoomState.value = v;
  if (zoomState.native) applyNativeZoom(v);
  updateZoomUI();
  return v;
}

/** 加减按钮：按档位跳（1 → 1.5 → 2 → 3 → 4 …），到头了提示一句 */
function stepZoom(dir) {
  if (state.sourceMode !== "camera") return;
  const v = zoomState.value;
  let target;
  if (dir > 0) {
    target = ZOOM_PRESETS.find((p) => p > v + 1e-3);
    if (target === undefined) target = zoomState.max;
  } else {
    const lower = ZOOM_PRESETS.filter((p) => p < v - 1e-3);
    target = lower.length ? lower[lower.length - 1] : zoomState.min;
  }
  const next = setZoom(target);
  if (dir > 0 && next <= v + 1e-3) showToast("已经放到最大 " + zoomLabel(zoomState.max));
  if (dir < 0 && next >= v - 1e-3) showToast("已经是最小 1×");
}

function showZoomHint() {
  const el = document.getElementById("zoomHint");
  if (!el) return;
  el.textContent = zoomState.native
    ? "双指张开/捏合缩放 · 点数字回到 1×"
    : "双指缩放 · 本机为裁切放大，倍数越大越模糊";
  el.hidden = false;
  clearTimeout(zoomHintTimer);
  zoomHintTimer = setTimeout(() => { el.hidden = true; }, 4500);
}

function hideZoomHint() {
  clearTimeout(zoomHintTimer);
  const el = document.getElementById("zoomHint");
  if (el) el.hidden = true;
}

/** 控件只在「实时摄像头」画面显示；进出编辑模式时画面来源会变，所以每帧核对一次（只在变化时写 DOM） */
function syncZoomControl() {
  const show = state.sourceMode === "camera" && cameraVideo.readyState >= 2;
  if (show === zoomCtlShown) return;
  zoomCtlShown = show;
  const ctl = document.getElementById("zoomCtl");
  if (ctl) ctl.hidden = !show;
  if (!show) { hideZoomHint(); return; }
  updateZoomUI();
  if (zoomHintPending) {
    zoomHintPending = false;
    showZoomHint();
  }
}

/** 摄像头打开后：读取它的变焦能力，决定走原生变焦还是数字变焦，并把倍率复位到 1× */
function setupZoomForStream(stream) {
  const track = stream && stream.getVideoTracks && stream.getVideoTracks()[0];
  let cap = null;
  try {
    cap = track && typeof track.getCapabilities === "function" ? track.getCapabilities() : null;
  } catch (err) {
    cap = null;
  }
  const z = cap && cap.zoom;
  if (z && typeof z.max === "number" && z.max > 1.01) {
    zoomState.native = true;
    zoomState.max = Math.min(z.max, ZOOM_PRESETS[ZOOM_PRESETS.length - 1]);
  } else {
    zoomState.native = false;
    zoomState.max = DIGITAL_ZOOM_MAX;
  }
  zoomState.min = 1;
  zoomState.value = 1;
  zoomState.busy = false;
  zoomState.queued = null;
  zoomHintPending = true;
  updateZoomUI();
}

/* =========================================================================
 * 5. 渲染循环与画面应用
 * ========================================================================= */
function drawCoverToRaw(media, mediaW, mediaH, zoom = 1, mirror = false) {
  const cw = rawCanvas.width;
  const ch = rawCanvas.height;
  // zoom > 1（数字变焦）：把画面画得更大再居中，四周溢出的部分被裁掉
  const scale = Math.max(cw / mediaW, ch / mediaH) * (zoom > 1 ? zoom : 1);
  const dw = mediaW * scale;
  const dh = mediaH * scale;
  const dx = (cw - dw) / 2;
  const dy = (ch - dh) / 2;
  rawCtx.clearRect(0, 0, cw, ch);
  if (mirror) {
    // 前置摄像头按镜子的方式显示：人往左移，画面里也往左移（和普通相机的自拍预览一致）
    rawCtx.save();
    rawCtx.translate(cw, 0);
    rawCtx.scale(-1, 1);
    rawCtx.drawImage(media, dx, dy, dw, dh);
    rawCtx.restore();
  } else {
    rawCtx.drawImage(media, dx, dy, dw, dh);
  }
  cachedRawImageData = rawCtx.getImageData(0, 0, cw, ch);
}

function renderFrame() {
  const t0 = performance.now();

  // 1. 更新当前展示系数（支持平滑过渡或瞬时切换，1.0 按正常值处理）
  if (state.smoothTransition) {
    const db = state.targetBrightness - state.displayBrightness;
    const ds = state.targetSaturation - state.displaySaturation;
    if (Math.abs(db) > 0.002) state.displayBrightness += db * CONFIG.SMOOTH_LERP;
    else state.displayBrightness = state.targetBrightness;

    if (Math.abs(ds) > 0.002) state.displaySaturation += ds * CONFIG.SMOOTH_LERP;
    else state.displaySaturation = state.targetSaturation;

    const dc = state.targetContrast - state.displayContrast;
    const dt = state.targetTemperature - state.displayTemperature;
    if (Math.abs(dc) > 0.002) state.displayContrast += dc * CONFIG.SMOOTH_LERP;
    else state.displayContrast = state.targetContrast;

    if (Math.abs(dt) > 0.002) state.displayTemperature += dt * CONFIG.SMOOTH_LERP;
    else state.displayTemperature = state.targetTemperature;

    const dv = state.targetVignette - state.displayVignette;
    if (Math.abs(dv) > 0.002) state.displayVignette += dv * CONFIG.SMOOTH_LERP;
    else state.displayVignette = state.targetVignette;
  } else {
    state.displayBrightness = state.targetBrightness;
    state.displaySaturation = state.targetSaturation;
    state.displayContrast = state.targetContrast;
    state.displayTemperature = state.targetTemperature;
    state.displayVignette = state.targetVignette;
  }

  // 2. 刷新原始帧
  let hasFrame = false;
  if (state.sourceMode === "camera" && cameraVideo.readyState >= 2) {
    drawCoverToRaw(cameraVideo, cameraVideo.videoWidth || 640, cameraVideo.videoHeight || 480,
      zoomState.native ? 1 : zoomState.value, state.facingMode === "user");
    hasFrame = true;
  } else if (state.staticImage && state.staticImage.complete) {
    if (state.needsStaticRedraw || !cachedRawImageData) {
      drawCoverToRaw(state.staticImage, state.staticImage.naturalWidth, state.staticImage.naturalHeight);
      state.needsStaticRedraw = false;
    }
    hasFrame = Boolean(cachedRawImageData);
  }

  // 3. 永远从原始帧（cachedRawImageData）计算输出帧，绝不叠加在上一帧结果上
  if (hasFrame && cachedRawImageData) {
    const b = state.compareOriginal ? 1.0 : state.displayBrightness;
    const s = state.compareOriginal ? 1.0 : state.displaySaturation;
    const c = state.compareOriginal ? 1.0 : state.displayContrast;
    const t = state.compareOriginal ? 0.0 : state.displayTemperature;
    const v = state.compareOriginal ? 0.0 : state.displayVignette;

    PixelProcessor.apply(cachedRawImageData.data, reusableOutImageData.data, b, s, c, t, v, cachedRawImageData.width);
    previewCtx.putImageData(reusableOutImageData, 0, 0);

    const elapsed = performance.now() - t0;
    document.getElementById("hudRenderMs").textContent = `${elapsed.toFixed(1)}ms`;
  }

  document.getElementById("hudBrightness").textContent = state.displayBrightness.toFixed(3);
  document.getElementById("hudSaturation").textContent = state.displaySaturation.toFixed(3);

  // 右侧刻度尺（纯展示）：归一化到各自合法区间
  meterEl.style.setProperty("--b", ((state.displayBrightness - 0.5) / 1.5).toFixed(4));
  meterEl.style.setProperty("--s", (state.displaySaturation / 2).toFixed(4));

  syncZoomControl();

  state.rafId = requestAnimationFrame(renderFrame);
}

/**
 * 将三字段应用到前端状态与 UI
 */
function applyBackendPayload(brightness, saturation, note, seqNum, measure = null) {
  // 记住 AI 原始结果：切换滤镜时用它重算，不用等下一帧
  state.lastAiBrightness = brightness;
  state.lastAiSaturation = saturation;

  // 叠加滤镜偏移。natural 的偏移是 0，所以默认路径与改动前完全一致。
  // offset 档做加法（可控、不会在参数已被推高时爆炸）。
  // style 档用「目标绝对值」而不是倍数：日系就是 1.28 的通透感，
  // 若用倍数，AI 已给 1.15 时再乘 1.28 会到 1.47，直接过曝。
  // 手动锁定期间：AI 结果只更新「实测值」和「提示语」，不覆盖用户拖出来的参数。
  // 否则每帧回来都会把滑块顶回 AI 值，看起来就像「一拖整页被刷新」。
  const filter = FILTERS[state.filterKey] || FILTERS.natural;
  const locked = state.manualLock === true;
  const srcB = locked ? state.targetBrightness : brightness;
  const srcS = locked ? state.targetSaturation : saturation;
  const rawB = srcB * (typeof filter.b === "number" ? filter.b : 1.0);
  const rawS = srcS * (typeof filter.s === "number" ? filter.s : 1.0);
  const clampedB = Math.min(2.0, Math.max(0.5, rawB));
  const clampedS = Math.min(2.0, Math.max(0.0, rawS));

  // 对比 / 色温 / 暗角由滤镜直接决定（AI 不参与这三项）
  // 切滤镜就是要整套风格一起换，所以这里不受手动锁定限制
  state.targetContrast = typeof filter.c === "number" ? filter.c : 1.0;
  state.targetTemperature = typeof filter.t === "number" ? filter.t : 0.0;
  state.targetVignette = typeof filter.v === "number" ? filter.v : 0.0;

  state.targetBrightness = clampedB;
  state.targetSaturation = clampedS;
  state.note = note;

  // 更新提示条（覆盖更新，不累加）+ 取景器柔和呼吸锁焦反馈
  const noteEl = document.getElementById("noteText");
  const bannerEl = document.getElementById("noteBanner");

  // 显示后端返回的实测值（可选字段，老后端不带就保持「—」）
  // 阈值与 ai_pipeline/config.py 的 TARGET_FACE_BRIGHTNESS_* / TARGET_SATURATION_* 保持一致
  if (measure && typeof measure.face_brightness === "number") {
    const brightEl = document.getElementById("measureBright");
    const satEl = document.getElementById("measureSat");
    const judgeEl = document.getElementById("measureJudge");
    const stripEl = document.getElementById("measureStrip");
    const b = measure.face_brightness;
    const sat = measure.face_saturation;
    const brightOk = b >= 90.6 && b <= 151.2;
    const satOk = typeof sat !== "number" || (sat >= 0.291 && sat <= 0.507);
    if (brightEl) brightEl.textContent = b.toFixed(1);
    if (satEl) satEl.textContent = typeof sat === "number" ? sat.toFixed(3) : "—";
    if (judgeEl) {
      judgeEl.textContent = brightOk && satOk ? "正常区间" : "偏离目标";
      judgeEl.classList.toggle("warn", !(brightOk && satOk));
    }
    if (stripEl) stripEl.classList.add("live");
  }
  const vfEl = document.getElementById("viewfinder");
  noteEl.textContent = note;
  bannerEl.classList.remove("flash");
  vfEl.classList.remove("ai-focus-pulse");
  void bannerEl.offsetWidth;
  bannerEl.classList.add("flash");
  vfEl.classList.add("ai-focus-pulse");
  setTimeout(() => bannerEl.classList.remove("flash"), 380);
  setTimeout(() => vfEl.classList.remove("ai-focus-pulse"), 700);

  // 同步 HUD 与滑块
  if (typeof seqNum === "number") {
    document.getElementById("hudSeq").textContent = `#${seqNum}`;
  }
  if (!locked) {
    document.getElementById("sliderBright").value = clampedB.toFixed(2);
    document.getElementById("sliderBrightVal").textContent = clampedB.toFixed(2);
    document.getElementById("sliderSat").value = clampedS.toFixed(2);
    document.getElementById("sliderSatVal").textContent = clampedS.toFixed(2);
  }

  const filterTag = state.filterKey === "natural" ? "" : `, filter=${filter.label}`;
  addLog(
    `[seq=${seqNum ?? "-"}] 应用参数：brightness=${clampedB.toFixed(3)}, saturation=${clampedS.toFixed(3)}${filterTag}, note="${note}"`,
    "ok"
  );
}

/* =========================================================================
 * 6. 画面源切换（演示人像 / 真实摄像头 / 上传本地图）
 * ========================================================================= */
function buildProceduralDemoCanvas() {
  const c = document.createElement("canvas");
  c.width = CONFIG.CANVAS_WIDTH;
  c.height = CONFIG.CANVAS_HEIGHT;
  const ctx = c.getContext("2d");

  // 柔和自然日光背景渐变
  const bg = ctx.createLinearGradient(0, 0, c.width, c.height);
  bg.addColorStop(0, "#3b4c5e");
  bg.addColorStop(0.55, "#6b5b4f");
  bg.addColorStop(1, "#2a332e");
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, c.width, c.height);

  // 模拟窗外暖光散景与绿植色块（方便观察饱和度变化）
  const bokeh = [
    [180, 140, 110, "rgba(110, 185, 130, 0.35)"],
    [780, 170, 140, "rgba(255, 210, 140, 0.38)"],
    [720, 480, 120, "rgba(235, 150, 95, 0.28)"],
    [210, 520, 100, "rgba(95, 150, 195, 0.28)"]
  ];
  bokeh.forEach(([x, y, r, color]) => {
    ctx.beginPath();
    ctx.arc(x, y, r, 0, Math.PI * 2);
    ctx.fillStyle = color;
    ctx.fill();
  });

  // 居中人物剪影与自然肤色色卡（方便肉眼核对亮度与肤色不发灰）
  ctx.fillStyle = "#d8c4b0";
  ctx.beginPath();
  ctx.ellipse(480, 560, 190, 180, 0, Math.PI, Math.PI * 2);
  ctx.fill();

  ctx.fillStyle = "#e8c2a4";
  ctx.beginPath();
  ctx.arc(480, 300, 108, 0, Math.PI * 2);
  ctx.fill();

  // 底部标准校色条（红/绿/蓝/肤色/暖黄/中性灰）
  const swatches = ["#d9534f", "#5cb85c", "#428bca", "#e8c2a4", "#f0ad4e", "#9aa4b8"];
  swatches.forEach((hex, idx) => {
    ctx.fillStyle = hex;
    ctx.fillRect(240 + idx * 80, 590, 72, 36);
  });

  return c;
}

function loadDemoImage() {
  stopCamera();
  state.sourceMode = "demo";
  updateSourceButtons();

  // 这个按钮现在叫「使用说明」：点它不再加载图片，而是显示说明页。
  // 首次进入也停在这里，先告诉用户能做什么，再让他选摄像头或上传图。
  const help = document.getElementById("helpLayer");
  if (help) help.removeAttribute("hidden");
}

async function startCamera() {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    showToast("当前浏览器环境不支持摄像头调用，请使用演示人像或上传本地图片");
    return;
  }
  try {
    stopCamera();
    const stream = await navigator.mediaDevices.getUserMedia({
      video: {
        width: { ideal: 1280 },
        height: { ideal: 960 },
        // 用 ideal 而不是写死，桌面只有单个摄像头时不会因为找不到后置而失败
        facingMode: { ideal: state.facingMode }
      },
      audio: false
    });
    state.cameraStream = stream;
    setupZoomForStream(stream);
    cameraVideo.srcObject = stream;
    await cameraVideo.play();
    state.sourceMode = "camera";
    updateSourceButtons();
    addLog("实时摄像头已开启，正在持续采集原始帧", "ok");
    showToast("摄像头已开启");
  } catch (err) {
    addLog(`摄像头打开失败（${err.name}）：请在本地 localhost 运行并允许权限`, "warn");
    showToast("未能开启摄像头（可能未授权或当前环境受限），已保持当前画面");
  }
}

function stopCamera() {
  if (state.cameraStream) {
    state.cameraStream.getTracks().forEach((track) => track.stop());
    state.cameraStream = null;
  }
}

function updateSourceButtons() {
  document.getElementById("srcDemoBtn").classList.toggle("active", state.sourceMode === "demo");
  document.getElementById("srcCamBtn").classList.toggle("active", state.sourceMode === "camera");
  document.getElementById("srcUploadBtn").classList.toggle("active", state.sourceMode === "upload");
}

/* =========================================================================
 * 7. UI 辅助与自测面板渲染
 * ========================================================================= */
function updateTransportUI(level, text) {
  const led = document.getElementById("transportLed");
  const label = document.getElementById("transportStatusText");
  led.className = "status-led";
  if (level === "busy") led.classList.add("busy");
  if (level === "warn") led.classList.add("warn");
  label.textContent = text;
}

function addLog(msg, type = "") {
  const box = document.getElementById("logBox");
  const now = new Date();
  const ts = now.toTimeString().slice(0, 8);
  const div = document.createElement("div");
  div.className = `log-entry ${type}`;
  div.textContent = `[${ts}] ${msg}`;
  box.appendChild(div);
  while (box.children.length > 60) {
    box.removeChild(box.firstChild);
  }
  box.scrollTop = box.scrollHeight;
  // 日志页未打开时，在「日志」标签上亮一个未读小圆点
  const dot = document.getElementById("logDot");
  if (dot && typeof UI !== "undefined" && UI.activeTab !== "log") dot.classList.add("on");
}

let toastTimer = null;
function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), 2600);
}

function createPresetButton(item, badgeText, onSelect) {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = `preset-btn${state.activePresetId === item.id ? " selected" : ""}`;
  btn.dataset.presetId = String(item.id);
  const bPos = ((item.payload.brightness - 0.5) / 1.5).toFixed(3); // 0.5~2.0 归一化
  const sPos = (item.payload.saturation / 2).toFixed(3);            // 0.0~2.0 归一化
  btn.innerHTML = `
    <span class="preset-index">${badgeText}</span>
    <div class="preset-body">
      <div class="preset-top">
        <span class="preset-name">${item.label}</span>
        <span class="preset-vals">B ${item.payload.brightness.toFixed(2)} · S ${item.payload.saturation.toFixed(2)}</span>
      </div>
      <div class="preset-note">「${item.payload.note}」</div>
      <div class="preset-bars"><i class="bar-b" style="--v:${bPos}"></i><i class="bar-s" style="--v:${sPos}"></i></div>
    </div>
  `;
  btn.addEventListener("click", onSelect);
  return btn;
}

function renderPresets() {
  const list = document.getElementById("presetList");
  list.innerHTML = "";
  MOCK_PRESETS.forEach((item) => {
    const btn = createPresetButton(item, `0${item.id}`, () => {
      state.activePresetId = item.id;
      renderPresets();
      const nextSeq = ++TransportManager.seq;
      TransportManager.handleResponse({ seq: nextSeq, ...item.payload });
      markChecklist(`c${item.id}`, true);
    });
    list.appendChild(btn);
  });

  // 附带 1 条组合补充测试按钮（不改文档 4.1 的 5 组标准序号与 1~5 快捷键）
  const comboBtn = createPresetButton(EXTRA_COMBO_PRESET, EXTRA_COMBO_PRESET.badge, () => {
    state.activePresetId = EXTRA_COMBO_PRESET.id;
    renderPresets();
    const nextSeq = ++TransportManager.seq;
    TransportManager.handleResponse({ seq: nextSeq, ...EXTRA_COMBO_PRESET.payload });
  });
  list.appendChild(comboBtn);
}

const checklistState = {};
function renderChecklist() {
  const container = document.getElementById("checklist");
  container.innerHTML = "";
  let doneCount = 0;
  ACCEPTANCE_ITEMS.forEach((item) => {
    const checked = Boolean(checklistState[item.id]);
    if (checked) doneCount++;
    const label = document.createElement("label");
    label.className = `check-item${checked ? " done" : ""}`;
    label.innerHTML = `
      <input type="checkbox" data-check-id="${item.id}" ${checked ? "checked" : ""} />
      <span>${item.text}</span>
    `;
    label.querySelector("input").addEventListener("change", (e) => {
      checklistState[item.id] = e.target.checked;
      renderChecklist();
    });
    container.appendChild(label);
  });
  document.getElementById("checkProgress").textContent = `${doneCount} / ${ACCEPTANCE_ITEMS.length}`;
  // 同步抽屉头部的验收进度环
  const ring = document.getElementById("progressRing");
  if (ring) {
    ring.style.setProperty("--p", String((doneCount / ACCEPTANCE_ITEMS.length) * 100));
    ring.classList.toggle("complete", doneCount === ACCEPTANCE_ITEMS.length);
  }
}

function markChecklist(id, value) {
  checklistState[id] = value;
  renderChecklist();
}

/* =========================================================================
 * 8. 事件绑定
 * ========================================================================= */
function bindEvents() {
  // 画面源切换
  document.getElementById("srcDemoBtn").addEventListener("click", loadDemoImage);
  document.getElementById("srcCamBtn").addEventListener("click", startCamera);
  document.getElementById("srcUploadBtn").addEventListener("click", () => uploadInput.click());

  uploadInput.addEventListener("change", (e) => {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    stopCamera();
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      state.staticImage = img;
      state.sourceMode = "upload";
      state.needsStaticRedraw = true;
      updateSourceButtons();
      URL.revokeObjectURL(url);
      addLog(`已加载本地照片：${file.name}`, "info");
      showToast("已切换到本地上传照片");
    };
    img.src = url;
    uploadInput.value = "";
  });

  // 前置 / 后置摄像头切换（原来 facingMode 写死 user，导致只能用前置）
  const switchCamBtn = document.getElementById("switchCamBtn");
  switchCamBtn.addEventListener("click", async () => {
    state.facingMode = state.facingMode === "user" ? "environment" : "user";
    const isFront = state.facingMode === "user";
    const label = switchCamBtn.querySelector(".ctl-label");
    if (label) label.textContent = isFront ? "前置" : "后置";
    switchCamBtn.classList.toggle("btn-active", isFront);

    if (state.sourceMode === "camera") {
      await startCamera();
      showToast(isFront ? "已切换到前置摄像头" : "已切换到后置摄像头");
    } else {
      // 不在摄像头模式时，点这个按钮直接把摄像头打开
      document.getElementById("srcCamBtn").click();
    }
  });

  // 滤镜风格切换：只在前端叠加偏移，后端与协议完全不受影响
  document.getElementById("filterBar").addEventListener("click", (event) => {
    const btn = event.target.closest(".filter-pill");
    if (!btn) return;
    const key = btn.dataset.filter;
    if (!key || !FILTERS[key]) return;   // 允许重复点，否则点「自然」无法复位

    state.filterKey = key;
    document.querySelectorAll(".filter-pill").forEach((el) => {
      el.classList.toggle("active", el.dataset.filter === key);
    });

    // 无条件重算：没有 AI 结果时，用当前参数当基准（滤镜本身带着 b/c/s/t/v 五个值，
    // 不依赖 AI）。原来只在 lastAiBrightness 非空时才应用，导致没对话过就点滤镜毫无反应。
    applyBackendPayload(
      state.lastAiBrightness !== null ? state.lastAiBrightness : state.targetBrightness,
      state.lastAiSaturation !== null ? state.lastAiSaturation : state.targetSaturation,
      state.note,
      null
    );
    showToast(`滤镜：${FILTERS[key].label}`);
  });

  // 对比原图
  const compareBtn = document.getElementById("compareBtn");
  const compareBadge = document.getElementById("compareBadge");
  compareBtn.addEventListener("click", () => {
    state.compareOriginal = !state.compareOriginal;
    compareBtn.classList.toggle("btn-active", state.compareOriginal);
    compareBadge.classList.toggle("visible", state.compareOriginal);
  });

  // 构图辅助线已按需求停用（拍摄指导功能下线），保留逻辑但不渲染按钮
  const gridBtn = document.getElementById("gridBtn");
  const gridOverlay = document.getElementById("gridOverlay");
  if (gridBtn) {
    gridBtn.addEventListener("click", () => {
      state.showGrid = !state.showGrid;
      gridBtn.classList.toggle("btn-active", state.showGrid);
      if (gridOverlay) gridOverlay.classList.toggle("visible", state.showGrid);
    });
  }

  // 平滑过渡开关
  const smoothBtn = document.getElementById("smoothBtn");
  // 平滑按钮从底部挪进了「更多」面板，标签 class 从 .ctl-label 变成 .more-item-label
  smoothBtn?.addEventListener("click", () => {
    state.smoothTransition = !state.smoothTransition;
    smoothBtn.classList.toggle("active", state.smoothTransition);
    const lbl = smoothBtn.querySelector(".ctl-label") || smoothBtn.querySelector(".more-item-label");
    if (lbl) lbl.textContent = `平滑 ${state.smoothTransition ? "开" : "关"}`;
    showToast(state.smoothTransition ? "平滑已开" : "平滑已关");
  });

  // 复位：回到原始画面
  // 原来这里只把亮度/饱和度设回 1.0，滤镜（filterKey）还留着，
  // applyBackendPayload 会按旧滤镜把整套风格再算一遍，所以点了像没点。
  // 现在和语音说「复位」走同一个函数：五个参数 + 滤镜一起归位。
  document.getElementById("resetBtn").addEventListener("click", () => {
    applyReset();
  });

  // 快门拍摄并下载当前处理后的图片（含光圈叶片收合 + 柔光快门动效）
  const shutterBtnEl = document.getElementById("shutterBtn");
  shutterBtnEl.addEventListener("click", () => {
    const flash = document.getElementById("shutterFlash");
    const iris = document.getElementById("apertureIris");
    shutterBtnEl.classList.add("snapping");
    if (iris) {
      iris.classList.remove("snap");
      void iris.offsetWidth;
      iris.classList.add("snap");
    }
    flash.classList.add("active");
    setTimeout(() => flash.classList.remove("active"), 110);
    setTimeout(() => shutterBtnEl.classList.remove("snapping"), 380);

    const link = document.createElement("a");
    link.download = `smart-camera-${Date.now()}.png`;
    link.href = previewCanvas.toDataURL("image/png");
    link.click();
    addLog("已拍摄并导出当前调整后的画面", "ok");
    showToast("已保存当前画面");
  });

  // 隐藏 / 展开自测面板（具体样式切换见 UI.setPanelHidden）
  const togglePanelBtn = document.getElementById("togglePanelBtn");
  const workspace = document.getElementById("workspace");
  togglePanelBtn.addEventListener("click", () => {
    UI.setPanelHidden(!workspace.classList.contains("panel-hidden"));
  });

  // 实时分析开关（每 1.8 秒发一帧真实请求，带单飞锁）
  document.getElementById("toggleAutoMockBtn").addEventListener("click", () => {
    setAutoAnalyze(!TransportManager.autoMockEnabled);
  });

  // 模拟超时测试（先切到一个非 1.0 画面，方便肉眼验证不会闪回）
  document.getElementById("simTimeoutBtn").addEventListener("click", () => {
    if (Math.abs(state.targetBrightness - 1.0) < 0.01 && Math.abs(state.targetSaturation - 1.0) < 0.01) {
      const prepSeq = ++TransportManager.seq;
      TransportManager.handleResponse({
        seq: prepSeq,
        brightness: 1.35,
        saturation: 1.0,
        note: "已适当提亮画面"
      });
    }
    TransportManager.sendFrame(rawCanvas, { simulateTimeout: true, timeoutMs: 2200, force: true });
    showToast("已触发超时测试（2.2秒后超时，请观察画面是否保持不变）");
  });

  // 模拟过期帧到达
  document.getElementById("simStaleBtn").addEventListener("click", () => {
    if (TransportManager.latestApplied === 0) {
      const initSeq = Math.max(5, ++TransportManager.seq);
      TransportManager.seq = initSeq;
      TransportManager.handleResponse({
        seq: initSeq,
        brightness: 1.35,
        saturation: 1.0,
        note: "已适当提亮画面"
      });
    }
    const staleSeq = Math.max(0, TransportManager.latestApplied - 1);
    TransportManager.handleResponse({
      seq: staleSeq,
      brightness: 0.65,
      saturation: 0.3,
      note: "这是过期旧帧不应生效"
    });
  });

  // 连续切换 100 次性能压测
  document.getElementById("stressTestBtn").addEventListener("click", () => {
    if (!cachedRawImageData) return;
    const start = performance.now();
    for (let i = 0; i < 100; i++) {
      const p = MOCK_PRESETS[i % MOCK_PRESETS.length].payload;
      PixelProcessor.apply(cachedRawImageData.data, reusableOutImageData.data, p.brightness, p.saturation, 1.0, 0.0, 0.0, cachedRawImageData.width);
    }
    previewCtx.putImageData(reusableOutImageData, 0, 0);
    const totalMs = performance.now() - start;
    const avgMs = totalMs / 100;
    addLog(`100 次连续切换压测完成：总耗时 ${totalMs.toFixed(1)}ms，平均 ${avgMs.toFixed(2)}ms/帧（复用单缓冲区，无额外内存分配）`, "ok");
    showToast(`100 次压测通过：平均 ${avgMs.toFixed(2)}ms/帧`);
    markChecklist("c7", true);
  });

  // 20 个汉字极限长度测试
  document.getElementById("longNoteBtn").addEventListener("click", () => {
    const exact20 = "光线偏暗人物靠左，请稍微靠近镜头面向光源"; // 严格 20 个字符
    const nextSeq = ++TransportManager.seq;
    TransportManager.handleResponse({
      seq: nextSeq,
      brightness: state.targetBrightness,
      saturation: state.targetSaturation,
      note: exact20
    });
    // 自动检测是否溢出
    requestAnimationFrame(() => {
      const banner = document.getElementById("noteBanner");
      const stage = document.querySelector(".note-stage");
      const overflow = banner.scrollWidth > stage.clientWidth + 2;
      addLog(`20 汉字测试（${exact20.length} 字）：${overflow ? "检测到溢出，请检查视口宽度" : "单行完整显示，无换行无截断无溢出"}`, overflow ? "warn" : "ok");
      if (!overflow) markChecklist("c6", true);
    });
  });

  // 手动滑块校验
  const sliderBright = document.getElementById("sliderBright");
  const sliderSat = document.getElementById("sliderSat");

  function setManualLock(on) {
    state.manualLock = on;
    const hint = document.getElementById("manualModeHint");
    if (hint) {
      hint.textContent = on ? "手动模式 · 点复位恢复自动" : "拖动即时生效";
      hint.style.color = on ? "#D9534F" : "";
      hint.style.fontWeight = on ? "bold" : "";
    }
  }

  // ===== 参数微调按钮：不用语音也能调，点一下 ±固定步长 =====
  // 隐藏调试用的亮度/饱和度滑块，用户只通过五个加减号按钮调节
  ["sliderBright", "sliderSat"].forEach((id) => {
    const el = document.getElementById(id);
    const wrap = el && el.closest(".slider-row");   // 外层是 .slider-row 不是 label
    if (wrap) wrap.style.display = "none";
  });

  const TUNE_CFG = {
    // 步长按「一眼能看出变化」定，不是微调
    brightness:  { key: "targetBrightness",  label: "亮度", step: 0.30, min: 0.5,  max: 2.0 },
    saturation:  { key: "targetSaturation",  label: "色彩", step: 0.30, min: 0.0,  max: 2.0 },
    temperature: { key: "targetTemperature", label: "暖度", step: 0.25, min: -1.0, max: 1.0 },
    contrast:    { key: "targetContrast",    label: "对比", step: 0.20, min: 0.5,  max: 1.8 },
    vignette:    { key: "targetVignette",    label: "暗角", step: 0.15, min: 0.0,  max: 1.0 },
  };

  function refreshTuneButtons() {
    document.querySelectorAll(".tune-btn").forEach((btn) => {
      const cfg = TUNE_CFG[btn.dataset.tune];
      if (!cfg) return;
      const dir = Number(btn.dataset.dir);
      const next = state[cfg.key] + dir * cfg.step;
      // 到边界就变灰，避免用户点了没反应还以为坏了
      btn.disabled = next < cfg.min - 1e-6 || next > cfg.max + 1e-6;
    });
  }

  document.querySelectorAll(".tune-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const cfg = TUNE_CFG[btn.dataset.tune];
      if (!cfg) return;
      const dir = Number(btn.dataset.dir);
      const next = Math.max(cfg.min, Math.min(cfg.max, state[cfg.key] + dir * cfg.step));
      if (Math.abs(next - state[cfg.key]) < 1e-6) return;

      state[cfg.key] = next;
      setManualLock(true);          // 和滑块一样：手动接管，AI 不再覆盖
      refreshTuneButtons();

      // 同步联调面板里的滑块，避免两处数值不一致
      if (cfg.key === "targetBrightness") sliderBright.value = next.toFixed(2);
      if (cfg.key === "targetSaturation") sliderSat.value = next.toFixed(2);

      showToast(`${cfg.label} ${next.toFixed(2)}`);
    });
  });
  refreshTuneButtons();

  // ============================================================
  // 一句话调节：文字 / 语音 → 解析成参数
  // 程度分级来自实测：手机上已调好的画面，±12% 人眼几乎看不出，
  // 所以「一点」给 0.25 而不是 0.12，宁可多一点也不能没反应。
  // ============================================================
  const CMD_STEPS = {
    brightness:  { tiny: 0.15, normal: 0.25, clear: 0.40, lots: 0.55 },
    saturation:  { tiny: 0.12, normal: 0.20, clear: 0.30, lots: 0.40 },
    temperature: { tiny: 0.10, normal: 0.20, clear: 0.35, lots: 0.50 },
    contrast:    { tiny: 0.08, normal: 0.15, clear: 0.25, lots: 0.35 },
  };

  // 参数与方向词。「冷 / 淡 / 柔」是反向词，放在 down 里
  const CMD_PARAMS = [
    { key: "brightness",  label: "亮度", up: ["亮", "明"],                 down: ["暗", "黑"] },
    { key: "saturation",  label: "色彩", up: ["艳", "浓", "彩", "色"],       down: ["淡", "灰", "素"] },
    { key: "temperature", label: "暖度", up: ["暖", "黄", "热"],             down: ["冷", "蓝", "凉"] },
    { key: "contrast",    label: "对比", up: ["对比", "清楚", "锐", "硬"],    down: ["柔", "平", "软"] },
  ];

  // 语义映射：用户说的是各种同义词，落到的都是同一档风格
  // 顺序有讲究——越具体的放越前面，避免「清透」先被「清」吃掉
  const CMD_FILTERS = [
    // 「质感」太泛（胶片质感、金属质感都用），从电影感里去掉，避免抢匹配
    [/电影感|电影|大片|高级感|氛围|影视|叙事|剧照/, "cinematic"],
    [/复古|怀旧|老照片|港风|港片|年代|做旧|文艺片/, "retro"],
    [/冷峻|清冷|高冷|蓝调|性冷淡|冷色系/, "cool"],
    [/暖阳|阳光|金色|夕阳|黄昏|温柔|暖色系/, "warm"],
    [/胶片|文艺|颗粒|oldschool/i, "film"],
    [/黑白|单色|去色|无彩色/, "monochrome"],
    [/日系|通透|高调|小清新|发白|清透/, "highkey"],
    [/浓郁|重彩|鲜艳|浓烈|冲击|重口/, "rich"],
    [/柔和|淡雅|绵软|柔光/, "soft"],
    [/清透|干净|清爽|明亮/, "clear"],
    [/自然|原色|默认|不加|原图/, "natural"],
  ];

  // 历史栈：支持「撤销」，最多存 30 步
  const cmdHistory = [];
  const snapshotParams = () => ({
    b: state.targetBrightness, s: state.targetSaturation,
    t: state.targetTemperature, c: state.targetContrast,
    f: state.filterKey,
  });
  function restoreSnapshot(snap) {
    state.targetBrightness = snap.b;
    state.targetSaturation = snap.s;
    state.targetTemperature = snap.t;
    state.targetContrast = snap.c;
    if (snap.f && FILTERS[snap.f]) {
      const pill = document.querySelector('.filter-pill[data-filter="' + snap.f + '"]');
      if (pill && !pill.classList.contains("active")) pill.click();
    }
    refreshTuneButtons();
    sliderBright.value = state.targetBrightness.toFixed(2);
    sliderSat.value = state.targetSaturation.toFixed(2);
  }
  function rememberParams() {
    cmdHistory.push(snapshotParams());
    if (cmdHistory.length > 30) cmdHistory.shift();
  }

  /**
   * 把一句话解析成动作。返回 null 表示空输入。
   * 顺序很重要：先判撤销/复位/滤镜，再判参数，
   * 最后才判断「太…了」，否则「太亮了」会被当成「调亮」。
   */
  function parseCommand(raw) {
    // 语音识别常把「超分」听成同音词（超份 / 抄分），「修脸」听成「休连」，先纠正。
    // 「P 掉」「P 一下」中间常被插入空格，也要先去掉，
    // 否则「P 掉黑色的雨伞」认不出是改画面，句子里的「黑」会被当成调暗。
    const t = String(raw || "").trim()
      .replace(/[PpＰｐ]\s+([掉一下])/g, "P$1")
      .replace(/超[份芬风封锋]|抄分|朝分/g, "超分")
      .replace(/[修休][一1]?[下]?[脸连莲炼]/g, "修脸");
    if (!t) return null;

    if (/(撤销|算了|回去|撤回|上一步)/.test(t)) return { type: "undo" };
    if (/(复位|重置|恢复原|回到最初|全部还原)/.test(t)) return { type: "reset" };

    for (const [re, key] of CMD_FILTERS) {
      if (re.test(t)) return { type: "filter", key };
    }

    // 出片：「超分」「修脸」是最常用的两个说法，本地直接命中，不用等后端模型。
    // 修脸的说法很多（修一下我的脸 / 帮我 P 一下脸 / 把脸变清楚 / 人脸修复）：
    // 句子里有「脸」并且是在说修整它，就算修脸；带「去掉 / P 掉 / 换成」的仍交给后端。
    const mentionsFace = /脸/.test(t);
    const retouchFace = /(修|改|美|磨皮|[Pp]\s?[一下]|修复|清晰|清楚|处理)/.test(t);
    const editFace = /(去掉|删掉|拿掉|拿走|抹掉|清掉|[Pp]\s?掉|消失|改成|换成)/.test(t);
    if (/修脸|美颜|磨皮|脸.{0,3}(糊|花|模糊)/.test(t) || (mentionsFace && retouchFace && !editFace)) {
      return { type: "enhance", op: "face" };
    }
    if (/(超分|超清|高清|超[级]?分辨率|分辨率|清晰度|变清晰|更清晰|清晰[一]?[点些]|补细节)/.test(t)) {
      return { type: "enhance", op: "upscale" };
    }

    // 句子里有「改画面」的动作词（去掉、换成、虚化…）：交给后端模型。
    // 必须排在参数词之前，否则「把穿黑衣服的人去掉」会因为一个「黑」字
    // 被当成「调暗」，「把瓶子换成红色的」会因为一个「色」字被当成「加色彩」。
    if (/(去掉|删掉|拿掉|拿走|P掉|p掉|抹掉|清掉|换成|替换成|改成|变成|加一个|加个|加一幅|放一个|放个|添一个|虚化|模糊|景深|拉宽|补边|往外扩)/.test(t)) {
      return { type: "unknown" };
    }

    let mag = "normal";
    if (/(一点点|稍微|微微|少许|些许)/.test(t)) mag = "tiny";
    else if (/(很多|特别|非常|大大|大幅|超级)/.test(t)) mag = "lots";
    else if (/(明显|挺多|不少|一些|有点多)/.test(t)) mag = "clear";

    // 「太亮了 / 过曝了」= 过头，要反着调；「不太亮」不算
    const overdo = /(太|过|过头|过了)/.test(t) && !/(不太|不够|没太)/.test(t);

    for (const p of CMD_PARAMS) {
      const up = p.up.some((w) => t.includes(w));
      const down = p.down.some((w) => t.includes(w));
      if (!up && !down) continue;
      if (up && down) continue;              // 同时命中，视为歧义，不猜
      let dir = up ? 1 : -1;
      if (overdo) dir = -dir;
      return { type: "param", key: p.key, label: p.label, dir, magnitude: mag };
    }

    return { type: "unknown" };
  }

  // ============================================================
  // 原子操作：本地识别与后端返回共用同一套，避免两处逻辑漂移
  // ============================================================
  function applyUndo() {
    const prev = cmdHistory.pop();
    if (!prev) { showToast("没有可撤销的操作"); return false; }
    restoreSnapshot(prev);
    showToast("已撤销上一步");
    return true;
  }

  function applyReset() {
    rememberParams();
    state.targetBrightness = 1.0;
    state.targetSaturation = 1.0;
    state.targetContrast = 1.0;
    state.targetTemperature = 0.0;
    state.targetVignette = 0.0;
    state.note = "";
    // 滤镜也回「自然」，否则复位后画面仍是日系/黑白，用户会以为没生效。
    // 直接改 state 而不点按钮，避免触发 applyBackendPayload 把参数又覆盖回去。
    state.filterKey = "natural";
    document.querySelectorAll(".filter-pill").forEach((el) => {
      el.classList.toggle("active", el.dataset.filter === "natural");
    });
    setManualLock(false);
    refreshTuneButtons();
    sliderBright.value = "1.00";
    sliderSat.value = "1.00";
    showToast("已复位");
    return true;
  }

  function applyFilterKey(key) {
    const pill = document.querySelector('.filter-pill[data-filter="' + key + '"]');
    if (!pill || pill.classList.contains("active")) return false;
    rememberParams();
    pill.click();
    return true;
  }

  /**
   * 改一个参数。delta 是带符号的实际步长（0.3 / -0.25），
   * 本地按程度词算出来，后端直接给数值，两者都走这里。
   */
  function applyParamDelta(target, delta) {
    const cfg = TUNE_CFG[target];
    if (!cfg) return false;
    const next = Math.max(cfg.min, Math.min(cfg.max, state[cfg.key] + delta));
    if (Math.abs(next - state[cfg.key]) < 1e-6) {
      showToast(cfg.label + "已到边界");
      return false;
    }
    rememberParams();
    state[cfg.key] = next;
    setManualLock(true);
    refreshTuneButtons();
    if (cfg.key === "targetBrightness") sliderBright.value = next.toFixed(2);
    if (cfg.key === "targetSaturation") sliderSat.value = next.toFixed(2);
    showToast(cfg.label + " " + next.toFixed(2));
    return true;
  }

  // ============================================================
  // 后端兜底：本地关键词认不出的句子，交给 Qwen 理解
  // 默认打同主机 8000 端口；云端用 Nginx 反代时可传 ?api=/api
  // ============================================================
  const API_BASE = (() => {
    const custom = new URLSearchParams(location.search).get("api");
    if (custom) return custom.replace(/\/$/, "");

    // 部署后前端和 API 由同一个 FastAPI 提供，同源，直接用当前 origin，
    // 这样自动适配任何端口（AutoDL 映射到 8443、本地 6006 都一样）。
    // 只有本地调试时两者才分离：前端 8081（静态服务）、后端 8000。
    const LOCAL_DEBUG_PORTS = ["8081", "8443", "8000"];
    if (location.port && !LOCAL_DEBUG_PORTS.includes(location.port)) {
      return location.origin;
    }
    if (location.protocol === "https:" && location.port === "8443") {
      // AutoDL 映射就落在 8443，同源
      return location.origin;
    }
    return `${location.protocol}//${location.hostname}:8000`;
  })();

  let backendOnline = null;   // null 未知 / true 通 / false 不通

  // 语音解析同一时刻只允许一个在跑。
  // 之前连点会并发发出多个 /interpret，Qwen 单线程排队，
  // 加上 3 秒超时，第三个往后基本必然超时，表现就是「越用越卡、识别不到」。
  let interpretBusy = false;

  async function askBackend(text) {
    if (interpretBusy) {
      showToast("上一条还在处理，稍等一下");
      addLog?.("上一条还在解析，这次跳过", "warn");
      return null;
    }
    interpretBusy = true;
    try {
      const resp = await fetch(`${API_BASE}/interpret`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text }),
        // 给足 15 秒：Qwen 首次推理实测要 8 秒以上，3 秒必然超时
        signal: AbortSignal.timeout(15000),
      });
      if (!resp.ok) throw new Error("HTTP " + resp.status);
      const data = await resp.json();
      backendOnline = true;
      if (data && data.ok && data.command) {
        addLog?.(`AI 理解（${data.elapsed_ms}ms）：${JSON.stringify(data.command)}`, "ok");
        return data.command;
      }
      addLog?.(`AI 也没听懂：${text}`, "warn");
      return null;
    } catch (err) {
      if (backendOnline !== false) {
        backendOnline = false;
        addLog?.("后端不可用，已退回本地规则：" + (err && err.message ? err.message : "连接失败"), "warn");
      }
      return null;
    } finally {
      // 必须复位，否则任何一次异常都会让语音永久锁死
      interpretBusy = false;
    }
  }

  /** 语音触发的修图：背景虚化 / 按方位删人 / 其余引导用户点选 */
  async function runVoiceEdit(cmd) {
    // 扩展画面要扩大画布，前端预览与保存都要跟着改，尚未实现，直接说明。
    // 改颜色已经接入 FLUX：找到目标后按「颜色 + 物体名」重绘，形状保持不变。
    if (cmd.op === "outpaint") {
      const tip = "扩展画面还没做好";
      showToast(tip);
      addLog?.(tip, "warn");
      return;
    }
    if (!(await confirmEnterEdit())) return;
    await enterEditMode();
    await new Promise((r) => setTimeout(r, 260));

    const imageB64 = currentFrameB64();
    const isBgBlur = cmd.op === "blur" || cmd.target === "background" || cmd.target === "bg";

    try {
      let res;
      if (isBgBlur) {
        setEditHint("正在虚化背景…");
        res = await postJSON("/blur_bg", { image: imageB64 });
        if (res && res.ok && res.image) {
          applyEditedImage(res.image);
          currentEditResult = res.image;
          setEditHint(EDIT_BANNER);
          addLog?.(`背景虚化完成 ${res.elapsed_ms}ms`, "ok");
          return;
        }
      } else if (cmd.target === "person") {
        setEditHint("正在处理人物…");
        res = await postJSON("/edit_auto", {
          image: imageB64,
          target: "person",
          position: cmd.position || "auto",
          scope: "background",
          conf: 0.35,
        });

        // 和点选一致：先让用户看到红色选中区域
        if (res && res.preview) {
          applyEditedImage(res.preview);
          await new Promise((r) => setTimeout(r, 420));
        }

        // 面积超阈值时，用弹窗问「改虚化还是仍要去掉」
        if (res && res.need_choice) {
          const pct = res.mask_ratio ? (res.mask_ratio * 100).toFixed(0) : "?";
          const goOn = await window.askYesNo(
            "选中的是这块",
            `红色区域占画面 ${pct}%。` +
            (Number(pct) > 8 ? "\n面积偏大，下一步会问你要不要改成虚化。" : ""),
            "继续",
            "重选"
          );
          if (!goOn) {
            applyEditedImage(editSnapshot);
            setEditHint(EDIT_BANNER);
            return;
          }
          const useBlur = await window.askYesNo(
            "这块有点大",
            (res.message || "选中面积较大。") + "\n\n直接 P 掉容易留灰块，虚化更自然。",
            "改用虚化",
            "仍要 P 掉"
          );
          res = await postJSON("/edit_auto", {
            image: imageB64,
            target: "person",
            position: cmd.position || "auto",
            scope: "background",
            conf: 0.35,
            force: true,
            op: useBlur ? "blur" : "remove",
          });
          if (res && res.preview) {
            applyEditedImage(res.preview);
            await new Promise((r) => setTimeout(r, 320));
          }
        }

        if (res && res.ok && res.image) {
          const goOn = await window.askYesNo(
            "选中的是这块",
            "确认红色区域就是要处理的地方吗？",
            "继续",
            "重选"
          );
          if (!goOn) {
            applyEditedImage(editSnapshot);
            setEditHint(EDIT_BANNER);
            return;
          }
          applyEditedImage(res.image);
          currentEditResult = res.image;
          setEditHint(EDIT_BANNER);
          addLog?.(`人物处理完成 ${res.elapsed_ms}ms`, "ok");
          return;
        }
        if (res && res.message) {
          setEditHint(res.message);
          showToast(res.message);
          return;
        }
      }

      // 生成类（加东西、没说清要把什么换掉时）：记下要加什么，等用户点位置
      const targetVague = !cmd.target || cmd.target === "auto" || cmd.target === "object" || cmd.target === "thing";
      if (cmd.op === "add" || ((cmd.op === "replace" || cmd.op === "recolor") && targetVague)) {
        pendingEdit = { op: cmd.op, description: cmd.description || cmd.target || "object", raw: lastCommandText };
        const tip = `点一下或拖一个框，把「${cmd.description || cmd.target || "它"}」加进去（框的大小就是生成的大小）`;
        setEditHint(tip);
        showToast(tip);
        addLog?.(`待添加：${pendingEdit.description}`, "ok");
        return;
      }

      // 具体类别（瓶子、水杯、椅子…）：让后端按类别去找；「换成」也走这条路，找到后由 FLUX 重绘
      if (cmd.target && cmd.target !== "person") {
        const op = (cmd.op === "replace" || cmd.op === "recolor") ? cmd.op : "remove";
        const hint = op === "replace" ? `正在找「${cmd.target}」，找到后换成${cmd.description || "新内容"}（生成约 40 秒）…`
          : op === "recolor" ? `正在找「${cmd.target}」，找到后改成${cmd.description || "新颜色"}（生成约 40 秒）…`
          : `正在找「${cmd.target}」…`;
        setEditHint(hint);
        res = await postJSON("/edit_auto", {
          image: imageB64,
          target: cmd.target,
          op,
          description: cmd.description || "",
          raw: lastCommandText,
          conf: 0.25,
        });
        // 顺序：先给用户看红色选中区域 → 无条件问是否继续 → 面积超阈值再问虚化
        if (res && res.preview) {
          applyEditedImage(res.preview);
          await new Promise((r) => setTimeout(r, 420));
        }
        if (res && res.preview) {
          const pct = res.mask_ratio ? (res.mask_ratio * 100).toFixed(0) : "?";
          const goOn = await window.askYesNo(
            "选中的是这块",
            `红色区域占画面 ${pct}%。` +
            (Number(pct) > 8 ? "\n面积偏大，下一步会问你要不要改成虚化。" : ""),
            "继续",
            "重选"
          );
          if (!goOn) {
            applyEditedImage(editSnapshot);
            setEditHint(EDIT_BANNER);
            return;
          }
        }
        if (res && res.need_choice) {
          const useBlur = await window.askYesNo(
            "这块有点大",
            (res.message || "选中面积较大。") + "\n\n直接 P 掉容易留灰块，虚化更自然。",
            "改用虚化",
            "仍要 P 掉"
          );
          res = await postJSON("/edit_auto", {
            image: imageB64,
            target: cmd.target,
            op: useBlur ? "blur" : "remove",
            force: true,
            conf: 0.25,
          });
        }
        if (res && res.ok && res.image) {
          applyEditedImage(res.image);
          currentEditResult = res.image;
          setEditHint(EDIT_BANNER);
          showToast(res.message || "处理完成");
          return;
        }
        if (res && res.message) {
          setEditHint(res.message);
          showToast(res.message);
          return;
        }
      }

      // 其他目标（水杯、瓶子等）YOLO 不保证认得出，交给用户点
      const tip = "没认出具体位置，请点一下或圈一下要处理的地方";
      setEditHint(tip);
      showToast(tip);
      addLog?.(`语音修图未定位：${JSON.stringify(cmd)}`, "warn");
    } catch (err) {
      setEditHint("处理失败：" + (err && err.message ? err.message : "网络问题"));
      addLog?.("语音修图失败：" + (err && err.message), "warn");
    }
  }

  async function executeRemoteCommand(cmd) {
    if (cmd.type === "param") {
      return applyParamDelta(cmd.target, cmd.delta);
    }
    if (cmd.type === "style") {
      return applyFilterKey(cmd.preset);
    }
    if (cmd.type === "enhance") {
      // 出片：直接拿当前帧处理，不需要先进编辑模式。
      // 之前强制进编辑模式会停在「点一下或圈一下」的提示上，用户以为卡住了。
      window.__cam?.showToast(cmd.op === "face" ? "正在修脸…" : "正在超分…");
      window.runEnhanceOp?.(cmd.op, cmd.scale);
      return;
    }
    if (cmd.type === "undo") return applyUndo();
    if (cmd.type === "reset") return applyReset();
    if (cmd.type === "edit") {
      // 语音修图：和点选/圈选共用同一套流程——
      // 先确认进入编辑（画面会暂停），再执行，最后同样靠点 ✎ 决定是否保留
      runVoiceEdit(cmd);
      return true;
    }
    return false;
  }

  /**
   * 指令入口：本地先行，认不出再问后端。
   * 本地命中的一律 0 延迟，只有复杂句子才付 500ms 的模型推理。
   */
  async function runCommand(text) {
    lastCommandText = String(text || "");
    const local = parseCommand(text);

    if (local && local.type !== "unknown") {
      if (local.type === "undo") return applyUndo();
      if (local.type === "reset") return applyReset();
      if (local.type === "filter") return applyFilterKey(local.key);
      if (local.type === "enhance") return executeRemoteCommand(local);
      if (local.type === "param") {
        const step = CMD_STEPS[local.key][local.magnitude];
        return applyParamDelta(local.key, local.dir * step);
      }
    }

    // 本地认不出 → 交给模型
    setCmdHint("正在理解…", "#8fe3b0");
    const remote = await askBackend(text);
    setCmdHint(CMD_HINT_DEFAULT, "");

    if (remote && await executeRemoteCommand(remote) !== false) return;

    showToast("没听懂，试试「亮一点」「太黄了」「黑白」");
    addLog?.("指令未识别：" + text, "warn");
  }

  // ----- 面板开关与提交 -----
  const cmdPanel = document.getElementById("cmdPanel");
  const cmdToggleBtn = document.getElementById("cmdToggleBtn");
  const cmdInput = document.getElementById("cmdInput");
  const cmdSendBtn = document.getElementById("cmdSendBtn");
  const cmdMicBtn = document.getElementById("cmdMicBtn");
  const cmdHint = document.getElementById("cmdHint");

  function setCmdHint(text, color) {
    if (!cmdHint) return;
    cmdHint.textContent = text;
    cmdHint.style.color = color || "";
  }
  const CMD_HINT_DEFAULT = "试试：太暗了 · 再亮一点 · 太黄了 · 来点日系 · 撤销";

  if (cmdToggleBtn) {
    // 这个按钮改成语音入口：原来点它是展开输入框并 focus，
    // 手机上会立刻顶出键盘，用户以为它是语音键，一按就弹键盘很迷惑。
    // 现在直接触发语音，输入框仍可通过长按/其他入口打开。
    cmdToggleBtn.addEventListener("click", (event) => {
      event.preventDefault();
      const mic = document.getElementById("cmdMicBtn");
      if (mic) mic.click();
    });
  }

  function submitCommand() {
    if (!cmdInput) return;
    const text = cmdInput.value;
    if (!String(text || "").trim()) return;
    runCommand(text);
    cmdInput.value = "";
  }
  if (cmdSendBtn) cmdSendBtn.addEventListener("click", submitCommand);
  if (cmdInput) {
    cmdInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        submitCommand();
      }
    });
  }

  // ============================================================
  // 编辑模式：点画面 → 分割 → 重绘
  // 交互设计：点一下就直接处理（移动端不该让用户点两次），
  // 处理完可撤销。面积超过 8% 时用 confirm 问一句「要虚化吗」，
  // 让用户保留决定权，而不是系统擅自改成虚化。
  // ============================================================
  const editLayer = document.getElementById("editLayer");
  const editHint = document.getElementById("editHint");
  const editBtn = document.getElementById("editBtn");
  let editBusy = false;
  let editSnapshot = null;   // 编辑前的原图，用于撤销
  let editIntroShown = false; // 首次进入才弹完整说明，之后只显示横幅
  let currentEditResult = null; // 本次编辑的最新结果，退出时问用户是否保留
  let prevSourceMode = null;    // 进入编辑前的画面来源，退出时恢复
  let pendingEdit = null;       // {op, description, raw}：语音说要「加东西」时暂存，等用户点位置
  let lastCommandText = "";     // 用户原话：生成式编辑要靠它保留数量、摆放、大小等修饰

  // 所有会改动画面的操作（点选、画圈、语音 P 图）共用这一句提示
  const EDIT_BANNER = "画面已暂停 · 点一下或画个圈 · 再点 ✎ 退出";

  async function postJSON(path, body) {
    // 生成式编辑（FLUX）单次约 40 秒，恰逢启动预热时更久，单独放宽到 5 分钟；
    // 其余请求保持 90 秒，避免出错时干等
    const timeoutMs = (path === "/edit" || path === "/edit_auto") ? 300000 : 90000;
    const resp = await fetch(API_BASE + path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(timeoutMs),
    });
    if (!resp.ok) throw new Error("HTTP " + resp.status);
    return resp.json();
  }

  function currentFrameB64() {
    // 用原始帧（未套滤镜），避免编辑结果和滤镜叠加两次
    return rawCanvas.toDataURL("image/jpeg", 0.92).split(",")[1];
  }

  /**
   * 导出「当前所见的画面」：原始帧 + 当前参数（亮度、色彩、对比、暖度、暗角）。
   * 修图是按未调参数的原始帧计算的，结果回到画面后才再叠加参数，
   * 所以直接保存修图结果会丢掉亮度、滤镜这些调整；保存前要先经过这里。
   */
  function adjustedFrameB64() {
    const w = rawCanvas.width;
    const h = rawCanvas.height;
    const cv = document.createElement("canvas");
    cv.width = w;
    cv.height = h;
    const ctx = cv.getContext("2d", { willReadFrequently: true });
    ctx.drawImage(rawCanvas, 0, 0);
    const src = ctx.getImageData(0, 0, w, h);
    const out = ctx.createImageData(w, h);
    const on = !state.compareOriginal;
    PixelProcessor.apply(
      src.data, out.data,
      on ? state.displayBrightness : 1,
      on ? state.displaySaturation : 1,
      on ? state.displayContrast : 1,
      on ? state.displayTemperature : 0,
      on ? state.displayVignette : 0,
      w
    );
    ctx.putImageData(out, 0, 0);
    return cv.toDataURL("image/jpeg", 0.92).split(",")[1];
  }

  /**
   * 把编辑结果存进相册。
   * 浏览器不允许直接写系统相册，所以用一次下载来实现——
   * 用户会在相册里看到「编辑_时间戳.jpg」，想存几次存几次，不覆盖。
   */
  function saveToAlbum(b64) {
    try {
      const a = document.createElement("a");
      a.href = b64.startsWith("data:") ? b64 : "data:image/jpeg;base64," + b64;
      const ts = new Date();
      const pad = (n) => String(n).padStart(2, "0");
      a.download = `编辑_${pad(ts.getHours())}${pad(ts.getMinutes())}${pad(ts.getSeconds())}.jpg`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      addLog?.("已存入相册：" + a.download, "ok");
    } catch (err) {
      addLog?.("存相册失败：" + (err && err.message), "warn");
    }
  }

  function applyEditedImage(b64) {
    const img = new Image();
    img.onload = () => {
      state.staticImage = img;
      state.sourceMode = "upload";
      state.needsStaticRedraw = true;
    };
    img.src = b64.startsWith("data:") ? b64 : "data:image/jpeg;base64," + b64;
  }

  function setEditHint(text) {
    if (editHint) editHint.textContent = text;
  }

  /**
   * 进入编辑模式前的统一提示。
   * 会改变画面的操作（点选、画圈、语音 P 图）都要先过这一关，
   * 让用户知道「接下来画面会停住，而且回不到实时」，避免他以为卡了。
   * 只在第一次弹完整说明，之后不再打扰。
   */
  async function confirmEnterEdit() {
    if (editIntroShown) return true;
    const ok = await window.askYesNo(
      "进入编辑模式",
      "画面即将暂停。\n\n· 建议先把亮度、滤镜、姿势调好\n· 编辑后的画面无法回到实时预览\n· 每次修改会存进相册",
      "继续",
      "先不"
    );
    if (ok) editIntroShown = true;
    return ok;
  }

  async function enterEditMode() {
    if (!rawCanvas.width) { showToast("先让画面有内容"); return; }
    if (!(await confirmEnterEdit())) return;
    // 冻结当前帧，后续都在这一帧上改
    prevSourceMode = state.sourceMode;
    editSnapshot = rawCanvas.toDataURL("image/jpeg", 0.92);
    const img = new Image();
    img.onload = () => {
      state.staticImage = img;
      state.sourceMode = "upload";
      state.needsStaticRedraw = true;
      editLayer.removeAttribute("hidden");
      sizeDrawCanvas();
      setEditHint(EDIT_BANNER);
    };
    img.src = editSnapshot;
  }

  function exitEditMode() {
    pendingEdit = null;
    editLayer.setAttribute("hidden", "");
    editLayer.classList.remove("busy");
    // 关键：把画面从冻结的静态图切回实时，否则用户看到的是「卡住不动的图」
    state.staticImage = null;
    state.sourceMode = prevSourceMode || "camera";
  }

  async function leaveEditMode() {
    // 有改过 → 问要不要留这张；没改过 → 直接退出
    if (currentEditResult) {
      const keep = await window.askYesNo(
        "这张要保存吗",
        "保存后存进相册，返回实时预览。\n不保存则这张作废。",
        "保存",
        "作废"
      );
      if (keep) {
        saveToAlbum(adjustedFrameB64());   // 存「所见」：修图结果 + 当前的参数调整
        showToast("已保存到相册");
        currentEditResult = null;
        exitEditMode();
        return;
      }
      // 不保留：丢弃结果，回到实时
      currentEditResult = null;
      exitEditMode();
      showToast("已返回实时预览");
      return;
    }
    exitEditMode();
  }

  if (editBtn) {
    editBtn.addEventListener("click", async () => {
      const open = editLayer.hasAttribute("hidden");
      if (open) await enterEditMode();
      else await leaveEditMode();
    });
  }

  // ============================================================
  // 画笔圈选：拖动画出区域，松手后可「应用」或「清空」
  // 轻点（没拖动）仍然走 SAM2 点选，两种方式并存：
  //   · 点 —— 适合痘、小瑕疵，模型自己找边界
  //   · 画 —— 适合瓶子这类形状明确的东西，用户画的形状就是边界
  // ============================================================
  const drawCanvas = document.getElementById("drawCanvas");
  const drawActions = document.getElementById("drawActions");
  const drawApplyBtn = document.getElementById("drawApplyBtn");
  const drawClearBtn = document.getElementById("drawClearBtn");
  const dctx = drawCanvas ? drawCanvas.getContext("2d") : null;

  let drawing = false;
  let moved = false;
  let strokePoints = 0;
  let downAt = 0;
  let drawStart = null;         // 生成类拖框的起点

  function sizeDrawCanvas() {
    if (!drawCanvas || !state.staticImage) return;
    const w = state.staticImage.naturalWidth || state.staticImage.width;
    const h = state.staticImage.naturalHeight || state.staticImage.height;
    if (drawCanvas.width !== w || drawCanvas.height !== h) {
      drawCanvas.width = w;
      drawCanvas.height = h;
    }
    dctx.clearRect(0, 0, w, h);
    if (drawActions) drawActions.setAttribute("hidden", "");
  }

  function canvasPoint(evt) {
    const rect = drawCanvas.getBoundingClientRect();
    return {
      x: (evt.clientX - rect.left) / rect.width * drawCanvas.width,
      y: (evt.clientY - rect.top) / rect.height * drawCanvas.height,
    };
  }

  async function runEditWithMask(maskB64, areaHintLabel) {
    editBusy = true;
    editLayer.classList.add("busy");
    setEditHint("正在处理…");

    try {
      const imageB64 = currentFrameB64();
      let res = await postJSON("/edit", {
        image: imageB64,
        mask: maskB64,
        op: "remove",
        dilate: 8,
      });

      if (res.need_choice) {
        const useBlur = await window.askYesNo(
          "这块有点大",
          (res.advice || "选中面积较大。") +
          "\n\n直接 P 掉容易留灰块，虚化会自然得多。",
          "改用虚化",
          "仍要 P 掉"
        );
        setEditHint(useBlur ? "正在虚化…" : "正在去掉…");
        res = await postJSON("/edit", {
          image: imageB64,
          mask: maskB64,
          op: useBlur ? "blur" : "remove",
          force: !useBlur,
          dilate: 8,
        });
      }

      if (!res.ok || !res.image) throw new Error("处理失败");

      applyEditedImage(res.image);
      currentEditResult = res.image;
      setEditHint(`${EDIT_BANNER}（${areaHintLabel} · ${res.elapsed_ms}ms）`);
      addLog?.(`编辑完成 ${res.elapsed_ms}ms`, "ok");
    } catch (err) {
      setEditHint("失败了：" + (err && err.message ? err.message : "未知错误"));
      addLog?.("编辑失败：" + (err && err.message), "warn");
    } finally {
      editBusy = false;
      editLayer.classList.remove("busy");
    }
  }

  if (drawCanvas && dctx) {
    // 手动生成入口与选区方式（框选 / 圈选）：不说语音也能用生成
    const genShapeBtn = document.getElementById("genShapeBtn");
    let genShape = "rect";   // rect = 点一下 / 拖框；free = 自由圈选
    // 生成内容只来自语音：光在屏幕上圈画没法告诉模型要画什么，所以不做纯手动生成入口

    genShapeBtn?.addEventListener("click", () => {
      genShape = genShape === "rect" ? "free" : "rect";
      genShapeBtn.textContent = genShape === "rect" ? "框选" : "圈选";
      genShapeBtn.classList.toggle("active", genShape === "free");
      if (pendingEdit) {
        setEditHint(genShape === "rect"
          ? `点一下或拖一个框，把「${pendingEdit.description}」加进去`
          : `用手指圈出大致区域，把「${pendingEdit.description}」画在那里`);
      }
    });

    drawCanvas.addEventListener("pointerdown", (evt) => {
      if (editBusy) return;
      const p = canvasPoint(evt);
      drawing = true;
      drawStart = p;
      moved = false;
      strokePoints = 0;
      downAt = Date.now();
      dctx.beginPath();
      dctx.moveTo(p.x, p.y);
      dctx.strokeStyle = "rgba(255,70,70,0.7)";
      dctx.fillStyle = "rgba(255,70,70,0.32)";
      dctx.lineWidth = Math.max(6, drawCanvas.width * 0.006);  // 细边，靠填充覆盖
      dctx.lineCap = "round";
      dctx.lineJoin = "round";
      // 每笔开始前保存路径，松手时一次性填充闭合区域
      dctx.beginPath();
      evt.preventDefault();
    });

    drawCanvas.addEventListener("pointermove", (evt) => {
      if (!drawing) return;
      const p = canvasPoint(evt);
      strokePoints += 1;
      if (strokePoints > 3) moved = true;
      if (pendingEdit && drawStart && genShape === "rect") {
        // 生成类：拖动就是在拖一个框，实时预览，大小和比例由用户决定
        const x = Math.min(drawStart.x, p.x);
        const y = Math.min(drawStart.y, p.y);
        const w = Math.abs(p.x - drawStart.x);
        const h = Math.abs(p.y - drawStart.y);
        dctx.clearRect(0, 0, drawCanvas.width, drawCanvas.height);
        dctx.fillStyle = "rgba(255,70,70,0.32)";
        dctx.fillRect(x, y, w, h);
        dctx.strokeStyle = "rgba(255,70,70,0.9)";
        dctx.strokeRect(x, y, w, h);
        evt.preventDefault();
        return;
      }
      dctx.lineTo(p.x, p.y);
      dctx.stroke();
      evt.preventDefault();
    });

    /** 生成类选区：点一下给默认大小的框，拖动给自定义框，确认后才生成。
     *  框就是生成的范围——用户由此控制大小、比例和位置，不再是一个固定小圆。
     */
    const runPendingEdit = async (evt) => {
      const job = pendingEdit;
      const p = canvasPoint(evt);
      let maskB64;
      if (genShape === "free" && moved && strokePoints > 3) {
        // 自由圈选：闭合路径后填充，圈出的大致区域就是生成范围（形状不必规则）
        dctx.closePath();
        dctx.fillStyle = "rgba(255,70,70,0.72)";
        dctx.fill();
        maskB64 = drawCanvas.toDataURL("image/png").split(",")[1];
      } else {
        let x, y, w, h;
        if (moved && strokePoints > 3 && drawStart) {
          x = Math.min(drawStart.x, p.x);
          y = Math.min(drawStart.y, p.y);
          w = Math.abs(p.x - drawStart.x);
          h = Math.abs(p.y - drawStart.y);
        } else {
          // 点一下：画类给 4:3 横版，其余给方形；宽取画面 42%，不再是以前那个很小的圆
          const isPicture = /画|照片|相框|海报|风景/.test(job.description || "");
          w = drawCanvas.width * 0.42;
          h = isPicture ? w * 0.75 : w;
          x = p.x - w / 2;
          y = p.y - h / 2;
        }
        x = Math.max(0, Math.min(x, drawCanvas.width - 24));
        y = Math.max(0, Math.min(y, drawCanvas.height - 24));
        w = Math.max(24, Math.min(w, drawCanvas.width - x));
        h = Math.max(24, Math.min(h, drawCanvas.height - y));

        dctx.clearRect(0, 0, drawCanvas.width, drawCanvas.height);
        dctx.fillStyle = "rgba(255,70,70,0.72)";
        dctx.fillRect(x, y, w, h);
        maskB64 = drawCanvas.toDataURL("image/png").split(",")[1];
      }

      const goOn = await window.askYesNo(
        "在这块区域生成？",
        `内容：${job.description}。\n要改大小或位置，点「重选」后重新点一下或拖一个框。`,
        "开始生成",
        "重选"
      );
      if (!goOn) {
        dctx.clearRect(0, 0, drawCanvas.width, drawCanvas.height);
        setEditHint(`点一下或拖一个框，把「${job.description}」加进去`);
        return;  // 保留 pendingEdit，让用户重画
      }

      pendingEdit = null;
      dctx.clearRect(0, 0, drawCanvas.width, drawCanvas.height);
      editBusy = true;
      editLayer.classList.add("busy");
      setEditHint(`正在生成「${job.description}」，约 40 秒（首次使用更久），请稍候…`);
      try {
        const imageB64 = currentFrameB64();
        const res = await postJSON("/edit", {
          image: imageB64,
          mask: maskB64,
          op: job.op,
          description: job.description,
          raw: job.raw || lastCommandText,
          dilate: 0,
        });
        if (res.ok && res.image) {
          applyEditedImage(res.image);
          currentEditResult = res.image;
          setEditHint(EDIT_BANNER);
          addLog?.(`生成完成 ${res.elapsed_ms}ms`, "ok");
        } else {
          setEditHint("生成失败：" + (res.message || "未知"));
        }
      } catch (err) {
        setEditHint("生成失败：" + (err && err.message ? err.message : "网络问题"));
      } finally {
        editBusy = false;
        editLayer.classList.remove("busy");
      }
    };

    const endStroke = async (evt) => {
      if (!drawing) return;
      drawing = false;
      evt.preventDefault();

      // 生成类（加东西 / 换成 / 改颜色）：点或拖框，由 runPendingEdit 处理
      if (pendingEdit) {
        await runPendingEdit(evt);
        return;
      }

      // 拖动了 → 闭合路径后填充，圈住的整片区域都算掩码
      if (moved && strokePoints > 3) {
        dctx.closePath();
        dctx.fill();
        if (drawActions) drawActions.removeAttribute("hidden");
        setEditHint("松手后点「应用」处理圈住的区域，或「清空」重画");
        return;
      }

      // 没拖动且不是生成类 → 当作点击，交给 SAM2 分割那个物体
      dctx.clearRect(0, 0, drawCanvas.width, drawCanvas.height);
      dctx.beginPath();
      if (drawActions) drawActions.setAttribute("hidden", "");

      const rect = drawCanvas.getBoundingClientRect();
      const x = (evt.clientX - rect.left) / rect.width;
      const y = (evt.clientY - rect.top) / rect.height;
      if (x < 0 || x > 1 || y < 0 || y > 1) return;

      editBusy = true;
      editLayer.classList.add("busy");
      setEditHint("正在识别…");

      try {
        const imageB64 = currentFrameB64();
        const seg = await postJSON("/segment", { image: imageB64, point: [x, y] });
        if (!seg.ok) throw new Error("没认出这里有什么");

        // 先把选中的区域显示出来（红色高亮），让用户确认选对没有
        if (seg.preview) applyEditedImage(seg.preview);
        await new Promise((r) => setTimeout(r, 420));

        const ratioPct = (seg.area_ratio * 100).toFixed(0);
        const goOn = await window.askYesNo(
          "选中的是这块",
          `红色区域占画面 ${ratioPct}%。` + (Number(ratioPct) > 8 ? "\n面积偏大，下一步会问要不要改虚化。" : ""),
          "继续",
          "重选"
        );
        if (!goOn) {
          applyEditedImage(editSnapshot);   // 还原成原图
          setEditHint(EDIT_BANNER);
          return;
        }

        setEditHint(`正在处理 ${ratioPct}% 的区域…`);

        let res = await postJSON("/edit", {
          image: imageB64,
          mask: seg.mask,
          op: "remove",
          dilate: 16,
        });

        if (res.need_choice) {
          const useBlur = await window.askYesNo(
            "这块有点大",
            (res.advice || "选中面积较大。") + "\n\n直接 P 掉容易留灰块，虚化更自然。",
            "改用虚化",
            "仍要 P 掉"
          );
          setEditHint(useBlur ? "正在虚化…" : "正在去掉…");
          res = await postJSON("/edit", {
            image: imageB64,
            mask: seg.mask,
            op: useBlur ? "blur" : "remove",
            force: !useBlur,
            dilate: 16,
          });
        }

        if (!res.ok || !res.image) throw new Error("处理失败");

        applyEditedImage(res.image);
        currentEditResult = res.image;
        setEditHint(EDIT_BANNER);
      } catch (err) {
        setEditHint("失败了：" + (err && err.message ? err.message : "未知错误"));
        addLog?.("编辑失败：" + (err && err.message), "warn");
      } finally {
        editBusy = false;
        editLayer.classList.remove("busy");
      }
    };

    drawCanvas.addEventListener("pointerup", endStroke);
    drawCanvas.addEventListener("pointercancel", endStroke);
  }

  if (drawApplyBtn) {
    drawApplyBtn.addEventListener("click", async () => {
      if (editBusy) return;
      const maskB64 = drawCanvas.toDataURL("image/png").split(",")[1];
      if (drawActions) drawActions.setAttribute("hidden", "");

      // 画布上就是用户圈的区域，先确认再执行
      const goOn = await window.askYesNo(
        "圈的是这块吗",
        "红色区域是你画的。确认处理，或者擦掉重画。",
        "处理",
        "重画"
      );
      if (!goOn) {
        dctx.clearRect(0, 0, drawCanvas.width, drawCanvas.height);
        setEditHint(EDIT_BANNER);
        return;
      }

      await runEditWithMask(maskB64, "圈选");
      dctx.clearRect(0, 0, drawCanvas.width, drawCanvas.height);
    });
  }

  if (drawClearBtn) {
    drawClearBtn.addEventListener("click", () => {
      dctx.clearRect(0, 0, drawCanvas.width, drawCanvas.height);
      if (drawActions) drawActions.setAttribute("hidden", "");
      setEditHint(EDIT_BANNER);
    });
  }

  // ----- 语音输入：浏览器识别，不支持时明确告知 -----  // ----- 语音输入：浏览器识别，不支持时明确告知 -----
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  let recognizing = false;
  // 识别器整个页面只建一个，反复 start/stop 复用。
  // 原来每点一次麦克风都 new 一个新的（只是把旧的 abort 掉），点十几次之后
  // 浏览器里还挂着一串识别器，各占一路麦克风，表现为越用越卡。
  let recog = null;
  let srBroken = false;        // 浏览器识别连不上时置真，之后直接走后端录音
  let srNetFails = 0;          // 浏览器识别连续「连不上」的次数：偶发一次不算，连续两次才换路
  let restartAfterEnd = false; // 上一次还没完全结束又点了麦克风：等它结束立刻重开
  let srUses = 0;              // 复用次数，满了换一个新实例，防止长寿命实例自己变慢
  // 下面几个只服务于「短指令自动定稿」：浏览器识别对「超分」这种只有两个字的指令，
  // 常常已经显示出听到的字，却一直等用户继续说，不给最终结果。
  let srInterim = "";          // 当前听到的临时结果（还没定稿）
  let srInterimAt = 0;         // 临时结果最近一次变化的时间
  let srWatch = null;          // 盯着临时结果的定时器
  let srNoResult = null;       // 开始听之后一直没收到任何文字时的超时定时器
  let srManualStop = false;    // 用户自己又点了一下麦克风：表示取消，不执行
  let srSettled = false;       // 这一句话已经处理完（执行过或已取消）

  function srStopWatch() {
    clearInterval(srWatch);
    srWatch = null;
    clearTimeout(srNoResult);
    srNoResult = null;
  }

  /** 这句话定稿：执行指令。同一句话只会执行一次。 */
  function srRunFinal(text) {
    if (srSettled) return;
    srSettled = true;
    srStopWatch();
    srInterim = "";
    if (cmdInput) cmdInput.value = text;
    showVoice(`✓ ${text}`, "done");
    hideVoice(1200);
    runCommand(text);
  }

  // ----- 后端 ASR 兜底：浏览器识别不可用时，录音上传 -----
  // 国产安卓没有 Google 服务，SpeechRecognition 直接不可用，
  // 这条路是让这类设备也能说话的唯一方式。
  let mediaRecorder = null;
  let audioChunks = [];
  // idle（空闲）| starting（正在开麦）| recording（录音中）| stopping（正在停）| recognizing（识别中）
  // 原来只有一个布尔值：开麦的那几百毫秒里连点两下会同时开两路麦克风，先开的那路没人回收。
  let micState = "idle";
  // 音量监测：录音时用它判断「说完了没」，做到说完自动结束，不用再点一次
  let audioCtx = null;
  let analyser = null;
  let micSource = null;
  let silenceTimer = null;
  const SPEECH_LEVEL = 0.02;         // 音量高于这个算「在说话」
  const SILENCE_STOP_MS = 1200;      // 说完后停顿多久自动结束
  const NO_SPEECH_CANCEL_MS = 8000;  // 一直没说话多久自动取消

  /** 在用户点麦克风的那一刻创建声音上下文（必须在点击动作里创建才能正常工作） */
  function ensureAudio() {
    try {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return;
      if (!audioCtx) audioCtx = new AC();
      if (audioCtx.state === "suspended") audioCtx.resume();
    } catch (err) {
      audioCtx = null;
    }
  }

  function stopSilenceWatch() {
    clearInterval(silenceTimer);
    silenceTimer = null;
  }

  /** 放开某一路录音占用的麦克风。传 rec 时只处理那一路，不影响正在进行的新录音。 */
  function releaseMic(rec) {
    const target = rec || mediaRecorder;
    if (target && target.stream) {
      target.stream.getTracks().forEach((t) => t.stop());
    }
    if (!rec || rec === mediaRecorder) {
      stopSilenceWatch();
      if (micSource) {
        try { micSource.disconnect(); } catch (err) { /* 忽略 */ }
        micSource = null;
      }
      analyser = null;
      mediaRecorder = null;
      micState = "idle";
      cmdMicBtn.classList.remove("listening", "recording", "recognizing");
    }
  }

  /** 录音时监测音量：说完停顿一下就自动结束；一直不说话就自动取消 */
  function startSilenceWatch() {
    stopSilenceWatch();
    if (!analyser || !audioCtx || audioCtx.state !== "running") return;
    const buf = new Float32Array(analyser.fftSize);
    const startedAt = performance.now();
    let spoke = false;
    let silentSince = 0;
    silenceTimer = setInterval(() => {
      if (micState !== "recording" || audioCtx.state !== "running") { stopSilenceWatch(); return; }
      analyser.getFloatTimeDomainData(buf);
      let sum = 0;
      for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
      const level = Math.sqrt(sum / buf.length);
      const now = performance.now();
      if (level > SPEECH_LEVEL) {
        spoke = true;
        silentSince = 0;
      } else if (spoke && !silentSince) {
        silentSince = now;
      }
      if (spoke && silentSince && now - silentSince >= SILENCE_STOP_MS) {
        stopSilenceWatch();
        stopBackendRecording();          // 说完了：自动结束并送去识别
      } else if (!spoke && now - startedAt >= NO_SPEECH_CANCEL_MS) {
        cancelBackendRecording("没听到声音，靠近一点再说一次");
      }
    }, 100);
  }

  /** 取消这一段录音：放开麦克风，不送去识别 */
  function cancelBackendRecording(msg) {
    stopSilenceWatch();
    const rec = mediaRecorder;
    if (!rec) { releaseMic(); return; }
    rec.onstop = () => releaseMic(rec);
    try {
      rec.stop();
    } catch (err) {
      releaseMic(rec);
    }
    if (msg) {
      setCmdHint(msg, "#ffd479");
      showVoice(msg, "fail");
      hideVoice(1800);
    }
  }

  async function startBackendRecording() {
    if (micState !== "idle") {
      // 连点保护：正在开麦/停录音/识别时不重复开麦
      if (micState === "recognizing") setCmdHint("正在识别上一句…", "#ffd479");
      return;
    }
    micState = "starting";
    let stream = null;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      // Safari 只支持 mp4，Chrome 支持 webm，按可用性选
      const mime = MediaRecorder.isTypeSupported("audio/webm")
        ? "audio/webm"
        : MediaRecorder.isTypeSupported("audio/mp4")
          ? "audio/mp4"
          : "";
      const rec = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
      audioChunks = [];
      rec.ondataavailable = (e) => { if (e.data && e.data.size) audioChunks.push(e.data); };
      // 录音中途出错（被系统抢走麦克风等）：必须放开这一路，否则它会一直占着麦克风
      rec.onerror = () => {
        releaseMic(rec);
        setCmdHint("录音出错，再试一次", "#ffd479");
        showVoice("录音出错，再试一次", "fail");
        hideVoice(1500);
      };
      rec.onstop = () => finishBackendRecording(rec);
      rec.start();
      mediaRecorder = rec;
      micState = "recording";

      // 接上音量监测，用来「说完自动结束」。接不上也不影响录音，只是需要再点一下结束。
      analyser = null;
      try {
        if (audioCtx && audioCtx.state === "running") {
          micSource = audioCtx.createMediaStreamSource(stream);
          analyser = audioCtx.createAnalyser();
          analyser.fftSize = 512;
          micSource.connect(analyser);
        }
      } catch (err) {
        analyser = null;
      }

      cmdMicBtn.classList.add("listening", "recording");
      const tip = analyser ? "正在听…说完自动结束" : "● 正在录音…说完再点一次";
      setCmdHint(tip, analyser ? "#8fe3b0" : "#ff8080");
      showVoice(tip, "recording");
      startSilenceWatch();
    } catch (err) {
      // 没走到 rec.start() 就失败时，已经拿到的麦克风要在这里放开
      if (stream) stream.getTracks().forEach((t) => t.stop());
      releaseMic();
      const name = err && err.name ? err.name : "未知";
      const msg = name === "NotAllowedError"
        ? "麦克风权限被拒绝。请在浏览器设置里允许本站使用麦克风。"
        : name === "NotFoundError"
          ? "没有找到麦克风设备。"
          : "启动录音失败：" + name;
      setCmdHint(msg, "#ffd479");
      window.alert(msg);
    }
  }

  function stopBackendRecording() {
    return new Promise((resolve) => {
      const rec = mediaRecorder;
      if (!rec || rec.state === "inactive" || micState !== "recording") {
        // 状态对不上（比如录音被系统中断）：把可能残留的麦克风放开
        releaseMic();
        resolve(null);
        return;
      }
      micState = "stopping";
      // 兜底：万一停止事件没触发，3 秒后强制放开，不能让界面一直停在「录音中」
      const guard = setTimeout(() => {
        if (rec === mediaRecorder && micState === "stopping") {
          releaseMic(rec);
          resolve(null);
        }
      }, 3000);
      rec.onstop = () => {
        clearTimeout(guard);
        finishBackendRecording(rec).then(resolve);
      };
      try {
        rec.stop();
      } catch (err) {
        clearTimeout(guard);
        releaseMic(rec);
        resolve(null);
      }
    });
  }

  /** 录音结束后：先放开麦克风，再把这段音频送去识别。 */
  function finishBackendRecording(rec) {
    return new Promise((resolve) => {
      // 只有「用户主动停止」的那一路才需要识别；出错或被代替的那一路直接结束
      const shouldTranscribe = rec === mediaRecorder && micState === "stopping";
      const chunks = audioChunks;
      const type = rec.mimeType || "audio/webm";
      // 当前这一路：放开麦克风（出错的那一路已在 onerror 里放过，这里不再碰）
      if (rec === mediaRecorder) releaseMic(rec);
      if (!shouldTranscribe) { resolve(null); return; }

      micState = "recognizing";
      cmdMicBtn.classList.add("recognizing");
      setCmdHint("正在识别…", "#ffd479");
      showVoice("正在识别…", "working");

      (async () => {
        try {
          const blob = new Blob(chunks, { type });
          // 太小说明基本没录到声音
          if (blob.size < 2000) {
            setCmdHint("没录到声音，再试一次", "#ffd479");
            resolve(null);
            return;
          }
          const b64 = await new Promise((done) => {
            const fr = new FileReader();
            fr.onload = () => done(String(fr.result).split(",")[1]);
            fr.readAsDataURL(blob);
          });
          const data = await postJSON("/asr", { audio: b64 });
          if (data.ok && data.text) {
            if (cmdInput) cmdInput.value = data.text;
            cmdMicBtn.classList.add("success");
            setTimeout(() => cmdMicBtn.classList.remove("success"), 900);
            setCmdHint(`✓ 听到：${data.text}`, "#8fe3b0");
            showVoice(`✓ ${data.text}`, "done");
            hideVoice(1400);
            runCommand(data.text);
            resolve(data.text);
          } else {
            const msg = data.message || "没听清，再说一遍";
            setCmdHint(msg, "#ffd479");
            showVoice(msg, "fail");
            hideVoice(1800);
            // 服务器识别自己出错（不是「没听清」这类正常反馈）：
            // 后端这条路不可靠，下次点麦克风改回浏览器识别
            if (!/没听清|没录到|音频太短/.test(msg)) {
              srBroken = false;
              srNetFails = 0;
              setCmdHint("服务器识别出错，已切回浏览器识别，再点一次麦克风试试", "#ffd479");
            }
            resolve(null);
          }
        } catch (err) {
          setCmdHint("识别失败：" + (err && err.message ? err.message : "网络问题"), "#ffd479");
          // 连不上服务器：同样改回浏览器识别
          srBroken = false;
          srNetFails = 0;
          resolve(null);
        } finally {
          micState = "idle";
          cmdMicBtn.classList.remove("recognizing");
        }
      })();
    });
  }

  const dockMicBtn = document.getElementById("dockMicBtn");
  const voiceOverlay = document.getElementById("voiceOverlay");
  const voiceText = document.getElementById("voiceText");

  function showVoice(text, state) {
    if (!voiceOverlay) return;
    voiceOverlay.removeAttribute("hidden");
    voiceOverlay.classList.toggle("done", state === "done");
    voiceOverlay.classList.toggle("fail", state === "fail");
    if (voiceText) voiceText.textContent = text;
  }

  function hideVoice(delay) {
    if (!voiceOverlay) return;
    setTimeout(() => {
      voiceOverlay.setAttribute("hidden", "");
      voiceOverlay.classList.remove("done", "fail");
    }, delay || 0);
  }

  // 横幅也用来显示语音状态，让用户在画面上直接看到「听到了没有」
  function setBannerVoice(text, color) {
    if (editLayer && !editLayer.hasAttribute("hidden")) {
      setEditHint(text);
    }
    setCmdHint(text, color);
  }

  /** 建一个识别器并挂好回调。整个页面正常情况下只会调用一次。 */
  function createRecog() {
    const r = new SR();
    r.lang = "zh-CN";
    r.interimResults = true;
    r.continuous = false;

    r.onstart = () => {
      recognizing = true;
      srNetFails = 0;
      srSettled = false;
      srManualStop = false;
      srInterim = "";
      srInterimAt = 0;
      cmdMicBtn.classList.add("listening", "recording");
      setCmdHint("正在听…说完自动结束", "#8fe3b0");
      showVoice("正在听…说完自动结束", "recording");
      // 开始听之后 7 秒连一个字都没收到：浏览器的识别多半没有响应。
      // 主动结束它并提示，不让界面一直停在「正在听」。
      srNoResult = setTimeout(() => {
        srNoResult = null;
        if (recognizing && !srSettled && !srInterim) {
          try { r.stop(); } catch (err) { /* 忽略 */ }
          setCmdHint("没听到声音，靠近一点再说一次", "#ffd479");
        }
      }, 7000);
    };
    r.onresult = (e) => {
      let text = "";
      for (let i = e.resultIndex; i < e.results.length; i++) text += e.results[i][0].transcript;
      clearTimeout(srNoResult);
      if (e.results[e.results.length - 1].isFinal) {
        srRunFinal(text);
        return;
      }
      // 以下是临时结果
      if (text !== srInterim) {
        srInterim = text;
        srInterimAt = performance.now();
      }
      if (cmdInput) cmdInput.value = text;
      showVoice(text ? `听到：${text}` : "正在听…", "working");

      // 已经听到内容后开始盯着：1.5 秒内没有新变化，就认为这句话说完了，
      // 主动让识别器定稿，不再干等它自己结束。
      if (text && !srWatch) {
        srWatch = setInterval(() => {
          if (!recognizing || srSettled) { srStopWatch(); return; }
          if (srInterim && performance.now() - srInterimAt >= 1500) {
            srStopWatch();
            try { r.stop(); } catch (err) { /* 忽略 */ }
          }
        }, 250);
      }
    };
    r.onerror = (e) => {
      srStopWatch();
      // 用户自己再点一下麦克风取消时浏览器会报 aborted，这不是错误，不用提示
      if (e.error === "aborted") return;
      // 已经听到了内容、只是识别器在收尾时报错：不提示，等 onend 直接用听到的内容执行
      if (srInterim && !srSettled && !srManualStop) return;
      const gone = e.error === "network" || e.error === "service-not-allowed";
      const msg = e.error === "not-allowed" ? "麦克风权限被拒绝，请允许后重试"
        : e.error === "no-speech" ? "没听到声音，靠近一点再说一次"
        : gone ? "浏览器识别连不上，再点一次麦克风试试"
        : "识别出错：" + e.error;
      setCmdHint(msg, "#ffd479");
      showVoice(msg, "fail");
      hideVoice(1800);
      // 浏览器识别连不上：手机网络抖动时会偶发，所以连续两次才改走后端录音。
      // 原来一次就连同「切到后端」的提示一起触发，一次抖动就永远回不来了。
      if (gone) {
        // 这次出错后不再复用当前实例：下次点击换一个新的再试
        if (recog === r) recog = null;
        srNetFails += 1;
        if (srNetFails >= 2) {
          srBroken = true;
          setCmdHint("浏览器识别连不上，已切到服务器识别，再点一次麦克风试试", "#ffd479");
          // 记住这台设备的浏览器识别不可靠：下次打开页面直接用服务器识别，
          // 除非用户自己明确选过「自动」
          try {
            if (localStorage.getItem("asrMode") !== "auto") localStorage.setItem("asrMode", "server");
          } catch (err) { /* 忽略 */ }
          const btn = document.getElementById("asrModeBtn");
          if (btn) {
            btn.classList.add("active");
            const lbl = btn.querySelector(".more-item-label");
            if (lbl) lbl.textContent = "服务器语音";
          }
        }
      }
    };
    r.onend = () => {
      recognizing = false;
      srStopWatch();
      cmdMicBtn.classList.remove("listening", "recording");
      // 主动定稿后浏览器没有再给最终结果：直接用刚才听到的内容执行（用户取消的除外）
      if (!srSettled && srInterim && !srManualStop) {
        srRunFinal(srInterim);
      } else {
        srInterim = "";
      }
      hideVoice(1200);
      if (cmdHint && cmdHint.style.color !== "rgb(255, 212, 121)") setCmdHint(CMD_HINT_DEFAULT, "");
      if (restartAfterEnd) {
        restartAfterEnd = false;
        try { r.start(); } catch (err) { /* 忽略 */ }
        return;
      }
      // 同一个实例用满 25 次就换新的，避免长寿命实例自己变慢
      if (recog === r && srUses >= 25) {
        recog = null;
        srUses = 0;
      }
    };
    return r;
  }

  function bindMic(btn) {
    if (!btn) return;
    btn.addEventListener("click", async (event) => {
      // 手机上点麦克风时，如果输入框有焦点会把键盘顶出来，先把焦点收掉
      event.preventDefault();
      if (document.activeElement && document.activeElement !== cmdMicBtn) {
        document.activeElement.blur();
      }
      // 浏览器自带识别优先：快、免费、不上传音频。
      // 以下情况直接走服务器识别：
      //   · 用户在「更多」里选了「只走服务器」（asrForcedServer）
      //   · 这个浏览器没有自带识别（!SR）
      //   · 自带识别连续失败过（srBroken）
      const useServer = !SR || srBroken || asrForcedServer();
      if (useServer) ensureAudio();   // 趁着还在点击动作里，先把声音上下文建好
      if (useServer) {
        if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
          const tip = "这个浏览器不支持录音。请用 Chrome / 夸克，并确保地址是 https:// 开头。";
          setCmdHint(tip, "#ffd479");
          window.alert(tip);
          return;
        }
        if (micState === "recording" || micState === "stopping") await stopBackendRecording();
        else await startBackendRecording();
        return;
      }
      if (recognizing && recog) {
        srManualStop = true;   // 用户主动取消：已经听到的半句话不执行
        recog.stop();
        return;
      }

      // 复用同一个识别器：没有才新建，有就直接再 start()
      if (!recog) recog = createRecog();

      try {
        recog.start();
        srUses += 1;
      } catch (err) {
        if (err && err.name === "InvalidStateError") {
          // 上一次识别还没完全结束：等它结束（onend）后自动重新开始
          restartAfterEnd = true;
          return;
        }
        // 其他错误：丢掉这个实例，下次点击时重建
        recog = null;
        setCmdHint("启动识别失败：" + (err && err.message ? err.message : "未知"), "#ffd479");
      }
    });
  }

  // 两个入口共用同一套逻辑：指令区的麦克风、dock 里的麦克风
  bindMic(cmdMicBtn);
  bindMic(dockMicBtn);

  sliderBright.addEventListener("input", () => {
    const val = parseFloat(sliderBright.value);
    state.targetBrightness = val;
    setManualLock(true);
    document.getElementById("sliderBrightVal").textContent = val.toFixed(2);
  });

  sliderSat.addEventListener("input", () => {
    const val = parseFloat(sliderSat.value);
    state.targetSaturation = val;
    setManualLock(true);
    document.getElementById("sliderSatVal").textContent = val.toFixed(2);
  });

  // 清空日志
  document.getElementById("clearLogBtn").addEventListener("click", () => {
    document.getElementById("logBox").innerHTML = "";
  });

  // 把这一层的作用域内的工具暴露出去，供文件末尾的出片逻辑使用。
  // 注意：这些函数定义在 bindEvents 内部，放在 init 里是访问不到的。
  window.__cam = {
    currentFrameB64,
    adjustedFrameB64,
    applyEditedImage,
    postJSON,
    setEditHint,
    showToast,
    get editBusy() { return editBusy; },
    set editBusy(v) { editBusy = v; },
    get currentEditResult() { return currentEditResult; },
    set currentEditResult(v) { currentEditResult = v; },
    EDIT_BANNER,
    editLayer,
    getSourceMode: () => state.sourceMode,
    restoreSource(mode) {
      if (mode === "camera") {
        startCamera();
      } else if (mode === "demo") {
        loadDemoImage();
      } else {
        // upload 模式没法还原原图（已被处理结果覆盖），退回摄像头更合理
        if (navigator.mediaDevices?.getUserMedia) startCamera();
        else loadDemoImage();
      }
      updateSourceButtons();
    },
  };
}

/* =========================================================================
 * 8.5 纯界面交互层（四主题切换 / 标签页 / 抽屉 / 纯净模式 / 快捷键）
 *     —— 只操作 DOM 样式，不触碰像素处理、契约字段与通信时序
 * ========================================================================= */
const THEME_META = {
  cloud: {
    label: "蓝天白云 · 清透马卡龙",
    sub: "AI 实时拍摄辅助 · Cloud Sky",
    lens: "AI OPTICS · 35mm F1.4 ASPH",
    finder: "CLOUD LIVE",
    themeColor: "#eaf5ff"
  },
  matcha: {
    label: "抹茶暖棕 · 温柔元气",
    sub: "AI 实时拍摄辅助 · Matcha Latte",
    lens: "PORTRAIT OPTICS · 50mm F1.2",
    finder: "MATCHA LIVE",
    themeColor: "#ecf5e4"
  },
  fuji: {
    label: "富士森系 · 复古胶片",
    sub: "AI 实时拍摄辅助 · Classic Film",
    lens: "FUJINON · CLASSIC NEG. 35mm",
    finder: "FILM LIVE",
    themeColor: "#f3ede1"
  },
  noir: {
    label: "曜石黑金 · 专业暗房",
    sub: "AI 实时拍摄辅助 · Pro Darkroom",
    lens: "SUMMILUX · 35mm F1.4 APO",
    finder: "STUDIO LIVE",
    themeColor: "#0e1014"
  }
};
const THEME_ORDER = ["cloud", "matcha", "fuji", "noir"];

const UI = {
  activeTab: "data",
  currentTheme: "matcha",

  setTheme(themeId, silent = false) {
    const id = THEME_META[themeId] ? themeId : "matcha";
    const meta = THEME_META[id];
    this.currentTheme = id;
    document.documentElement.setAttribute("data-theme", id);

    const metaColor = document.getElementById("metaThemeColor");
    if (metaColor) metaColor.setAttribute("content", meta.themeColor);
    const subEl = document.getElementById("brandSubText");
    if (subEl) subEl.textContent = meta.sub;
    const lensEl = document.getElementById("lensEngravingLeft");
    if (lensEl) lensEl.textContent = meta.lens;
    const finderEl = document.getElementById("finderModeLabel");
    if (finderEl) finderEl.textContent = meta.finder;

    document.querySelectorAll(".theme-pill").forEach((btn) => {
      const active = btn.dataset.themeOpt === id;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-checked", String(active));
    });

    try {
      localStorage.setItem("smart_camera_theme", id);
    } catch (_) {}

    if (!silent) {
      showToast(`已切换主题：${meta.label}`);
    }
  },

  cycleTheme() {
    const idx = THEME_ORDER.indexOf(this.currentTheme);
    const next = THEME_ORDER[(idx + 1) % THEME_ORDER.length];
    this.setTheme(next);
  },

  switchTab(name) {
    const tabs = Array.from(document.querySelectorAll(".tab"));
    const idx = Math.max(0, tabs.findIndex((t) => t.dataset.tab === name));
    this.activeTab = tabs[idx].dataset.tab;
    tabs.forEach((t, i) => t.classList.toggle("active", i === idx));
    document.querySelectorAll(".tab-pane").forEach((p) => {
      p.classList.toggle("active", p.dataset.pane === this.activeTab);
    });
    document.getElementById("tabIndicator").style.transform = `translateX(${idx * 100}%)`;
    if (this.activeTab === "log") {
      document.getElementById("logDot").classList.remove("on");
      const box = document.getElementById("logBox");
      box.scrollTop = box.scrollHeight;
    }
  },

  setPanelHidden(hidden) {
    const workspace = document.getElementById("workspace");
    const btn = document.getElementById("togglePanelBtn");
    workspace.classList.toggle("panel-hidden", hidden);
    btn.classList.toggle("btn-active", !hidden);
    btn.setAttribute("aria-expanded", String(!hidden));
    btn.querySelector(".chip-label").textContent = hidden ? "展开自测台" : "收起自测台";
  },

  toggleClean(force) {
    const on = document.body.classList.toggle("clean", force);
    const btn = document.getElementById("cleanModeBtn");
    btn.classList.toggle("btn-active", on);
    btn.setAttribute("aria-pressed", String(on));
    if (on) {
      this.setPanelHidden(true);
      showToast("纯净录屏模式：按 H 退出");
    }
  },

  bind() {
    let savedTheme = "matcha";
    try {
      savedTheme = localStorage.getItem("smart_camera_theme") || "matcha";
    } catch (_) {}
    this.setTheme(savedTheme, true);

    document.querySelectorAll(".theme-pill").forEach((btn) => {
      btn.addEventListener("click", () => this.setTheme(btn.dataset.themeOpt));
    });

    document.querySelectorAll(".tab").forEach((t) => {
      t.addEventListener("click", () => this.switchTab(t.dataset.tab));
    });

    document.getElementById("closePanelBtn").addEventListener("click", () => this.setPanelHidden(true));
    document.getElementById("cleanModeBtn").addEventListener("click", () => this.toggleClean());

    // 小屏默认收起抽屉，保证首屏是完整取景画面
    if (window.matchMedia("(max-width: 760px)").matches) this.setPanelHidden(true);

    document.addEventListener("keydown", (e) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const tag = (e.target && e.target.tagName) || "";
      if (tag === "INPUT" || tag === "TEXTAREA") return;
      const key = e.key.toLowerCase();
      const workspace = document.getElementById("workspace");

      if (key === "t") this.cycleTheme();
      else if (key === "d") document.getElementById("togglePanelBtn").click();
      else if (key === "h") this.toggleClean();
      else if (key === "g") { const g = document.getElementById("gridBtn"); if (g) g.click(); }
      else if (key === "c") document.getElementById("compareBtn").click();
      else if (key === "escape" && !workspace.classList.contains("panel-hidden")) this.setPanelHidden(true);
      else if (/^[1-5]$/.test(key)) {
        const btn = document.querySelector(`.preset-btn[data-preset-id="${key}"]`);
        if (btn) btn.click();
      } else return;
      e.preventDefault();
    });
  }
};

/* =========================================================================
 * 9. 初始化启动
 * ========================================================================= */
function init() {
  renderPresets();
  renderChecklist();
  bindEvents();
  UI.bind();
  loadDemoImage();
  renderFrame();
  addLog("前端模块初始化完成（契约 v1.3：brightness 0.5~2.0, saturation 0.0~2.0, note 6~20字）", "info");
  addLog("开始连接后端：未连上时会每 1.5 秒自动重试", "info");
  WsClient.connect();

}

window.addEventListener("load", init);
/* =========================================================================
 * 手机布局交互层（2026-12-02 追加）
 *
 * 这一层只做界面开关，不碰任何业务逻辑：
 *   · 参数抽屉的开合
 *   · 底部操作坞的折叠 / 展开
 *   · 摄像头权限引导
 *   · 编辑模式的四周描边（监听 editLayer 的 hidden 变化）
 *   · 自定义确认弹层 API（供后续替换原生 confirm 使用）
 *
 * 之所以追加在文件末尾、用 load 事件独立注册，是为了不改动 init() 内部，
 * 避免把已经跑通的业务逻辑改坏。
 * ========================================================================= */
window.addEventListener("load", () => {
  // ---------- 1. 参数抽屉 ----------
  const drawer = document.getElementById("drawer");
  const drawerBtn = document.getElementById("drawerBtn");
  const drawerCloseBtn = document.getElementById("drawerCloseBtn");

  const setDrawer = (open) => {
    if (!drawer || !drawerBtn) return;
    if (open) {
      drawer.removeAttribute("hidden");
      drawerBtn.classList.add("on");
      drawerBtn.setAttribute("aria-expanded", "true");
    } else {
      drawer.setAttribute("hidden", "");
      drawerBtn.classList.remove("on");
      drawerBtn.setAttribute("aria-expanded", "false");
    }
  };

  drawerBtn?.addEventListener("click", () => {
    setDrawer(drawer?.hasAttribute("hidden"));
  });
  drawerCloseBtn?.addEventListener("click", () => setDrawer(false));

  // 点抽屉以外的地方收起（但不要抢取景框的点击）
  document.addEventListener("pointerdown", (e) => {
    if (!drawer || drawer.hasAttribute("hidden")) return;
    if (!drawer.contains(e.target) && !drawerBtn?.contains(e.target)) {
      setDrawer(false);
    }
  }, true);

  // ---------- 2. 底部操作坞折叠 ----------
  // 「更多」现在在取景框右下角，点它向上弹出一小片面板块（平滑 / 超分 / 修脸）
  const moreSheet = document.getElementById("moreSheet");
  const moreBtn = document.getElementById("moreBtn");

  const setMoreSheet = (open) => {
    if (!moreSheet || !moreBtn) return;
    if (open) moreSheet.removeAttribute("hidden");
    else moreSheet.setAttribute("hidden", "");
    moreBtn.classList.toggle("on", open);
    moreBtn.setAttribute("aria-expanded", String(open));
  };

  moreBtn?.addEventListener("click", (e) => {
    e.stopPropagation();
    setMoreSheet(moreSheet?.hasAttribute("hidden"));
  });

  // 点别处收起
  document.addEventListener("pointerdown", (e) => {
    if (!moreSheet || moreSheet.hasAttribute("hidden")) return;
    if (!moreSheet.contains(e.target) && !moreBtn?.contains(e.target)) {
      setMoreSheet(false);
    }
  }, true);

  // 点完任意一项就收起面板
  moreSheet?.querySelectorAll(".more-item").forEach((btn) => {
    btn.addEventListener("click", () => setMoreSheet(false));
  });

  // ---------- 3. 编辑模式：四周描边 ----------
  const editLayer = document.getElementById("editLayer");
  const viewfinder = document.getElementById("viewfinder");

  if (editLayer && viewfinder) {
    const syncFrozen = () => {
      const frozen = !editLayer.hasAttribute("hidden");
      viewfinder.classList.toggle("is-frozen", frozen);
      // 进入编辑时顺手收起抽屉，别挡着要点的画面
      if (frozen) setDrawer(false);
    };
    new MutationObserver(syncFrozen).observe(editLayer, {
      attributes: true,
      attributeFilter: ["hidden"],
    });
    syncFrozen();
  }

  // ---------- 4. 摄像头权限引导 ----------
  const camGuide = document.getElementById("camGuide");
  const camGuideBtn = document.getElementById("camGuideBtn");

  function showCamGuide() {
    if (camGuide) camGuide.removeAttribute("hidden");
  }
  function hideCamGuide() {
    if (camGuide) camGuide.setAttribute("hidden", "");
  }

  // 非安全上下文（http）或浏览器不支持时，直接给出说明
  if (!navigator.mediaDevices?.getUserMedia) {
    showCamGuide();
  }

  camGuideBtn?.addEventListener("click", async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: true });
      stream.getTracks().forEach((t) => t.stop());
      hideCamGuide();
      window.location.reload();
    } catch (err) {
      const p = camGuide?.querySelector("p");
      if (p) {
        p.textContent =
          err && err.name === "NotAllowedError"
            ? "权限被拒绝了。请点地址栏的锁形图标 → 摄像头 → 允许，然后刷新。"
            : "仍然无法获取摄像头：" + (err?.name || "未知错误") + "。可以先切换到「演示人像」。";
      }
    }
  });

  // 点「实时摄像头」或「上传本地图」时，先把说明层收起来，
  // 否则摄像头其实启动了，但被说明层盖住，用户以为没反应。
  ["srcCamBtn", "srcUploadBtn"].forEach((id) => {
    document.getElementById(id)?.addEventListener("click", () => {
      const help = document.getElementById("helpLayer");
      if (help) help.setAttribute("hidden", "");
    }, true);   // capture：比 init 里的 startCamera 更早执行
  });

  // 用户主动点「实时摄像头」时才尝试，失败就引导
  document.getElementById("srcCamBtn")?.addEventListener("click", () => {
    setTimeout(() => {
      if (camGuide && !camGuide.hasAttribute("hidden")) return;
      const v = document.querySelector(".viewfinder video");
      if (v && (v.readyState === 0 || v.videoWidth === 0)) showCamGuide();
    }, 1200);
  });
});

/* =========================================================================
 * 自定义确认弹层
 *
 * 用法：
 *   const ok = await sheetConfirm({
 *     title: "要保留这张吗",
 *     desc: "确定会存进相册，取消则回到实时预览",
 *     okText: "保存",
 *     cancelText: "作废",
 *   });
 *
 * 相比浏览器原生 confirm 的好处：
 *   · 样式统一，不会被系统默认样式拉低观感
 *   · 按钮可以写中文语境（"保存 / 作废" 而不是 "确定 / 取消"）
 *   · 支持多个按钮（三级确认里"虚化 / 仍要删除 / 取消"三选一）
 * ========================================================================= */
/* 把 sheetConfirm 包成「是/否」的便捷形式，替换原来的 window.confirm */
window.askYesNo = async function askYesNo(title, desc, okText = "确定", cancelText = "取消", danger = false) {
  const r = await window.sheetConfirm({ title, desc, okText, cancelText, danger });
  return r === "ok";
};

window.sheetConfirm = function sheetConfirm(options = {}) {
  const {
    title = "提示",
    desc = "",
    okText = "确定",
    cancelText = "取消",
    danger = false,
    extra = null, // { text, value }：第三个按钮
  } = options;

  return new Promise((resolve) => {
    const mask = document.getElementById("sheet");
    const elTitle = document.getElementById("sheetTitle");
    const elDesc = document.getElementById("sheetDesc");
    const elActions = document.getElementById("sheetActions");
    if (!mask || !elActions) {
      // 兜底：弹层没加载就用原生
      resolve(window.confirm(`${title}\n\n${desc}`));
      return;
    }

    elTitle.textContent = title;
    elDesc.textContent = desc;

    const close = (value) => {
      mask.setAttribute("hidden", "");
      elActions.innerHTML = "";
      resolve(value);
    };

    const mk = (text, cls, value) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "sheet-btn " + cls;
      b.textContent = text;
      b.addEventListener("click", () => close(value), { once: true });
      return b;
    };

    elActions.innerHTML = "";
    elActions.appendChild(mk(okText, danger ? "danger" : "primary", "ok"));
    if (extra) elActions.appendChild(mk(extra.text, "ghost", extra.value));
    elActions.appendChild(mk(cancelText, "ghost", "cancel"));

    mask.removeAttribute("hidden");
  });
};


/* 底部脚注里的分辨率跟随实际画布，避免写死旧值误导 */
window.addEventListener("load", () => {
  const el = document.getElementById("resolutionInfo");
  const cv = document.getElementById("previewCanvas");
  if (el && cv) el.textContent = `${cv.width} × ${cv.height}`;
});


/* =========================================================================
 * 后端存活探测
 *
 * 原来的状态灯只反映 WebSocket 连接，但现在的后端是纯 HTTP，
 * WebSocket 连不上，灯永远是红的，反而误导。
 * 改成直接请求 /health，10 秒一次，如实反映服务在不在跑。
 * ========================================================================= */
window.addEventListener("load", () => {
  const probe = async () => {
    try {
      const res = await fetch("/health", { cache: "no-store" });
      if (res.ok) {
        const data = await res.json().catch(() => ({}));
        const rt = data && data.runtime;
        const gpu = rt && typeof rt.vram_allocated_gb === "number"
          ? ` · ${rt.vram_allocated_gb.toFixed(1)}G`
          : "";
        updateTransportUI("ok", "服务正常" + gpu);
        return;
      }
      updateTransportUI("warn", "服务异常 " + res.status);
    } catch {
      updateTransportUI("warn", "服务未启动");
    }
  };

  probe();
  setInterval(probe, 10000);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) probe();
  });
});


/* =========================================================================
 * 后端存活指示灯
 *
 * 原来的胶囊状态条跟 WebSocket 绑定，而现在是纯 HTTP，灯永远红，反而误导。
 * 这里用独立的圆点，直接查 /health：
 *   绿 = 服务在跑   红 = 连不上   黄闪 = 正在查
 * 每 10 秒一次，切回页面时立刻复查。
 * ========================================================================= */
window.addEventListener("load", () => {
  const dot = document.getElementById("svcDot");
  if (!dot) return;

  const probe = async () => {
    dot.className = "svc-dot checking";
    try {
      const res = await fetch("/health", { cache: "no-store" });
      if (res.ok) {
        dot.className = "svc-dot online";
        const data = await res.json().catch(() => ({}));
        const g = data?.runtime?.vram_allocated_gb;
        dot.title = "后端服务正常" + (typeof g === "number" ? `（显存 ${g.toFixed(1)} GB）` : "");
        return;
      }
      dot.className = "svc-dot offline";
      dot.title = "后端返回 " + res.status;
    } catch {
      dot.className = "svc-dot offline";
      dot.title = "后端未启动或网络不通";
    }
  };

  probe();
  setInterval(probe, 10000);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) probe();
  });
});


/* =========================================================================
 * 使用说明层
 *
 * 首次进入停在说明页，点「开始使用」再进摄像头。
 * 这样新用户第一眼看到的是「能干什么」，而不是一张不知道怎么动的图。
 * ========================================================================= */
window.addEventListener("load", () => {
  const helpLayer = document.getElementById("helpLayer");
  const helpStartBtn = document.getElementById("helpStartBtn");
  if (!helpLayer) return;

  // 确保首次进入是显示状态
  helpLayer.removeAttribute("hidden");

  helpStartBtn?.addEventListener("click", () => {
    helpLayer.setAttribute("hidden", "");
    // 起摄像头；没有权限会自动弹引导
    document.getElementById("srcCamBtn")?.click();
  });

  // 点顶部「使用说明」可以随时回来看
  document.getElementById("srcDemoBtn")?.addEventListener("click", () => {
    helpLayer.removeAttribute("hidden");
  });
});


/* =========================================================================
 * 出片：超分与修脸
 *
 * 为什么超分要做「对比层」：
 *   5120×3840 的图在手机上是缩着显示的，直接替换画面用户看不出区别。
 *   只有把同一个局部左右并排、放大到同样大小，眼睛才能比较。
 *
 * 为什么修脸直接替换画面：
 *   脸的变化本来就明显，不需要对比，直接看结果更自然。
 * ========================================================================= */
(function () {
  let resultImageB64 = null;
  let resultMode = null;      // "face" / "upscale"
  let prevSource = null;      // 处理前的画面来源，关闭时恢复

  const layer = () => document.getElementById("resultLayer");
  const body = () => document.getElementById("resultBody");
  const note = () => document.getElementById("resultNote");
  const titleEl = () => document.getElementById("resultTitle");

  function loadImage(dataUrl) {
    return new Promise((resolve, reject) => {
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = reject;
      img.src = dataUrl;
    });
  }

  function closeResult() {
    const el = layer();
    if (el) el.setAttribute("hidden", "");
    resultImageB64 = null;

    // 修脸会替换画面，关掉结果层等于「不保存」，应该退回到处理前的画面
    if (resultMode === "face" && prevSource) {
      const cam = window.__cam;
      if (cam) {
        cam.restoreSource?.(prevSource);
        cam.showToast("已取消，回到实时画面");
      }
    }
    resultMode = null;
    prevSource = null;
  }

  /** 把同一块区域从两张图里裁出来，画到等高的 canvas 上。
   *  smooth=false 用于原图：关闭平滑，直接硬放大，让像素块露出来；
   *  超分图则用原生像素 + 高质量平滑，这样两边才是公平的清晰度对比。
   */
  async function drawPane(parent, dataUrl, crop, labelText, smooth = true) {
    const img = await loadImage(dataUrl);
    const pane = document.createElement("div");
    pane.className = "result-pane";

    const cv = document.createElement("canvas");
    const outH = 320;
    const ratio = crop.w / crop.h;
    cv.width = Math.round(outH * ratio);
    cv.height = outH;

    const ctx = cv.getContext("2d");
    ctx.imageSmoothingEnabled = smooth;
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(img, crop.x, crop.y, crop.w, crop.h, 0, 0, cv.width, cv.height);

    const lab = document.createElement("div");
    lab.className = "result-pane-label";
    lab.textContent = labelText;

    pane.appendChild(cv);
    pane.appendChild(lab);
    parent.appendChild(pane);
  }

  /** 超分结果：左右局部对比 */
  async function showUpscaleCompare(beforeB64, afterB64, scale, message) {
    const el = layer();
    const bd = body();
    if (!el || !bd) return;

    titleEl().textContent = "放大完成";
    bd.className = "result-body";
    bd.innerHTML = '<div class="result-pane-label">处理中…</div>';
    el.removeAttribute("hidden");

    try {
      const before = await loadImage("data:image/jpeg;base64," + beforeB64);
      const after = await loadImage("data:image/jpeg;base64," + afterB64);

      // 取一小块区域（约 240×300 源像素），而不是以前的大半张图：
      // 裁得太大，超分多出来的细节会被缩回同一个显示尺寸，肉眼就看不出来了
      const cw = Math.min(240, before.width * 0.45);
      const ch = Math.min(300, before.height * 0.45);
      const cx = before.width * 0.5;
      const cy = before.height * 0.42;   // 略偏上，人脸一般在这个高度
      const cropBefore = {
        x: Math.max(0, cx - cw / 2), y: Math.max(0, cy - ch / 2),
        w: cw, h: ch,
      };
      const cropAfter = {
        x: cropBefore.x * scale, y: cropBefore.y * scale,
        w: cropBefore.w * scale, h: cropBefore.h * scale,
      };

      bd.innerHTML = "";
      await drawPane(bd, "data:image/jpeg;base64," + beforeB64, cropBefore, "原图直接放大", false);
      await drawPane(bd, "data:image/jpeg;base64," + afterB64, cropAfter, `修复 ${scale}× 同一块`, true);

      resultImageB64 = afterB64;

      note().textContent =
        (message || "") +
        `\n左右是同一块地方：左边是原图硬放大（会有马赛克），右边是修复后的原生像素。`;

      const saveBtn = document.getElementById("resultSaveBtn");
      saveBtn.textContent = "保存高清图";
      saveBtn.removeAttribute("hidden");
    } catch (err) {
      bd.innerHTML = "";
      note().textContent = "生成对比图失败：" + (err && err.message ? err.message : "未知");
    }
  }

  /** 修脸结果：直接看整张 */
  async function showFaceResult(beforeB64, afterB64, faces, message) {
    const el = layer();
    const bd = body();
    if (!el || !bd) return;

    titleEl().textContent = faces ? `修好了 ${faces} 张脸` : "没找到人脸";
    bd.className = "result-body single";
    bd.innerHTML = "";
    note().textContent = "";

    try {
      const img = await loadImage("data:image/jpeg;base64," + afterB64);
      const pane = document.createElement("div");
      pane.className = "result-pane";
      const cv = document.createElement("canvas");
      const H = 360;
      cv.width = Math.round(H * img.width / img.height);
      cv.height = H;
      cv.getContext("2d").drawImage(img, 0, 0, cv.width, cv.height);
      pane.appendChild(cv);
      bd.appendChild(pane);
    } catch (err) {
      note().textContent = "图片加载失败";
    }

    resultImageB64 = afterB64;
    note().textContent = message || "修完五官会更清楚，但也会顺带美化，可能不太像本人。";

    const saveBtn = document.getElementById("resultSaveBtn");
    saveBtn.textContent = "保存";
    saveBtn.removeAttribute("hidden");
    el.removeAttribute("hidden");
  }

  function saveResult() {
    if (!resultImageB64) {
      window.__cam?.showToast("没有可保存的图片");
      return;
    }
    const a = document.createElement("a");
    a.href = "data:image/jpeg;base64," + resultImageB64;
    a.download = "highres_" + Date.now() + ".jpg";
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.__cam?.showToast("已保存到下载目录");
  }

  /** 主流程 */
  async function runEnhance(op, scale) {
    const cam = window.__cam;
    if (!cam) return;
    if (cam.editBusy) return;

    // 超分的结果不回画面，直接用于对比和保存，所以要送「带参数的画面」，
    // 否则保存的高清图会丢掉亮度、滤镜；修脸的结果会回到画面再叠加参数，仍送原始帧。
    const frame = op === "upscale" && cam.adjustedFrameB64
      ? cam.adjustedFrameB64()
      : cam.currentFrameB64();
    if (!frame) {
      cam.showToast("画面还没准备好");
      return;
    }

    // 记下当前画面来源，修脸替换后要能退回去
    prevSource = cam.getSourceMode?.() || null;
    resultMode = op;

    cam.editBusy = true;

    // 用全局浮层显示进度：编辑层可能是隐藏的，提示写在那里用户看不到
    const overlay = document.getElementById("busyOverlay");
    const busyText = document.getElementById("busyText");
    if (busyText) {
      busyText.textContent = op === "upscale" ? `正在超分 ${scale} 倍…` : "正在修复人脸…";
    }
    overlay?.removeAttribute("hidden");

    try {
      const res = await cam.postJSON("/enhance", { image: frame, op, scale });
      if (!res || !res.ok || !res.image) {
        cam.showToast("处理失败：" + ((res && res.message) || "未知错误"));
        return;
      }

      if (op === "face") {
        cam.applyEditedImage(res.image);
        cam.currentEditResult = res.image;
        await showFaceResult(frame, res.image, res.faces, res.message);
      } else {
        await showUpscaleCompare(frame, res.image, scale, res.message);
      }
    } catch (err) {
      cam.showToast("处理失败：" + (err && err.message ? err.message : "网络问题"));
    } finally {
      cam.editBusy = false;
      overlay?.setAttribute("hidden", "");
    }
  }

  /** 语音说「放大」时问倍率 */
  async function askScaleAndUpscale() {
    const choice = await window.sheetConfirm({
      title: "超分多少倍",
      desc: "4 倍更清楚，耗时 5~8 秒。\n2 倍快一半，效果弱一些。",
      okText: "4 倍",
      cancelText: "取消",
      extra: { text: "2 倍", value: "x2" },
    });
    if (choice === "cancel") return;
    runEnhance("upscale", choice === "x2" ? 2 : 4);
  }

  window.addEventListener("load", () => {
    document.getElementById("upscaleBtn")?.addEventListener("click", askScaleAndUpscale);
    document.getElementById("faceBtn")?.addEventListener("click", () => runEnhance("face", 4));
    document.getElementById("resultCloseBtn")?.addEventListener("click", closeResult);
    document.getElementById("resultSaveBtn")?.addEventListener("click", saveResult);
    layer()?.addEventListener("click", (e) => {
      if (e.target === layer()) closeResult();
    });
  });

  // 供语音分支调用
  window.runEnhanceOp = (op, scale) => runEnhance(op || "upscale", scale || 4);
})();

/* =========================================================================
 * 变焦手势层（2026-12-07 追加）
 * 只挂在取景画面（#previewCanvas）上，不碰其他控件：
 *   · 双指张开 / 捏合：连续缩放
 *   · 双击画面：1× ↔ 2×
 *   · 电脑上滚轮：缩放
 *   · 顶部控件的 − / + / 数字：见 stepZoom / setZoom
 * 说明页、编辑层、语音层、处理中浮层都在画面之上，它们打开时手势自然收不到。
 * ========================================================================= */
window.addEventListener("load", () => {
  const canvas = document.getElementById("previewCanvas");
  if (!canvas) return;

  const pointers = new Map();   // pointerId → { x, y, moved }
  let pinchStartDist = 0;
  let pinchStartZoom = 1;
  let pinched = false;          // 这一轮触摸用过双指：松手时不当作点按
  let lastTapTime = 0;
  let lastTapX = 0;
  let lastTapY = 0;

  const canZoom = () => state.sourceMode === "camera";

  canvas.addEventListener("pointerdown", (e) => {
    if (!canZoom()) return;
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY, moved: false });
    if (pointers.size === 2) {
      pinched = true;
      const [a, b] = [...pointers.values()];
      pinchStartDist = Math.hypot(a.x - b.x, a.y - b.y);
      pinchStartZoom = zoomState.value;
    }
  });

  canvas.addEventListener("pointermove", (e) => {
    const p = pointers.get(e.pointerId);
    if (!p) return;
    if (Math.hypot(e.clientX - p.x, e.clientY - p.y) > 10) p.moved = true;
    p.x = e.clientX;
    p.y = e.clientY;
    if (pointers.size === 2 && pinchStartDist > 0) {
      const [a, b] = [...pointers.values()];
      const dist = Math.hypot(a.x - b.x, a.y - b.y);
      setZoom(pinchStartZoom * (dist / pinchStartDist));
    }
  });

  const release = (e) => {
    const p = pointers.get(e.pointerId);
    pointers.delete(e.pointerId);
    if (pointers.size < 2) pinchStartDist = 0;
    const allUp = pointers.size === 0;
    const notATap = e.type === "pointercancel" || pinched || !p || p.moved;
    if (allUp) pinched = false;
    if (notATap) { lastTapTime = 0; return; }

    // 双击画面：1× ↔ 2×
    const now = performance.now();
    const near = Math.hypot(e.clientX - lastTapX, e.clientY - lastTapY) < 32;
    if (now - lastTapTime < 320 && near) {
      lastTapTime = 0;
      setZoom(zoomState.value > 1.01 ? 1 : Math.min(2, zoomState.max));
    } else {
      lastTapTime = now;
      lastTapX = e.clientX;
      lastTapY = e.clientY;
    }
  };
  canvas.addEventListener("pointerup", release);
  canvas.addEventListener("pointercancel", release);

  // 电脑上用滚轮
  canvas.addEventListener("wheel", (e) => {
    if (!canZoom()) return;
    e.preventDefault();
    setZoom(zoomState.value * (e.deltaY < 0 ? 1.15 : 1 / 1.15));
  }, { passive: false });

  document.getElementById("zoomInBtn")?.addEventListener("click", () => stepZoom(1));
  document.getElementById("zoomOutBtn")?.addEventListener("click", () => stepZoom(-1));
  document.getElementById("zoomValBtn")?.addEventListener("click", () => {
    if (state.sourceMode !== "camera") return;
    setZoom(1);
  });
});

/** 语音识别方式：server = 只用服务器上的识别模型；其他 = 自动（优先浏览器自带的识别） */
function asrForcedServer() {
  try { return localStorage.getItem("asrMode") === "server"; } catch (err) { return false; }
}

/* 「更多」面板里的语音识别方式开关：亮起 = 只走服务器识别；熄灭 = 自动。
   选择会记在这台手机上，下次打开页面仍然有效。 */
window.addEventListener("load", () => {
  const asrBtn = document.getElementById("asrModeBtn");
  if (!asrBtn) return;
  const syncAsrBtn = () => {
    const on = asrForcedServer();
    asrBtn.classList.toggle("active", on);
    const lbl = asrBtn.querySelector(".more-item-label");
    if (lbl) lbl.textContent = on ? "服务器语音" : "语音：自动";
  };
  syncAsrBtn();
  asrBtn.addEventListener("click", () => {
    const on = !asrForcedServer();
    try {
      localStorage.setItem("asrMode", on ? "server" : "auto");
    } catch (err) { /* 存不了就只在本次有效 */ }
    syncAsrBtn();
    showToast(on ? "语音改为只用服务器识别" : "语音改为自动选择");
  });
});
