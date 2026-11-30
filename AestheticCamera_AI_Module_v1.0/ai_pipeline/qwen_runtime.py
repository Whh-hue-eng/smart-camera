import logging
import threading
import time

import numpy as np
import torch
from PIL import Image
from transformers import AutoProcessor, Qwen3VLForConditionalGeneration

from .config import (
    MODEL_ATTN_IMPLEMENTATION,
    MODEL_DIR,
    MODEL_ENABLED,
    MODEL_DEVICE,
    MODEL_MAX_SIDE,
    MODEL_MAX_NEW_TOKENS,
    MODEL_OOM_FALLBACK_SIDE,
    MODEL_TORCH_DTYPE,
)
from .image_utils import resize_long_side, bgr_to_rgb

LOGGER = logging.getLogger(__name__)

_LOCK = threading.Lock()
_MODEL = None
_PROCESSOR = None
_LOAD_ERROR = None
_LOAD_SECONDS = None
_DEVICE = "cpu"

# 预热用的极短提示，只要能让模型完整走一遍生成流程即可。
_WARMUP_PROMPT = (
    "只输出一个合法 JSON，不要解释："
    '{"brightness": 1.0, "saturation": 1.0, "note": "保持当前画面"}'
)


def _dtype():
    value = MODEL_TORCH_DTYPE.lower()
    if value == "float16":
        return torch.float16
    if value == "bfloat16":
        return torch.bfloat16
    return torch.float32


def _resolve_device():
    """支持 auto：有 CUDA 就用 CUDA，否则退回 CPU。"""
    value = (MODEL_DEVICE or "cpu").strip().lower()
    if value == "auto":
        return "cuda" if torch.cuda.is_available() else "cpu"
    if value.startswith("cuda") and not torch.cuda.is_available():
        LOGGER.warning("配置要求 %s，但当前 CUDA 不可用，自动回退到 CPU", value)
        return "cpu"
    return value


def _vram_text():
    if not (_DEVICE.startswith("cuda") and torch.cuda.is_available()):
        return ""
    allocated = torch.cuda.memory_allocated() / 1024 ** 3
    reserved = torch.cuda.memory_reserved() / 1024 ** 3
    total = torch.cuda.get_device_properties(0).total_memory / 1024 ** 3
    return f" vram={allocated:.2f}/{reserved:.2f}/{total:.2f}GB"


def _load():
    global _MODEL, _PROCESSOR, _LOAD_ERROR, _LOAD_SECONDS, _DEVICE
    if not MODEL_ENABLED:
        return False
    if _LOAD_ERROR is not None:
        return False
    if _MODEL is not None and _PROCESSOR is not None:
        return True

    with _LOCK:
        if _MODEL is not None and _PROCESSOR is not None:
            return True
        started = time.perf_counter()
        try:
            if not MODEL_DIR.exists():
                raise FileNotFoundError(f"模型目录不存在：{MODEL_DIR}")

            _DEVICE = _resolve_device()
            dtype = _dtype()
            _PROCESSOR = AutoProcessor.from_pretrained(
                str(MODEL_DIR), local_files_only=True
            )

            load_kwargs = {"local_files_only": True}
            attn = (MODEL_ATTN_IMPLEMENTATION or "").strip()
            if attn:
                load_kwargs["attn_implementation"] = attn

            try:
                _MODEL = Qwen3VLForConditionalGeneration.from_pretrained(
                    str(MODEL_DIR), dtype=dtype, **load_kwargs
                )
            except TypeError:
                # 旧版 transformers 只认 torch_dtype
                _MODEL = Qwen3VLForConditionalGeneration.from_pretrained(
                    str(MODEL_DIR), torch_dtype=dtype, **load_kwargs
                )

            _MODEL.to(_DEVICE)
            _MODEL.eval()
            _LOAD_SECONDS = time.perf_counter() - started
            LOGGER.info(
                "qwen loaded device=%s dtype=%s attn=%s load_s=%.2f%s",
                _DEVICE,
                MODEL_TORCH_DTYPE,
                attn or "default",
                _LOAD_SECONDS,
                _vram_text(),
            )
            return True
        except Exception as exc:
            _LOAD_ERROR = f"{type(exc).__name__}: {exc}"
            LOGGER.exception("qwen load failed")
            return False


def get_load_error():
    return _LOAD_ERROR


