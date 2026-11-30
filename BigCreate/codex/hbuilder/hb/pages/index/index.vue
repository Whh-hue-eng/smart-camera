<template>
  <view class="page">
    <camera id="mainCamera" class="camera" :device-position="devicePosition" :frame-size="frameSize" flash="off" @error="onCameraError" />
    <view class="shade" />
    <view class="topbar">
      <text>日光人像拍摄</text>
      <text class="fps">FPS: {{ actualFps }}</text>
    </view>
    <view v-if="cameraError" class="center-message">{{ cameraError }}</view>
    <view class="bottom-panel">
      <view class="controls">
        <button class="small-action" size="mini" @tap="switchCamera">{{ devicePosition === 'front' ? '后置镜头' : '前置镜头' }}</button>
        <picker mode="selector" :range="resolutionOptions" @change="changeResolution"><view class="select">画质 {{ resolutionOptions[resolutionIndex] }}</view></picker>
        <picker mode="selector" :range="frameRateOptions" @change="changeFrameRate"><view class="select">{{ frameRateOptions[frameRateIndex] }} FPS</view></picker>
      </view>
      <view class="status-row">
        <view class="dot" :class="socketOpen ? 'online' : 'offline'" />
        <text>{{ socketOpen ? '实时传输中' : '本地拍摄' }}</text>
        <text class="socket">{{ socketOpen ? 'WebSocket 已连接' : 'WebSocket 未连接' }}</text>
      </view>
      <view class="capture-actions">
        <view class="capture-item"><view class="photo-button" @tap="takePhoto"><view class="photo-dot" /></view><text>拍照</text></view>
        <view class="capture-item"><view class="video-button" :class="recording ? 'recording' : ''" @tap="toggleRecording"><view class="video-mark" /></view><text>录像</text></view>
      </view>
    </view>
  </view>
</template>

<script>
const WS_URL = 'ws://172.20.10.2:8000'
const CAPTURE_INTERVAL = 120

