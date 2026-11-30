# 摄像头模块改动点说明

本文件只记录摄像头模块（`pages/index/index.vue`、`App.vue`、`manifest.json`）的配置值、运行行为和对外消息契约。

## 一、需要改动的硬编码位置

### 1. WebSocket 地址

- 文件：`pages/index/index.vue` 第 30 行
- 当前值：`const WS_URL = 'ws://127.0.0.1:8000'`
- 联调时：把 `127.0.0.1` 改成运行后端服务电脑的局域网 IP，例如 `ws://192.168.1.23:8000`；端口 `8000` 必须和后端监听端口一致。
- 部署时：将此值改为目标环境实际使用的 WebSocket 地址；微信小程序正式环境还需符合平台的 WebSocket 域名配置要求。
- 代码第 74 行有校验：地址必须匹配 `^wss?://`，否则 `connectSocket` 直接返回，连都不会连。

### 2. 截图间隔

- 文件：`pages/index/index.vue` 第 31 行
- 当前值：`const CAPTURE_INTERVAL = 120`
- 含义：每 120ms 调度一次 `captureFrame()`，约为 8.3 次/秒的调度频率；实际帧率受拍照耗时影响。
- 页面帧率显示按每 1000ms 统计一次成功的定时 `takePhoto` 回调次数（第 60-63、126-128 行），不是设置的目标帧率。

### 3. 定时截图画质

- 文件：`pages/index/index.vue` 第 125 行
- 当前值：`takePhoto({ quality: 'high' })`
- 含义：定时推送所调用的 `takePhoto` 质量参数。手动拍照也在第 153 行使用 `quality: 'high'`，并保存到手机相册。

### 4. 默认镜头方向

- 文件：`pages/index/index.vue` 第 43 行
- 当前值：`devicePosition: 'front'`（前置）
- 页面启动默认使用前置镜头。切换按钮在第 179-182 行将 `devicePosition` 在 `'front'` 与 `'back'` 间切换，并在 250ms 后（仅 WebSocket 已连接时）重启推流。

### 5. 默认分辨率档位

- 文件：`pages/index/index.vue` 第 46 行
- 当前值：`resolutionIndex: 2`、`frameSize: 'large'`。选项及映射在第 44-47 行：`['流畅 480p', '标准 720p', '高清 1080p', '超清 1440p', '极清 2160p']` 对应 `['small', 'medium', 'large', 'large', 'large']`；名称是界面标签，代码没有校验实际像素尺寸。
- 用户选择后由第 184-186 行更新索引和传给 `<camera>` 的 `frameSize`。

### 6. 帧率选项（当前未生效）

- 文件：`pages/index/index.vue` 第 48-49、188 行
- 当前值：`frameRateOptions: [15, 24, 30, 60]`、`frameRateIndex: 2`，页面显示默认 `30 FPS`。
- `changeFrameRate() {}` 是空函数，选择选项不会更新索引或推流频率；定时截图调度仍由第 31 行的 `CAPTURE_INTERVAL = 120` 控制。

### 7. 微信小程序 AppID

- 文件：`manifest.json` 第 52 行
- 当前值：`"mp-weixin": { "appid": "wxf7a3ca686299e7e5", ... }`。目标小程序 AppID 不同时，在此处替换为目标值。
- 第 3 行根节点 `"appid": ""` 与此处的小程序 `appid` 是 manifest 中的两个独立字段；目标平台配置变化时按对应平台核对。

### 8. 域名校验开关

- 文件：`manifest.json` 第 53-55 行
- 当前值：`"setting": { "urlCheck": false }`
- 当前为 `false`。上线部署时按微信小程序域名配置要求设置，并在微信公众平台配置对应的 WebSocket 合法域名。

### 9. 相机权限文案

- 文件：`manifest.json` 第 52 行
- 当前值：`"scope.camera": { "desc": "用于采集日光下的人像画面" }`
- 微信小程序相机权限说明当前为该字符串。`manifest.json` 未配置微信小程序录音权限说明。

