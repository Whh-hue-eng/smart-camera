# 摄像头 WebSocket 通信协议

## 连接地址

连接地址在 `pages/index/index.vue` 顶部的 `WS_URL` 中配置：

```js
const WS_URL = 'ws://127.0.0.1:8000'
```

联调时只修改这一行的地址和端口。手机调试时，地址中的 `127.0.0.1` 应替换为运行 WebSocket 服务电脑的局域网 IP，手机和电脑连接同一 Wi-Fi。

## 前端发送 `image_frame`

页面连接成功后，每约 120ms 串行截取一帧。上一帧完成后才允许下一帧，避免摄像头调用堆积。

```json
{
  "type": "image_frame",
  "data": "base64图片字符串",
  "timestamp": 1710000000000
}
```

字段含义：

- `type`：消息类型，固定为 `image_frame`。
- `data`：截图文件内容的 Base64 字符串，不包含额外字段。
- `timestamp`：发送时的毫秒级时间戳。

## 服务端发送 `adjust_command`

```json
{
  "type": "adjust_command",
  "brightness": 1.0,
  "saturation": 1.0,
  "note": "文字提示"
}
```

字段含义：

- `type`：消息类型，固定为 `adjust_command`。
- `brightness`：亮度调节系数，1 为原始值，大于 1 提亮，小于 1 压暗。
- `saturation`：饱和度调节系数。
- `note`：场景文字提示。

收到后端消息后，完整对象同时保存到页面 `adjustResult` 和全局变量：

```js
getApp().globalData.adjustResult
```

其他模块可以直接读取该全局变量用于滤镜、文字提示或语音播报。