export default {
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
      cameraError: '',
      devicePosition: 'front',
      resolutionOptions: ['流畅 480p', '标准 720p', '高清 1080p', '超清 1440p', '极清 2160p'],
      frameSizeOptions: ['small', 'medium', 'large', 'large', 'large'],
      resolutionIndex: 0,
      frameSize: 'small',
      frameRateOptions: [15, 24, 30, 60],
      frameRateIndex: 2,
      actualFps: '--',
      frameCount: 0,
      fpsTimer: null,
      capturing: false,
      recording: false,
      adjustResult: null
    }
  },
  onReady() {
    this.cameraContext = uni.createCameraContext('mainCamera', this)
    this.fpsTimer = setInterval(() => {
      this.actualFps = this.frameCount ? String(this.frameCount) : '--'
      this.frameCount = 0
    }, 1000)
    this.connectSocket()
  },
  onUnload() {
    this.stopStreaming()
    if (this.fpsTimer) clearInterval(this.fpsTimer)
    if (this.reconnectTimer) clearTimeout(this.reconnectTimer)
    // 使旧连接的 onClose 不再安排重连
    this.socketGeneration += 1
    if (this.socketTask && this.socketTask.close) this.socketTask.close({ code: 1000, reason: '页面离开' })
  },
  methods: {
    connectSocket() {
      if (!WS_URL || !/^wss?:\/\//.test(WS_URL)) return
      // 用 SocketTask 管理连接，避免和 uni-app 开发模式的日志回显抢全局 socket。
      const generation = this.socketGeneration + 1
      this.socketGeneration = generation
      // uni.connectSocket 只有传了 success/fail/complete 回调才会返回 SocketTask，
      // 这里必须带 complete，否则拿到的是 undefined。
      const task = uni.connectSocket({
        url: WS_URL,
        complete: () => {}
      })
      if (!task || !task.onOpen) {
        console.warn('[camera] uni.connectSocket 未返回 SocketTask')
        return
      }
      this.socketTask = task
      task.onOpen(() => {
        if (generation !== this.socketGeneration) return
        this.socketOpen = true
        this.cameraError = ''
        this.startStreaming()
      })
      task.onMessage((event) => {
        if (generation !== this.socketGeneration) return
        try {
          const payload = typeof event.data === 'string' ? JSON.parse(event.data) : event.data
          if (payload && payload.type === 'adjust_command') {
            this.adjustResult = payload
            const app = getApp()
            app.globalData = app.globalData || {}
            app.globalData.adjustResult = payload
          }
        } catch (error) {
          console.warn('[camera] WebSocket 消息解析失败', error)
        }
      })
      task.onClose(() => {
        if (generation !== this.socketGeneration) return
        this.socketOpen = false
        this.stopStreaming()
        if (!this.reconnectTimer) {
          this.reconnectTimer = setTimeout(() => {
            this.reconnectTimer = null
            this.connectSocket()
          }, 1500)
        }
      })
      task.onError((error) => {
        if (generation !== this.socketGeneration) return
        this.socketOpen = false
        console.warn('[camera] WebSocket 错误', error)
      })
    },
    startStreaming() {
      if (!this.socketOpen || !this.cameraContext || this.captureTimer) return
      this.capturing = true
      this.captureTimer = setInterval(() => this.captureFrame(), CAPTURE_INTERVAL)
    },
    stopStreaming() {
      this.capturing = false
      this.capturingFrame = false
      if (this.captureTimer) clearInterval(this.captureTimer)
      this.captureTimer = null
    },
    whenCameraIdle(callback) {
      // 等正在进行的 takePhoto 结束，避免和录像/手动拍照抢摄像头。
      const startedAt = Date.now()
      const check = () => {
        if (!this.photoBusy || Date.now() - startedAt > 800) {
          this.photoBusy = false
          callback()
          return
        }
        setTimeout(check, 50)
      }
      check()
    },
    captureFrame() {
      if (!this.socketOpen || !this.cameraContext || this.recording) return
      // takePhoto 回调偶尔会丢失，超过 1.5 秒就视为已结束，避免截图循环永久卡死。
      if (this.capturingFrame && Date.now() - this.captureStartedAt < 1500) return
      this.capturingFrame = true
      this.photoBusy = true
      this.captureStartedAt = Date.now()
      this.cameraContext.takePhoto({
        quality: 'low',
        success: (result) => {
          this.frameCount += 1
          this.sendFrame(result.tempImagePath)
          this.capturingFrame = false
          this.photoBusy = false
        },
        fail: (error) => {
          this.capturingFrame = false
          this.photoBusy = false
          console.warn('[camera] 定时截图失败', error)
        }
      })
    },
    sendFrame(filePath) {
      uni.getFileSystemManager().readFile({
        filePath,
        encoding: 'base64',
        success: (result) => {
          if (this.socketOpen) {
            const payload = JSON.stringify({ type: 'image_frame', data: result.data, timestamp: Date.now() })
            if (payload.length > 900000) {
              console.warn('[camera] 单帧消息过大', payload.length, '字节')
            }
            if (this.socketTask && this.socketTask.send) {
              this.socketTask.send({
                data: payload,
                fail: (error) => console.warn('[camera] 发送帧失败', error)
              })
            }
          }
        },
        fail: (error) => console.warn('[camera] 图片转 base64 失败', error)
      })
    },
    takePhoto() {
      this.tapFeedback()
      if (!this.cameraContext) { this.cameraError = '摄像头尚未准备好'; return }
      if (this.recording) { this.cameraError = '录像中不能拍照，请先停止录像'; return }
      // 手动拍照时先暂停定时推流，等当前这帧拍完再拍。
      const wasStreaming = Boolean(this.captureTimer)
      this.stopStreaming()
      this.whenCameraIdle(() => {
        this.photoBusy = true
        this.cameraContext.takePhoto({
          quality: 'high',
          success: (result) => {
            uni.saveImageToPhotosAlbum({
              filePath: result.tempImagePath,
              success: () => uni.showToast({ title: '已保存到相册', icon: 'success' }),
              fail: () => { this.cameraError = '保存失败，请允许访问手机相册' }
            })
          },
          fail: (error) => {
            console.warn('[camera] 手动拍照失败', error)
            this.cameraError = '拍照失败：' + ((error && error.errMsg) || '请稍后重试')
          },
          complete: () => {
            this.photoBusy = false
            if (wasStreaming && this.socketOpen && !this.recording) this.startStreaming()
          }
        })
      })
    },
    toggleRecording() {
      this.tapFeedback()
      if (!this.cameraContext) { this.cameraError = '摄像头尚未准备好'; return }
      if (this.recording) this.stopRecording()
      else this.startRecording()
    },
    startRecording() {
      this.cameraError = ''
      // 定时截图会占用摄像头，开录前必须先停掉，并等当前帧结束。
      this.stopStreaming()
      this.whenCameraIdle(() => {
        this.cameraContext.startRecord({
          timeout: 30,
          timeoutCallback: (result) => {
            uni.showToast({ title: '录像已自动停止', icon: 'none' })
            this.finishRecording(result)
          },
          success: () => {
            this.recording = true
            this.cameraError = ''
            uni.showToast({ title: '开始录像', icon: 'none' })
          },
          fail: (error) => {
            console.warn('[camera] 开始录像失败', error)
            this.recording = false
            this.cameraError = '无法开始录像：' + ((error && error.errMsg) || '摄像头被占用，请稍后重试')
            this.resumeStreaming()
          }
        })
      })
    },
    stopRecording() {
      this.cameraContext.stopRecord({
        success: (result) => this.finishRecording(result),
        fail: (error) => {
          console.warn('[camera] 停止录像失败', error)
          this.recording = false
          this.cameraError = '停止录像失败：' + ((error && error.errMsg) || '未知错误')
          this.resumeStreaming()
        }
      })
    },
    finishRecording(result) {
      this.recording = false
      const videoPath = result && result.tempVideoPath
      if (videoPath) {
        uni.saveVideoToPhotosAlbum({
          filePath: videoPath,
          success: () => uni.showToast({ title: '录像已保存', icon: 'success' }),
          fail: () => { this.cameraError = '保存录像失败，请允许访问相册' }
        })
      } else {
        this.cameraError = '录像已停止，但没有拿到视频文件'
      }
      this.resumeStreaming()
    },
    resumeStreaming(delay = 400) {
      setTimeout(() => {
        if (this.socketOpen && !this.recording) this.startStreaming()
      }, delay)
    },
    switchCamera() {
      if (this.recording) { this.cameraError = '请先停止录像再切换镜头'; return }
      this.stopStreaming()
      this.devicePosition = this.devicePosition === 'front' ? 'back' : 'front'
      setTimeout(() => { if (this.socketOpen && !this.recording) this.startStreaming() }, 400)
    },
    changeResolution(event) {
      if (this.recording) { this.cameraError = '请先停止录像再调整画质'; return }
      this.resolutionIndex = Number(event.detail.value)
      this.frameSize = this.frameSizeOptions[this.resolutionIndex]
    },
    changeFrameRate() {},
    onCameraError() { this.cameraError = '无法打开摄像头，请在微信设置中允许摄像头权限' },
    tapFeedback() { if (uni.vibrateShort) uni.vibrateShort({ type: 'light' }) }
  }
}
</script>

