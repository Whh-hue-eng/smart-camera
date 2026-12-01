"""GroundingDINO：按一句话找物体。

YOLO 只能认 COCO 那 80 类，用户说「把衣架去掉」就无能为力。
GroundingDINO 是开放词表的：给一段文字描述，它返回对应的框，
不受类别限制。

分工：
- 常见类别（人/瓶子/杯子…）仍优先走 YOLO，快 30 倍
- YOLO 认不出时，再交给 GroundingDINO 按文字找
"""

import logging
import os
import threading
from pathlib import Path

import numpy as np

LOGGER = logging.getLogger(__name__)

_MODEL_DIR = Path(os.getenv("GROUNDING_DIR", str(Path(__file__).resolve().parent.parent / "models" / "grounding-dino-tiny")))
_MODEL_ID = "IDEA-Research/grounding-dino-tiny"

_lock = threading.Lock()
_processor = None
_model = None
_load_error = None


def _load():
    global _processor, _model, _load_error
    if _model is not None:
        return
    if _load_error is not None:
        raise RuntimeError(_load_error)
    try:
        import torch
        from transformers import AutoModelForZeroShotObjectDetection, AutoProcessor

        # 本地目录是平坦结构（curl 下的），直接读，不联网。
        # local_files_only 能避开 huggingface_hub 的 httpcore 兼容问题。
        local = _MODEL_DIR.exists() and (_MODEL_DIR / "model.safetensors").exists()
        source = str(_MODEL_DIR) if local else _MODEL_ID
        _processor = AutoProcessor.from_pretrained(source, local_files_only=local)
        _model = AutoModelForZeroShotObjectDetection.from_pretrained(source, local_files_only=local)
        _model.to("cuda").eval()
        LOGGER.info("GroundingDINO 加载完成（%s）", source)
    except Exception as exc:
        _load_error = f"GroundingDINO 加载失败：{type(exc).__name__}: {exc}"
        LOGGER.exception(_load_error)
        raise RuntimeError(_load_error) from exc


def detect(image_rgb: np.ndarray, text: str, box_threshold: float = 0.28, text_threshold: float = 0.25):
    """按文字找物体，返回 [{cls, box:[x1,y1,x2,y2], score, area_ratio, center}]。

    文字建议用英文短语（模型的训练语料以英文为主），中文效果会明显下降。
    调用方负责把用户说的中文翻成英文短语。
    """
    import torch
    from PIL import Image

    if not text or not text.strip():
        return []

    with _lock:
        _load()
        img = Image.fromarray(image_rgb)
        # 提示词必须以小写 + 句号结尾，这是该模型的约定格式
        prompt = text.strip().lower()
        if not prompt.endswith("."):
            prompt += "."

        inputs = _processor(images=img, text=prompt, return_tensors="pt").to("cuda")
        with torch.no_grad():
            outputs = _model(**inputs)

        h, w = image_rgb.shape[:2]
        # transformers 4.5x 把这个参数从 box_threshold 改名为 threshold，
        # 传旧名字会直接 TypeError，导致 GroundingDINO 每次都静默失败。
        try:
            result = _processor.post_process_grounded_object_detection(
                outputs, inputs.input_ids,
                threshold=box_threshold,
                text_threshold=text_threshold,
                target_sizes=[(h, w)],
            )[0]
        except TypeError:
            # 老版本仍用 box_threshold
            result = _processor.post_process_grounded_object_detection(
                outputs, inputs.input_ids,
                box_threshold=box_threshold,
                text_threshold=text_threshold,
                target_sizes=[(h, w)],
            )[0]

    dets = []
    for box, score, label in zip(result["boxes"], result["scores"], result["labels"]):
        x1, y1, x2, y2 = [float(v) for v in box.tolist()]
        bw, bh = max(1.0, x2 - x1), max(1.0, y2 - y1)
        dets.append({
            "cls": str(label),
            "box": [x1, y1, x2, y2],
            "score": round(float(score), 3),
            "area_ratio": round(bw * bh / (w * h), 4),
            "center": [round((x1 + x2) / 2 / w, 4), round((y1 + y2) / 2 / h, 4)],
        })

    dets.sort(key=lambda d: d["area_ratio"], reverse=True)
    LOGGER.info("GroundingDINO | %r | 命中 %d 个", text, len(dets))
    return dets


def info():
    import torch
    return {
        "model_dir": str(_MODEL_DIR),
        "loaded": _model is not None,
        "load_error": _load_error,
        "vram_allocated_gb": round(torch.cuda.memory_allocated() / 1024**3, 2)
        if torch.cuda.is_available() else 0,
    }
