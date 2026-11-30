"""SAM2 分割：给一个点，分出那个位置的物体。

用 transformers 的 Sam2Model 而不是官方 sam2 包，原因：
从魔搭下的是 HF 格式（config.json + safetensors），官方包要 .pt，
用 transformers 不需要转换，也不用额外装依赖。
"""

import logging
import os
import threading
from pathlib import Path

import numpy as np

LOGGER = logging.getLogger(__name__)

_DEFAULT_DIR = Path(__file__).resolve().parent.parent / "models" / "sam2-hiera-large"
MODEL_DIR = Path(os.getenv("SAM2_MODEL_DIR", str(_DEFAULT_DIR)))

_lock = threading.Lock()
_model = None
_processor = None
_load_error = None


def _load():
    global _model, _processor, _load_error
    if _model is not None:
        return
    if _load_error is not None:
        raise RuntimeError(_load_error)

    import torch
    from transformers import Sam2Model, Sam2Processor

    if not MODEL_DIR.exists():
        _load_error = f"SAM2 目录不存在：{MODEL_DIR}"
        raise RuntimeError(_load_error)

    try:
        _processor = Sam2Processor.from_pretrained(str(MODEL_DIR))
        _model = Sam2Model.from_pretrained(str(MODEL_DIR), dtype="float16").to("cuda").eval()
        LOGGER.info("SAM2 加载完成")
    except Exception as exc:
        _load_error = f"SAM2 加载失败：{type(exc).__name__}: {exc}"
        LOGGER.exception(_load_error)
        raise RuntimeError(_load_error) from exc


def segment_at_point(image_rgb: np.ndarray, x: float, y: float, positive: bool = True) -> np.ndarray:
    """在图像上点一下，返回该处物体的布尔掩码。

    参数
    ----
    image_rgb : HxWx3 的 RGB 数组
    x, y      : 像素坐标（不是归一化）
    positive  : True 表示「要选中的东西」，False 表示「排除」

    返回
    ----
    HxW 的 bool 数组，True 表示属于该物体
    """
    import torch
    from PIL import Image

    h, w = image_rgb.shape[:2]
    x = float(np.clip(x, 0, w - 1))
    y = float(np.clip(y, 0, h - 1))

    with _lock:
        _load()
        image = Image.fromarray(image_rgb)

        # input_points 的形状是 [batch, 点组, 点, 坐标]
        inputs = _processor(
            images=image,
            input_points=[[[[x, y]]]],
            input_labels=[[[1 if positive else 0]]],
            return_tensors="pt",
        ).to("cuda")

        with torch.no_grad():
            outputs = _model(**inputs, multimask_output=True)

        # post_process_masks 会还原到原图尺寸
        masks = _processor.post_process_masks(
            outputs.pred_masks.cpu(), inputs["original_sizes"].cpu()
        )[0]

    # 输出形状 [batch, num_masks, H, W]，取第一张、分数最高的那个
    arr = masks[0].numpy() > 0
    if arr.ndim == 3:
        # SAM2 一次返回 3 个候选（常见是「局部 / 整体 / 更大范围」）。
        # 之前取「第一个有效候选」，结果常常拿到局部（比如只是一张脸），
        # 反相后把脸当背景糊掉了。这里改成取「面积最大的有效候选」，
        # 那通常才是一个完整的目标。
        areas = arr.reshape(arr.shape[0], -1).sum(axis=1)
        valid = np.where((areas > 0.0005 * h * w) & (areas < 0.95 * h * w))[0]
        idx = int(valid[np.argmax(areas[valid])]) if len(valid) else int(np.argmax(areas))
        arr = arr[idx]

    LOGGER.info("分割完成：面积占比 %.1f%%", 100.0 * arr.sum() / (h * w))
    return arr


def segment_in_box(image_rgb: np.ndarray, box) -> np.ndarray:
    """用一个矩形框做提示，分出框内的物体。

    比给一个点更准——尤其是人物的四肢可能伸出框外、
    或者框内有多个人时，点会指错。
    """
    import torch
    from PIL import Image

    h, w = image_rgb.shape[:2]
    x1, y1, x2, y2 = [float(v) for v in box]
    # 稍微外扩 3%，给头部和脚留点余量
    pad_x, pad_y = (x2 - x1) * 0.03, (y2 - y1) * 0.03
    x1 = max(0.0, x1 - pad_x)
    y1 = max(0.0, y1 - pad_y)
    x2 = min(float(w - 1), x2 + pad_x)
    y2 = min(float(h - 1), y2 + pad_y)

    with _lock:
        _load()
        image = Image.fromarray(image_rgb)
        inputs = _processor(
            images=image,
            input_boxes=[[[x1, y1, x2, y2]]],
            return_tensors="pt",
        ).to("cuda")
        with torch.no_grad():
            outputs = _model(**inputs, multimask_output=True)
        masks = _processor.post_process_masks(
            outputs.pred_masks.cpu(), inputs["original_sizes"].cpu()
        )[0]

    arr = masks[0].numpy() > 0
    if arr.ndim == 3:
        # 同上：取面积最大的有效候选，避免拿到局部（如只有一张脸）
        areas = arr.reshape(arr.shape[0], -1).sum(axis=1)
        valid = np.where((areas > 0.0005 * h * w) & (areas < 0.95 * h * w))[0]
        idx = int(valid[np.argmax(areas[valid])]) if len(valid) else int(np.argmax(areas))
        arr = arr[idx]
    return arr


def mask_to_pil(mask: np.ndarray):
    """转成 SDXL 需要的掩码图：白色=重绘区域，黑色=保留。"""
    from PIL import Image
    return Image.fromarray((mask.astype(np.uint8) * 255), mode="L")


def info():
    return {"model_dir": str(MODEL_DIR), "loaded": _model is not None, "load_error": _load_error}