<style scoped>
.page { position: relative; width: 100%; height: 100vh; overflow: hidden; background: #000; color: #fff; }
.camera { position: absolute; top: 0; left: 0; width: 100%; height: 100%; background: #222; }
.shade { position: absolute; inset: 0; background: linear-gradient(rgba(0,0,0,.4), transparent 25%, transparent 70%, rgba(0,0,0,.75)); pointer-events: none; }
.topbar { position: absolute; top: 70rpx; left: 36rpx; right: 36rpx; display: flex; justify-content: space-between; font-size: 30rpx; }
.fps { color: #b7c7d9; font-size: 24rpx; }
.center-message { position: absolute; top: 50%; left: 50%; width: 78%; transform: translate(-50%, -50%); padding: 28rpx; border-radius: 16rpx; background: rgba(20,20,20,.9); text-align: center; font-size: 28rpx; }
.bottom-panel { position: absolute; left: 28rpx; right: 28rpx; bottom: 50rpx; padding: 22rpx; border-radius: 18rpx; background: rgba(0,0,0,.62); }
.controls { display: flex; gap: 14rpx; align-items: center; margin-bottom: 14rpx; }
.small-action, .select { padding: 8rpx 18rpx; border-radius: 10rpx; background: #fff; color: #111; font-size: 24rpx; }
.select { min-width: 120rpx; text-align: center; }
.status-row { display: flex; align-items: center; gap: 12rpx; font-size: 26rpx; }
.socket { margin-left: auto; color: #aab5c0; font-size: 22rpx; }
.dot { width: 16rpx; height: 16rpx; border-radius: 50%; background: #e54b4d; }.dot.online { background: #36d399; }
.capture-actions { display: flex; justify-content: center; align-items: center; gap: 110rpx; margin-top: 28rpx; }.capture-item { display: flex; flex-direction: column; align-items: center; gap: 12rpx; color: #fff; font-size: 24rpx; }
.photo-button, .video-button { display: flex; align-items: center; justify-content: center; width: 112rpx; height: 112rpx; border-radius: 50%; }.photo-button { background: #fff; }.photo-dot { width: 100%; height: 100%; border-radius: 50%; background: #fff; }.video-button { border: 5rpx solid #fff; background: #e5484d; }.video-mark { width: 100%; height: 100%; border-radius: 50%; background: #e5484d; }.video-button.recording { background: #fff; border-color: #e5484d; }.video-button.recording .video-mark { width: 34rpx; height: 34rpx; border-radius: 7rpx; background: #e5484d; }
</style>
