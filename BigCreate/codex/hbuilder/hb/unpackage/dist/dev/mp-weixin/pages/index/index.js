"use strict";
const common_vendor = require("../../common/vendor.js");
const WS_URL = "ws://172.20.10.2:8000";
const CAPTURE_INTERVAL = 120;
const _sfc_main = {
  data() {
    return {
      cameraContext: null,
      socketTask: null,
      socketGeneration: 0,
      socketOpen: false,
      reconnectTimer: null,
      captureTimer: null,
      capturingFrame: false,
      photoBusy: false,
      captureStartedAt: 0,
      cameraError: "",
      devicePosition: "front",
      resolutionOptions: ["流畅 480p", "标准 720p", "高清 1080p", "超清 1440p", "极清 2160p"],
      frameSizeOptions: ["small", "medium", "large", "large", "large"],
      resolutionIndex: 0,
      frameSize: "small",
      frameRateOptions: [15, 24, 30, 60],
      frameRateIndex: 2,
      actualFps: "--",
      frameCount: 0,
      fpsTimer: null,
      capturing: false,
      recording: false,
      adjustResult: null
    };
  },
  onReady() {
    this.cameraContext = common_vendor.index.createCameraContext("mainCamera", this);
    this.fpsTimer = setInterval(() => {
      this.actualFps = this.frameCount ? String(this.frameCount) : "--";
      this.frameCount = 0;
    }, 1e3);
    this.connectSocket();
  },
  onUnload() {
    this.stopStreaming();
    if (this.fpsTimer)
      clearInterval(this.fpsTimer);
    if (this.reconnectTimer)
      clearTimeout(this.reconnectTimer);
    this.socketGeneration += 1;
    if (this.socketTask && this.socketTask.close)
      this.socketTask.close({ code: 1e3, reason: "页面离开" });
  },
  methods: {
    connectSocket() {
      if (!/^wss?:\/\//.test(WS_URL))
        return;
      const generation = this.socketGeneration + 1;
      this.socketGeneration = generation;
      const task = common_vendor.index.connectSocket({
        url: WS_URL,
        complete: () => {
        }
      });
      if (!task || !task.onOpen) {
        common_vendor.index.__f__("warn", "at pages/index/index.vue:90", "[camera] uni.connectSocket 未返回 SocketTask");
        return;
      }
      this.socketTask = task;
      task.onOpen(() => {
        if (generation !== this.socketGeneration)
          return;
        this.socketOpen = true;
        this.cameraError = "";
        this.startStreaming();
      });
      task.onMessage((event) => {
        if (generation !== this.socketGeneration)
          return;
        try {
          const payload = typeof event.data === "string" ? JSON.parse(event.data) : event.data;
          if (payload && payload.type === "adjust_command") {
            this.adjustResult = payload;
            const app = getApp();
            app.globalData = app.globalData || {};
            app.globalData.adjustResult = payload;
          }
        } catch (error) {
          common_vendor.index.__f__("warn", "at pages/index/index.vue:111", "[camera] WebSocket 消息解析失败", error);
        }
      });
      task.onClose(() => {
        if (generation !== this.socketGeneration)
          return;
        this.socketOpen = false;
        this.stopStreaming();
        if (!this.reconnectTimer) {
          this.reconnectTimer = setTimeout(() => {
            this.reconnectTimer = null;
            this.connectSocket();
          }, 1500);
        }
      });
      task.onError((error) => {
        if (generation !== this.socketGeneration)
          return;
        this.socketOpen = false;
        common_vendor.index.__f__("warn", "at pages/index/index.vue:128", "[camera] WebSocket 错误", error);
      });
    },
    startStreaming() {
      if (!this.socketOpen || !this.cameraContext || this.captureTimer)
        return;
      this.capturing = true;
      this.captureTimer = setInterval(() => this.captureFrame(), CAPTURE_INTERVAL);
    },
    stopStreaming() {
      this.capturing = false;
      this.capturingFrame = false;
      if (this.captureTimer)
        clearInterval(this.captureTimer);
      this.captureTimer = null;
    },
    whenCameraIdle(callback) {
      const startedAt = Date.now();
      const check = () => {
        if (!this.photoBusy || Date.now() - startedAt > 800) {
          this.photoBusy = false;
          callback();
          return;
        }
        setTimeout(check, 50);
      };
      check();
    },
    captureFrame() {
      if (!this.socketOpen || !this.cameraContext || this.recording)
        return;
      if (this.capturingFrame && Date.now() - this.captureStartedAt < 1500)
        return;
      this.capturingFrame = true;
      this.photoBusy = true;
      this.captureStartedAt = Date.now();
      this.cameraContext.takePhoto({
        quality: "low",
        success: (result) => {
          this.frameCount += 1;
          this.sendFrame(result.tempImagePath);
          this.capturingFrame = false;
          this.photoBusy = false;
        },
        fail: (error) => {
          this.capturingFrame = false;
          this.photoBusy = false;
          common_vendor.index.__f__("warn", "at pages/index/index.vue:173", "[camera] 定时截图失败", error);
        }
      });
    },
    sendFrame(filePath) {
      common_vendor.index.getFileSystemManager().readFile({
        filePath,
        encoding: "base64",
        success: (result) => {
          if (this.socketOpen) {
            const payload = JSON.stringify({ type: "image_frame", data: result.data, timestamp: Date.now() });
            if (payload.length > 9e5) {
              common_vendor.index.__f__("warn", "at pages/index/index.vue:185", "[camera] 单帧消息过大", payload.length, "字节");
            }
            if (this.socketTask && this.socketTask.send) {
              this.socketTask.send({
                data: payload,
                fail: (error) => common_vendor.index.__f__("warn", "at pages/index/index.vue:190", "[camera] 发送帧失败", error)
              });
            }
          }
        },
        fail: (error) => common_vendor.index.__f__("warn", "at pages/index/index.vue:195", "[camera] 图片转 base64 失败", error)
      });
    },
    takePhoto() {
      this.tapFeedback();
      if (!this.cameraContext) {
        this.cameraError = "摄像头尚未准备好";
        return;
      }
      if (this.recording) {
        this.cameraError = "录像中不能拍照，请先停止录像";
        return;
      }
      const wasStreaming = Boolean(this.captureTimer);
      this.stopStreaming();
      this.whenCameraIdle(() => {
        this.photoBusy = true;
        this.cameraContext.takePhoto({
          quality: "high",
          success: (result) => {
            common_vendor.index.saveImageToPhotosAlbum({
              filePath: result.tempImagePath,
              success: () => common_vendor.index.showToast({ title: "已保存到相册", icon: "success" }),
              fail: () => {
                this.cameraError = "保存失败，请允许访问手机相册";
              }
            });
          },
          fail: (error) => {
            common_vendor.index.__f__("warn", "at pages/index/index.vue:217", "[camera] 手动拍照失败", error);
            this.cameraError = "拍照失败：" + (error && error.errMsg || "请稍后重试");
          },
          complete: () => {
            this.photoBusy = false;
            if (wasStreaming && this.socketOpen && !this.recording)
              this.startStreaming();
          }
        });
      });
    },
    toggleRecording() {
      this.tapFeedback();
      if (!this.cameraContext) {
        this.cameraError = "摄像头尚未准备好";
        return;
      }
      if (this.recording)
        this.stopRecording();
      else
        this.startRecording();
    },
    startRecording() {
      this.cameraError = "";
      this.stopStreaming();
      this.whenCameraIdle(() => {
        this.cameraContext.startRecord({
          timeout: 30,
          timeoutCallback: (result) => {
            common_vendor.index.showToast({ title: "录像已自动停止", icon: "none" });
            this.finishRecording(result);
          },
          success: () => {
            this.recording = true;
            this.cameraError = "";
            common_vendor.index.showToast({ title: "开始录像", icon: "none" });
          },
          fail: (error) => {
            common_vendor.index.__f__("warn", "at pages/index/index.vue:250", "[camera] 开始录像失败", error);
            this.recording = false;
            this.cameraError = "无法开始录像：" + (error && error.errMsg || "摄像头被占用，请稍后重试");
            this.resumeStreaming();
          }
        });
      });
    },
    stopRecording() {
      this.cameraContext.stopRecord({
        success: (result) => this.finishRecording(result),
        fail: (error) => {
          common_vendor.index.__f__("warn", "at pages/index/index.vue:262", "[camera] 停止录像失败", error);
          this.recording = false;
          this.cameraError = "停止录像失败：" + (error && error.errMsg || "未知错误");
          this.resumeStreaming();
        }
      });
    },
    finishRecording(result) {
      this.recording = false;
      const videoPath = result && result.tempVideoPath;
      if (videoPath) {
        common_vendor.index.saveVideoToPhotosAlbum({
          filePath: videoPath,
          success: () => common_vendor.index.showToast({ title: "录像已保存", icon: "success" }),
          fail: () => {
            this.cameraError = "保存录像失败，请允许访问相册";
          }
        });
      } else {
        this.cameraError = "录像已停止，但没有拿到视频文件";
      }
      this.resumeStreaming();
    },
    resumeStreaming(delay = 400) {
      setTimeout(() => {
        if (this.socketOpen && !this.recording)
          this.startStreaming();
      }, delay);
    },
    switchCamera() {
      if (this.recording) {
        this.cameraError = "请先停止录像再切换镜头";
        return;
      }
      this.stopStreaming();
      this.devicePosition = this.devicePosition === "front" ? "back" : "front";
      setTimeout(() => {
        if (this.socketOpen && !this.recording)
          this.startStreaming();
      }, 400);
    },
    changeResolution(event) {
      if (this.recording) {
        this.cameraError = "请先停止录像再调整画质";
        return;
      }
      this.resolutionIndex = Number(event.detail.value);
      this.frameSize = this.frameSizeOptions[this.resolutionIndex];
    },
    changeFrameRate() {
    },
    onCameraError() {
      this.cameraError = "无法打开摄像头，请在微信设置中允许摄像头权限";
    },
    tapFeedback() {
      if (common_vendor.index.vibrateShort)
        common_vendor.index.vibrateShort({ type: "light" });
    }
  }
};
function _sfc_render(_ctx, _cache, $props, $setup, $data, $options) {
  return common_vendor.e({
    a: $data.devicePosition,
    b: $data.frameSize,
    c: common_vendor.o((...args) => $options.onCameraError && $options.onCameraError(...args), "60"),
    d: common_vendor.t($data.actualFps),
    e: $data.cameraError
  }, $data.cameraError ? {
    f: common_vendor.t($data.cameraError)
  } : {}, {
    g: common_vendor.t($data.devicePosition === "front" ? "后置镜头" : "前置镜头"),
    h: common_vendor.o((...args) => $options.switchCamera && $options.switchCamera(...args), "8c"),
    i: common_vendor.t($data.resolutionOptions[$data.resolutionIndex]),
    j: $data.resolutionOptions,
    k: common_vendor.o((...args) => $options.changeResolution && $options.changeResolution(...args), "93"),
    l: common_vendor.t($data.frameRateOptions[$data.frameRateIndex]),
    m: $data.frameRateOptions,
    n: common_vendor.o((...args) => $options.changeFrameRate && $options.changeFrameRate(...args), "09"),
    o: common_vendor.n($data.socketOpen ? "online" : "offline"),
    p: common_vendor.t($data.socketOpen ? "实时传输中" : "本地拍摄"),
    q: common_vendor.t($data.socketOpen ? "WebSocket 已连接" : "WebSocket 未连接"),
    r: common_vendor.o((...args) => $options.takePhoto && $options.takePhoto(...args), "c1"),
    s: common_vendor.n($data.recording ? "recording" : ""),
    t: common_vendor.o((...args) => $options.toggleRecording && $options.toggleRecording(...args), "5a")
  });
}
const MiniProgramPage = /* @__PURE__ */ common_vendor._export_sfc(_sfc_main, [["render", _sfc_render], ["__scopeId", "data-v-1cf27b2a"]]);
wx.createPage(MiniProgramPage);
//# sourceMappingURL=../../../.sourcemap/mp-weixin/pages/index/index.js.map
