"""LaMa：专门用来「抹掉东西」的模型。

和 SDXL 的根本区别：
- SDXL 是「按提示画一块新内容」，能画花盆、能画猫，但对「延续周围的墙皮纹理」
  这种任务反而不如专门的模型稳。
- LaMa 训练目标只有一个：把洞填成和周围一致的纹理。
  所以速度快（0.5 秒）、纹理连贯、不留轮廓残影。

分工：remove 走 LaMa，replace / add / recolor 仍走 SDXL。
"""

import logging
import threading

import numpy as np

LOGGER = logging.getLogger(__name__)

_lock = threading.Lock()
_model = None
_load_error = None


def available() -> bool:
    """检查依赖装没装，没装就返回 False 而不是抛异常。"""
    try:
        import simple_lama_inpainting  # noqa: F401
        return True
    except Exception:
        return False


def _load():
    global _model, _load_error
    if _model is not None:
        return
    if _load_error is not None:
        raise RuntimeError(_load_error)
    try:
        from simple_lama_inpainting import SimpleLama

        _model = SimpleLama()
        LOGGER.info("LaMa 加载完成")
    except Exception as exc:
        _load_error = f"LaMa 加载失败：{type(exc).__name__}: {exc}"
        LOGGER.exception(_load_error)
        raise RuntimeError(_load_error) from exc


def run(image_rgb: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """抹掉掩码区域，用周围纹理填回去。

    image_rgb : HxWx3 uint8
    mask      : HxW bool，True 表示要抹掉
    """
    from PIL import Image

    with _lock:
        _load()
        img = Image.fromarray(image_rgb)
        m = Image.fromarray((mask.astype(np.uint8) * 255), "L").convert("L")
        out = _model(img, m)

    # 这个库内部会把图片补齐到 8 的倍数，某些尺寸下返回的结果没有裁回原尺寸，
    # 结果与原图尺寸对不上会报错，并被当成「LaMa 失败」而退回 SDXL。
    # 这里统一缩回原尺寸，保证逐像素对得上。
    if out.size != img.size:
        out = out.resize(img.size, Image.LANCZOS)
    arr = np.array(out)
    if arr.ndim == 3 and arr.shape[2] == 4:
        arr = arr[:, :, :3]
    return arr


def info():
    return {
        "available": available(),
        "loaded": _model is not None,
        "load_error": _load_error,
    }


def warmup():
    try:
        dummy = np.full((256, 256, 3), 128, dtype=np.uint8)
        m = np.zeros((256, 256), dtype=bool)
        m[100:150, 100:150] = True
        run(dummy, m)
        return True
    except Exception as exc:
        LOGGER.warning("LaMa 预热失败：%s", exc)
        return False
