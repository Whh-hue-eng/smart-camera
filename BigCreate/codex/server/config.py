"""Central configuration for the camera WebSocket backend."""

import os
from pathlib import Path

HOST = "0.0.0.0"
PORT = 8000

# --- WSS（给 https 页面用）---
# 浏览器禁止 https 页面连接 ws://（混合内容），所以手机走 https 时必须用 wss://。
# 开启后 8000（ws）和 8444（wss）同时监听，电脑和手机各用各的，互不影响。
WSS_ENABLED = os.environ.get("CAMERA_WSS", "") == "1"
WSS_PORT = int(os.environ.get("CAMERA_WSS_PORT") or 8444)
CERT_DIR = Path(__file__).resolve().parent.parent / "certs"
WSS_CERT = Path(os.environ.get("CAMERA_WSS_CERT") or (CERT_DIR / "server.crt"))
WSS_KEY = Path(os.environ.get("CAMERA_WSS_KEY") or (CERT_DIR / "server.key"))

# The client produces one frame approximately every 120 ms.
CAPTURE_INTERVAL_MS = 120
MAX_FRAME_QUEUE = 1

# 单条 WebSocket 消息上限（字节）。websockets 默认只有 1 MiB，
# 手机 1080p 原图转 Base64 后会超过它，服务端会用 1009 直接断开连接。
# 客户端仍应压缩帧；这里只是一个放大后的保护上限。
MAX_MESSAGE_BYTES = 4 * 1024 * 1024

LOG_LEVEL = "INFO"

# 关闭 mock，改由 server.handlers.processor 调用真实 AI 模块。
# 改回 True 即可在无 GPU 的机器上只测传输链路。
MOCK_MODE = False
PROCESSOR_MODULE = "server.handlers.processor"

# 单帧处理超时（秒）。实测正常帧 1.1~2.3 秒，这里只是死锁安全网：
# 超时后本轮返回 error 并释放会话，避免通道被一帧卡死。
# 注意 websockets 会丢弃处理期间到达的新帧（MAX_FRAME_QUEUE=1），
# 所以超时不会造成请求堆积。
PROCESS_TIMEOUT_S = 15.0

# Keep this False by default so a long-running camera session cannot fill the disk.
SAVE_FRAMES = False
SAVED_FRAMES_DIR = Path(__file__).resolve().parent / "saved_frames"

# Keep HOST at 0.0.0.0 for device testing. The phone only needs the computer's
# LAN IP in the frontend WS_URL; this backend line does not change.
