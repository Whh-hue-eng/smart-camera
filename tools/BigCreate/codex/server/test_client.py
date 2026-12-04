"""模拟客户端：向 WebSocket 服务端发送一张图片并检查返回结果。

在项目根目录 codex 下运行：
    .venv\\Scripts\\python.exe -m server.test_client --image 路径
"""

import argparse
import asyncio
import base64
import json
import time
from pathlib import Path

import websockets

DEFAULT_URL = "ws://127.0.0.1:8000"
# 服务端 MAX_MESSAGE_BYTES 是 4 MB，这里留一点余量。
# 太小的限制会让"拿手机原图测试"直接失败，看起来像融合出了问题。
MAX_MESSAGE_BYTES = 3_500_000
REQUIRED_FIELDS = ("brightness", "saturation", "note")


def build_payload(image_path: Path) -> dict:
    """读取本地图片，按 image_frame 协议组装消息。"""
    raw = image_path.read_bytes()
    if not raw:
        raise ValueError(f"图片为空：{image_path}")

    data = base64.b64encode(raw).decode("ascii")
    payload = {
        "type": "image_frame",
        "data": data,
        "timestamp": int(time.time() * 1000),
    }
    message_size = len(json.dumps(payload).encode("utf-8"))
    if message_size > MAX_MESSAGE_BYTES:
        raise ValueError(
            f"消息 {message_size} 字节，超过 {MAX_MESSAGE_BYTES} 字节；"
            "请先在手机端压缩图片"
        )
    return payload


async def send_once(url: str, image_path: Path, timeout: float) -> dict:
    """连接服务端，发送一帧，等待一条回复。"""
    payload = build_payload(image_path)
    async with websockets.connect(
        url, open_timeout=timeout, close_timeout=timeout
    ) as ws:
        await ws.send(json.dumps(payload, ensure_ascii=False))
        raw_reply = await asyncio.wait_for(ws.recv(), timeout=timeout)

    try:
        return json.loads(raw_reply)
    except json.JSONDecodeError as exc:
        raise ValueError(f"服务端返回的不是 JSON：{raw_reply!r}") from exc


def validate(reply: dict) -> None:
    """检查服务端返回值是否符合 adjust_command 协议。"""
    if reply.get("type") != "adjust_command":
        raise ValueError(f"返回 type 不是 adjust_command：{reply}")
    for field in REQUIRED_FIELDS:
        if field not in reply:
            raise ValueError(f"返回缺少字段 {field}：{reply}")
    if not isinstance(reply["brightness"], (int, float)):
        raise ValueError("brightness 不是数字")
    if not isinstance(reply["saturation"], (int, float)):
        raise ValueError("saturation 不是数字")
    if not isinstance(reply["note"], str):
        raise ValueError("note 不是字符串")


def main() -> int:
    parser = argparse.ArgumentParser(description="WebSocket 图片帧测试客户端")
    parser.add_argument("--image", required=True, help="本地图片路径，例如 test.jpg")
    parser.add_argument(
        "--url", default=DEFAULT_URL, help=f"服务端地址，默认 {DEFAULT_URL}"
    )
    parser.add_argument(
        "--timeout", type=float, default=10.0, help="连接和等待回包的秒数"
    )
    args = parser.parse_args()

    image_path = Path(args.image)
    if not image_path.is_file():
        print(f"[FAIL] 图片不存在：{image_path}")
        return 1

    try:
        reply = asyncio.run(send_once(args.url, image_path, args.timeout))
        validate(reply)
    except Exception as exc:
        print(f"[FAIL] {type(exc).__name__}: {exc}")
        return 1

    print(json.dumps(reply, ensure_ascii=False, indent=2))
    print("[OK] 收到合法的 adjust_command")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
