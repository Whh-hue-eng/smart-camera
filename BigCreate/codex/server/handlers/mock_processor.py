"""Default processor placeholder.

组员3（AI 推理）只需要实现一个同名 process() 函数，接收 jpeg bytes 和
timestamp，返回 dict；其余 WebSocket 传输逻辑不用修改。
"""


def process(jpeg_bytes: bytes, timestamp: int) -> dict:
    """Return a stable adjustment response without doing AI inference."""

    return {"brightness": 1.0, "saturation": 1.0, "note": "mock"}
