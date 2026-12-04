"""WebSocket entry point for the camera frame channel."""

import asyncio
import importlib
import json
import logging
import signal
from dataclasses import dataclass, field
from typing import Any, Optional

import websockets
from websockets.exceptions import ConnectionClosed

from . import config
from .router import dispatch
from .utils.clock import now_ms
from .utils.logger import LOGGER, configure, log_frame


@dataclass(eq=False)
class Session:
    websocket: Any
    last_frame: Optional[bytes] = None
    last_timestamp: Optional[int] = None
    last_active_ms: int = field(default_factory=now_ms)
    processing: bool = False
    processing_task: Optional[asyncio.Task] = None


async def send_json(websocket: Any, payload: dict) -> None:
    await websocket.send(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))


async def process_message(message: dict, session: Session) -> None:
    started = asyncio.get_running_loop().time()
    frame_type = message.get("type", "unknown")
    frame_data = message.get("data", "")
    frame_size = len(frame_data) if isinstance(frame_data, str) else 0
    timestamp = message.get("timestamp")
    try:
        result = await asyncio.wait_for(
            dispatch(message, session), timeout=config.PROCESS_TIMEOUT_S
        )
        response = {"type": "adjust_command", **result}
        response["type"] = "adjust_command"
        # 客户端带了 seq 就原样回传，前端用它丢弃"超时后迟到的旧帧"。
        # 不带 seq 的老客户端行为不变，仍然是合法的 adjust_command。
        seq = message.get("seq")
        if isinstance(seq, int):
            response["seq"] = seq
        await send_json(session.websocket, response)
    except ConnectionClosed:
        # 客户端在回包前关掉了页面/连接，属于正常现象，不当作错误。
        LOGGER.info("client left before response type=%s", frame_type)
        return
    except Exception as exc:  # Keep a bad frame from killing the connection.
        LOGGER.exception("message handler failed type=%s", frame_type)
        try:
            error_payload = {"type": "error", "message": str(exc)}
            seq = message.get("seq")
            if isinstance(seq, int):
                error_payload["seq"] = seq
            await send_json(session.websocket, error_payload)
        except ConnectionClosed:
            return
    finally:
        elapsed_ms = (asyncio.get_running_loop().time() - started) * 1000
        log_frame(
            frame_type,
            frame_size,
            timestamp,
            elapsed_ms,
            getattr(session.websocket, "remote_address", None),
        )
        session.processing = False
        session.processing_task = None


async def handle_client(websocket: Any, sessions: set[Session]) -> None:
    session = Session(websocket=websocket)
    sessions.add(session)
    LOGGER.info("client connected remote=%s", getattr(websocket, "remote_address", None))
    try:
        async for raw in websocket:
            session.last_active_ms = now_ms()
            try:
                if isinstance(raw, bytes):
                    raw = raw.decode("utf-8")
                message = json.loads(raw)
                if not isinstance(message, dict):
                    raise ValueError("message must be a JSON object")
            except (UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
                await send_json(websocket, {"type": "error", "message": str(exc)})
                continue

            if session.processing:
                LOGGER.warning(
                    "dropping frame type=%s while previous frame is processing (MAX_FRAME_QUEUE=%d)",
                    message.get("type", "unknown"),
                    config.MAX_FRAME_QUEUE,
                )
                continue

            session.processing = True
            session.processing_task = asyncio.create_task(process_message(message, session))
    except ConnectionClosed as exc:
        LOGGER.info(
            "client disconnected remote=%s code=%s reason=%r",
            getattr(websocket, "remote_address", None),
            exc.code,
            exc.reason,
        )
    finally:
        if session.processing_task and not session.processing_task.done():
            await asyncio.gather(session.processing_task, return_exceptions=True)
        sessions.discard(session)


def _warmup_processor() -> None:
    """服务启动时预热 AI 模型。

    模型加载约 4 秒、首帧还要付一次编译开销。若留到第一帧，
    用户会先看到一个接近 6 秒的空白画面。mock 模式跳过。
    """

    if config.MOCK_MODE:
        LOGGER.info("MOCK_MODE=True，跳过 AI 预热")
        return

    try:
        module = importlib.import_module(config.PROCESSOR_MODULE)
    except Exception:
        LOGGER.exception("处理器模块加载失败 module=%s", config.PROCESSOR_MODULE)
        return

    warmup = getattr(module, "warmup", None)
    if callable(warmup):
        warmup()


async def run_server() -> None:
    configure(config.LOG_LEVEL)
    sessions: set[Session] = set()
    stop_event = asyncio.Event()

    def request_stop(*_: Any) -> None:
        stop_event.set()

    try:
        signal.signal(signal.SIGINT, request_stop)
        signal.signal(signal.SIGTERM, request_stop)
    except (AttributeError, ValueError):
        pass

    _warmup_processor()

    async def on_connect(websocket: Any, path: Any = None) -> None:
        await handle_client(websocket, sessions)

    servers = []

    # 电脑上的 http 页面继续走 ws://8000，保持原行为不变
    plain = await websockets.serve(
        on_connect, config.HOST, config.PORT, max_size=config.MAX_MESSAGE_BYTES
    )
    servers.append(plain)
    LOGGER.info("WebSocket server on %s:%d (ws)", config.HOST, config.PORT)

    # 手机上的 https 页面必须走 wss://，否则被浏览器按混合内容拦掉
    if config.WSS_ENABLED:
        if not (config.WSS_CERT.is_file() and config.WSS_KEY.is_file()):
            LOGGER.error(
                "WSS 已开启但证书不存在：%s / %s，先运行 python tools\\make_cert.py",
                config.WSS_CERT,
                config.WSS_KEY,
            )
        else:
            import ssl

            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(
                certfile=str(config.WSS_CERT), keyfile=str(config.WSS_KEY)
            )
            tls = await websockets.serve(
                on_connect,
                config.HOST,
                config.WSS_PORT,
                max_size=config.MAX_MESSAGE_BYTES,
                ssl=context,
            )
            servers.append(tls)
            LOGGER.info("WebSocket server on %s:%d (wss)", config.HOST, config.WSS_PORT)

    try:
        await stop_event.wait()
    finally:
        for item in servers:
            item.close()
        for item in servers:
            await item.wait_closed()
        if sessions:
            await asyncio.gather(
                *(session.websocket.close(code=1001, reason="server shutdown") for session in sessions),
                return_exceptions=True,
            )
        LOGGER.info("WebSocket server stopped")


def main() -> None:
    try:
        asyncio.run(run_server())
    except KeyboardInterrupt:
        logging.getLogger("camera_server").info("shutdown requested")


if __name__ == "__main__":
    main()