### 10. 断线重连间隔

- 文件：`pages/index/index.vue` 第 99-103 行
- 当前值：WebSocket 触发 `onSocketClose` 后延迟 `1500` ms 调用 `connectSocket()`（第 95-103 行）。`onSocketError` 只标记未连接并打印日志（第 105-108 行），不自行安排重连。

## 二、对外消息契约

以下字段名、大小写、结构都已在代码里写死，其他模块对接时必须严格一致。

### 1. 前端 → 后端：`image_frame`

发送位置：`pages/index/index.vue` 第 143 行

```json
{
  "type": "image_frame",
  "data": "<base64 字符串>",
  "timestamp": 1710000000000
}
```

- `type` 固定字符串 `"image_frame"`。
- `data` 是 `uni.getFileSystemManager().readFile` 以 `encoding: 'base64'` 读取的文件内容（第 137-143 行）；代码直接发送读取结果，不添加 `data:image/...;base64,` 前缀，也未在发送前检查图片格式。
- `timestamp` 由 `Date.now()` 生成，单位为毫秒；它在 Base64 文件读取成功并准备发送时生成（第 141-143 行）。
- 发送时机：WebSocket `onSocketOpen` 之后才开始（第 80 行调 `startStreaming`）；没连上不会发。
- 定时器间隔为 120ms。`capturingFrame` 锁只持续到 `takePhoto` 成功或失败回调（第 122-135 行）；成功时先启动异步 `readFile`，再释放锁，因此它不保证 Base64 读取和 WebSocket 发送也逐帧串行。
- `recording` 为 `true` 时 `captureFrame()` 直接返回（第 121-123 行），录像期间暂停定时截图推送。

### 2. 后端 → 前端：`adjust_command`

接收与存储位置：`pages/index/index.vue` 第 82-94 行

```json
{
  "type": "adjust_command",
  "brightness": 1.0,
  "saturation": 1.0,
  "note": "文字提示"
}
```

- `type` 必须是字符串 `"adjust_command"`，前端只在第 85 行判断 `payload.type === 'adjust_command'` 时才存；其他 type 的消息会被直接忽略。
- `brightness`、`saturation`、`note`：协议文档给出的字段及含义分别是亮度系数、饱和度系数和场景文字提示（`communication-protocol.md` 第 33-47 行）。页面按完整对象保存，不单独校验这些字段是否存在或类型是否正确。
- 收到后前端会同时写两处：
  - 页面 data：`this.adjustResult`（第 86 行）
  - 全局：`getApp().globalData.adjustResult`（第 89 行）
- 页面 data 中的 `adjustResult` 初始值在 `pages/index/index.vue` 第 55 行是 `null`。全局变量在 `App.vue` 第 4 行初始化为 `null`，并在 `onLaunch` 第 8 行重置为 `null`；收到 `adjust_command` 前读取时应按 `null` 处理。
- 前端保存的是完整 `payload` 对象；当前页面只判断并处理 `type === 'adjust_command'`，没有读取其他业务字段。

### 3. 前端对异常的处理

- JSON 解析失败：第 91-93 行只 `console.warn`，不断开连接。
- WebSocket 关闭：第 95-104 行自动停止推流，并在 1500ms 后重连。
- WebSocket 报错：第 105-108 行只打日志，不弹窗。

## 三、不要碰的东西

1. `unpackage/dist/`：当前目录内存在 HBuilderX 生成的微信小程序编译文件；源码修改应落在项目源文件，避免手动修改生成产物。
2. `codex` 根目录的 `index.html`、`start_server.py`、`start_server.bat`：属于旧浏览器演示，不属于 `hbuilder/hb/` 小程序摄像头页面。
3. `communication-protocol.md`：记录前端与 WebSocket 服务之间的消息结构；字段名和 `type` 应与页面实际收发保持一致。
