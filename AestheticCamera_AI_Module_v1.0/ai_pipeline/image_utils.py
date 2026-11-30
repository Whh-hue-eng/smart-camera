import cv2
import numpy as np
from pathlib import Path


class ImageDecodeError(ValueError):
    pass


def decode_jpeg(image_bytes: bytes):
    if not isinstance(image_bytes, (bytes, bytearray)):
        raise ImageDecodeError("输入必须是 JPEG bytes")
    if not image_bytes:
        raise ImageDecodeError("输入图像为空")

    array = np.frombuffer(bytes(image_bytes), dtype=np.uint8)
    image_bgr = cv2.imdecode(array, cv2.IMREAD_COLOR)
    if image_bgr is None or image_bgr.size == 0:
        raise ImageDecodeError("JPEG 解码失败")

    height, width = image_bgr.shape[:2]
    if height < 16 or width < 16:
        raise ImageDecodeError("图像尺寸过小")
    return image_bgr


def resize_long_side(image_bgr, max_side: int):
    height, width = image_bgr.shape[:2]
    longest = max(height, width)
    if longest <= max_side:
        return image_bgr.copy()
    scale = float(max_side) / float(longest)
    resized = cv2.resize(
        image_bgr,
        (max(1, int(width * scale)), max(1, int(height * scale))),
        interpolation=cv2.INTER_AREA,
    )
    return resized


def bgr_to_rgb(image_bgr):
    return cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)


def save_debug_jpeg(image_bgr, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    ok, buffer = cv2.imencode(".jpg", image_bgr)
    if ok:
        path.write_bytes(buffer.tobytes())