def get_runtime_info():
    # 尚未加载时用配置推导出的设备，避免报告里显示误导性的占位值
    device = _DEVICE if _MODEL is not None else _resolve_device()
    return {
        "enabled": MODEL_ENABLED,
        "loaded": _MODEL is not None and _PROCESSOR is not None,
        "device": device,
        "dtype": MODEL_TORCH_DTYPE,
        "attn": MODEL_ATTN_IMPLEMENTATION,
        "max_side": MODEL_MAX_SIDE,
        "max_new_tokens": MODEL_MAX_NEW_TOKENS,
        "load_seconds": None if _LOAD_SECONDS is None else round(_LOAD_SECONDS, 2),
        "load_error": _LOAD_ERROR,
    }


def _run_once(image_bgr, prompt, max_side, max_new_tokens):
    image_bgr = resize_long_side(image_bgr, max_side)
    image = Image.fromarray(bgr_to_rgb(image_bgr)).convert("RGB")

    messages = [
        {
            "role": "user",
            "content": [
                {"type": "image", "image": image},
                {"type": "text", "text": prompt},
            ],
        }
    ]
    text = _PROCESSOR.apply_chat_template(
        messages, tokenize=False, add_generation_prompt=True
    )
    inputs = _PROCESSOR(text=[text], images=[image], return_tensors="pt")
    inputs = {
        key: value.to(_DEVICE) if hasattr(value, "to") else value
        for key, value in inputs.items()
    }
    prompt_tokens = int(inputs["input_ids"].shape[1])

    started = time.perf_counter()
    with torch.inference_mode():
        output = _MODEL.generate(
            **inputs,
            max_new_tokens=max_new_tokens,
            do_sample=False,
        )
    if _DEVICE.startswith("cuda"):
        torch.cuda.synchronize()
    elapsed = time.perf_counter() - started

    generated = output[:, prompt_tokens:]
    new_tokens = int(generated.shape[1])
    decoded = _PROCESSOR.batch_decode(generated, skip_special_tokens=True)[0]

    LOGGER.info(
        "qwen infer device=%s side=%s prompt_tokens=%s new_tokens=%s elapsed_ms=%.0f tok_per_s=%.1f%s",
        _DEVICE,
        max_side,
        prompt_tokens,
        new_tokens,
        elapsed * 1000.0,
        (new_tokens / elapsed) if elapsed > 0 else 0.0,
        _vram_text(),
    )
    return decoded


def generate_text(image_bgr, prompt, max_side=None):
    """
    max_side 为空时用全局 MODEL_MAX_SIDE（384，约 1.4 秒）。
    需要更细的语义判断（例如判断暗照是否为刻意创作）时可传 768，
    实测细节识别明显更好，代价是单帧约 2.5 秒。
    """
    if not _load():
        raise RuntimeError(_LOAD_ERROR or "Qwen3-VL-2B 未启用或加载失败")

    side = int(max_side or MODEL_MAX_SIDE)
    try:
        return _run_once(image_bgr, prompt, side, MODEL_MAX_NEW_TOKENS)
    except torch.cuda.OutOfMemoryError:
        if not _DEVICE.startswith("cuda"):
            raise
        torch.cuda.empty_cache()
        if MODEL_OOM_FALLBACK_SIDE >= side:
            raise
        LOGGER.warning(
            "显存不足，输入边长从 %s 降到 %s 重试一次",
            side,
            MODEL_OOM_FALLBACK_SIDE,
        )
        return _run_once(
            image_bgr, prompt, MODEL_OOM_FALLBACK_SIDE, MODEL_MAX_NEW_TOKENS
        )


def warmup(rounds=1):
    """
    预热：把 CUDA 上下文初始化、kernel 首次编译、显存分配这些一次性开销
    提前在服务启动阶段付掉，避免让用户的第一帧承担。
    """
    if not MODEL_ENABLED:
        return False
    if not _load():
        return False

    rounds = max(1, int(rounds))
    dummy = np.full((MODEL_MAX_SIDE, MODEL_MAX_SIDE, 3), 128, dtype=np.uint8)
    started = time.perf_counter()
    try:
        for _ in range(rounds):
            _run_once(dummy, _WARMUP_PROMPT, MODEL_MAX_SIDE, 8)
    except Exception:
        LOGGER.exception("warmup failed")
        return False
    LOGGER.info("warmup done rounds=%s cost_s=%.2f", rounds, time.perf_counter() - started)
    return True
