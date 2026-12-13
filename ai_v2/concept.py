"""SAM 3：按一句简短描述，直接找出物体并给出精确轮廓。

与原来「检测模型给出方框 → SAM2 照方框描轮廓」的两步相比，这里一步完成：
    输入一段英文短语（如 umbrella、black umbrella），
    输出画面里每个匹配物体的精确轮廓（掩码）和匹配度。

分工：
- 第一级仍是 YOLO：认常见的 80 类，最快
- 第二级是本模块：YOLO 没找到时，按描述直接找，并能理解「黑色的雨伞」这类说法
- 本模块也没有结果时，再退回 GroundingDINO + SAM2

模型的已知局限（来自官方说明）：不常见或被遮挡的物体可能找不到；
只认简短的名词短语，较长的描述需要先由指令理解模型提炼成短语。
"""

import logging
import os
import threading
import time
from pathlib import Path

import numpy as np

LOGGER = logging.getLogger(__name__)

_DEFAULT_DIR = Path(__file__).resolve().parent.parent / "models" / "sam3"
MODEL_DIR = Path(os.getenv("SAM3_DIR", str(_DEFAULT_DIR)))

# 实测中，画面里没有该物体时偶尔会给出一块极小的区域（匹配度 0.6 左右），
# 所以除了匹配度，还要求面积至少占画面 0.5%
MIN_SCORE = 0.5
MIN_AREA_RATIO = 0.005

_lock = threading.Lock()
_model = None
_processor = None
_load_error = None


def available() -> bool:
    """权重文件在、且没有加载失败过，才算可用。"""
    return (
        _load_error is None
        and (MODEL_DIR / "config.json").exists()
        and (MODEL_DIR / "model.safetensors").exists()
    )


def _load():
    global _model, _processor, _load_error
    if _model is not None:
        return
    if _load_error is not None:
        raise RuntimeError(_load_error)
    try:
        import torch
        from transformers import Sam3Model, Sam3Processor

        t0 = time.time()
        _processor = Sam3Processor.from_pretrained(str(MODEL_DIR), local_files_only=True)
        _model = Sam3Model.from_pretrained(str(MODEL_DIR), dtype=torch.bfloat16, local_files_only=True)
        _model.to("cuda").eval()
        LOGGER.info("SAM 3 加载完成，耗时 %.1f 秒", time.time() - t0)
    except Exception as exc:
        _model = None
        _load_error = f"SAM 3 加载失败：{type(exc).__name__}: {exc}"
        LOGGER.exception(_load_error)
        raise RuntimeError(_load_error) from exc


def detect(image_rgb: np.ndarray, text: str, min_score: float = MIN_SCORE):
    """按描述找物体，返回 [{box, score, area_ratio, center, mask}]，按面积从大到小。

    mask 是与原图同尺寸的布尔数组（True 表示属于该物体），可以直接用于修图。
    画面里没有符合条件的物体时返回空列表。
    """
    import torch

    from PIL import Image

    if not text or not text.strip():
        return []

    h, w = image_rgb.shape[:2]
    with _lock:
        _load()
        inputs = _processor(images=Image.fromarray(image_rgb), text=text.strip(), return_tensors="pt").to("cuda")
        with torch.no_grad(), torch.autocast("cuda", dtype=torch.bfloat16):
            outputs = _model(**inputs)
        result = _processor.post_process_instance_segmentation(
            outputs,
            threshold=min_score,
            mask_threshold=0.5,
            target_sizes=[(h, w)],
        )[0]

    out = []
    for box, score, mask in zip(result["boxes"], result["scores"], result["masks"]):
        m = mask.cpu().numpy().astype(bool)
        ratio = float(m.mean())
        if ratio < MIN_AREA_RATIO:
            continue
        x1, y1, x2, y2 = [float(v) for v in box.tolist()]
        out.append({
            "box": [x1, y1, x2, y2],
            "score": round(float(score), 3),
            "area_ratio": round(ratio, 4),
            "center": [round((x1 + x2) / 2 / w, 4), round((y1 + y2) / 2 / h, 4)],
            "mask": m,
        })

    out.sort(key=lambda d: d["area_ratio"], reverse=True)
    LOGGER.info("SAM 3 | %r | 命中 %d 个", text, len(out))
    return out


def info():
    return {
        "model_dir": str(MODEL_DIR),
        "available": available(),
        "loaded": _model is not None,
        "load_error": _load_error,
    }
