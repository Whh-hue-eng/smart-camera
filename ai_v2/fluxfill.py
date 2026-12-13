"""FLUX.1-Fill-dev（FP8）：大面积 / 复杂背景的填补引擎。

与 LaMa 的分工：
- LaMa 只延续周围纹理，适合小面积、简单背景，速度快、无编造；
- FLUX 会结合整张图的内容重新绘制选中区域，适合大面积和复杂背景，
  也能承担「换成别的」「加上东西」这类生成式编辑。

资源策略：权重全部存放在本地 models/flux-fill/，只在第一次用到时加载；
加载后用 torchao 把 transformer 和 T5 文本编码器保持为 FP8（权重约 12GB + 5GB），
并开启组件级 CPU offload——同一时刻只有一个组件在显卡上，避免与其余模型挤爆显存。

注意：生成式模型画的是「看起来合理的内容」，不是被遮挡的真实背景。
"""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

import numpy as np

LOGGER = logging.getLogger("camera.fluxfill")

MODEL_DIR = Path(__file__).resolve().parent.parent / "models" / "flux-fill"
TRANSFORMER_FP8 = MODEL_DIR / "FLUX.1-Fill-dev_fp8.safetensors"
T5_FP8 = MODEL_DIR / "t5xxl_fp8_e4m3fn.safetensors"
DIFFUSERS_DIR = MODEL_DIR / "diffusers"

_lock = threading.Lock()
_load_lock = threading.Lock()
_pipe = None
_load_error: str | None = None
_last_vram_gb = 0.0
_last_elapsed = 0.0

# 运行参数：fill-dev 是蒸馏模型，guidance_scale 用官方推荐的 30
NUM_STEPS = 28
GUIDANCE_SCALE = 30.0
MAX_SIDE = 1024  # 输入最长边，超过先缩小，最后再把结果贴回原图


def available() -> bool:
    return TRANSFORMER_FP8.exists() and T5_FP8.exists() and (DIFFUSERS_DIR / "vae" / "config.json").exists()


def _read_fp8_as_bf16(path: Path):
    """把 ComfyUI 的 FP8 权重读成 bf16 张量（该文件没有 scale，直接转即可）。"""
    import torch
    from safetensors import safe_open

    state = {}
    with safe_open(str(path), framework="pt", device="cpu") as f:
        for key in f.keys():
            state[key] = f.get_tensor(key).to(torch.bfloat16)
    return state


def _load():
    """加载入口：预热和真实请求可能同时到达，加锁防止加载两遍。"""
    global _pipe
    if _pipe is not None:
        return _pipe
    with _load_lock:
        return _load_once()


def _load_once():
    global _pipe
    if _pipe is not None:
        return _pipe

    import torch
    from diffusers import (
        AutoencoderKL,
        FlowMatchEulerDiscreteScheduler,
        FluxFillPipeline,
        FluxTransformer2DModel,
    )
    from transformers import CLIPTextModel, CLIPTokenizer, T5EncoderModel, T5TokenizerFast

    t0 = time.time()
    dtype = torch.bfloat16

    LOGGER.info("FLUX Fill：加载 VAE / CLIP / 分词器")
    vae = AutoencoderKL.from_pretrained(DIFFUSERS_DIR / "vae", torch_dtype=dtype)
    text_encoder = CLIPTextModel.from_pretrained(DIFFUSERS_DIR / "text_encoder", torch_dtype=dtype)
    tokenizer = CLIPTokenizer.from_pretrained(DIFFUSERS_DIR / "tokenizer")
    tokenizer_2 = T5TokenizerFast.from_pretrained(DIFFUSERS_DIR / "tokenizer_2")
    scheduler = FlowMatchEulerDiscreteScheduler.from_pretrained(DIFFUSERS_DIR / "scheduler")

    LOGGER.info("FLUX Fill：加载 T5 文本编码器（FP8 → bf16）")
    from transformers import T5Config

    t5 = T5EncoderModel(T5Config.from_pretrained(DIFFUSERS_DIR / "text_encoder_2")).to(dtype)
    t5_state = _read_fp8_as_bf16(T5_FP8)
    missing, unexpected = t5.load_state_dict(t5_state, strict=False)
    # shared.weight 与 encoder.embed_tokens.weight 是同一组权重，多出来一个是正常的
    unexpected = [k for k in unexpected if k != "shared.weight"]
    missing = [k for k in missing if k != "shared.weight"]
    if missing:
        raise RuntimeError(f"T5 缺权重：{missing[:8]}")
    if unexpected:
        LOGGER.warning("T5 有未用到的权重：%s", unexpected[:5])
    del t5_state

    LOGGER.info("FLUX Fill：加载 transformer（FP8，diffusers 自带格式转换）")
    transformer = FluxTransformer2DModel.from_single_file(
        str(TRANSFORMER_FP8),
        config=str(DIFFUSERS_DIR / "transformer"),
        torch_dtype=dtype,
        local_files_only=True,
    )

    # 权重量化为 FP8：显存占用减半，计算时按算子反量化
    from torchao.quantization import Float8WeightOnlyConfig, quantize_

    LOGGER.info("FLUX Fill：量化 transformer 与 T5 为 FP8")
    quantize_(transformer, Float8WeightOnlyConfig())
    quantize_(t5, Float8WeightOnlyConfig())

    pipe = FluxFillPipeline(
        scheduler=scheduler,
        vae=vae,
        text_encoder=text_encoder,
        tokenizer=tokenizer,
        text_encoder_2=t5,
        tokenizer_2=tokenizer_2,
        transformer=transformer,
    )
    pipe.set_progress_bar_config(disable=True)
    # 组件级 offload：同一时刻只有一个组件在显卡上
    pipe.enable_model_cpu_offload()
    _pipe = pipe
    LOGGER.info("FLUX Fill 加载完成，耗时 %.1f 秒", time.time() - t0)
    return _pipe


def run(img: np.ndarray, mask: np.ndarray, prompt: str = "", steps: int = NUM_STEPS) -> np.ndarray:
    """对外入口：负责显存调度与加锁，具体绘制在 _run 里。

    FLUX 运行时峰值约 14 GB，而系统里其余模型常驻约 10 GB，直接叠加会超出 24 GB。
    所以运行前把指令理解模型（约 6 GB）挪到内存，结束后挪回显卡。
    """
    from . import runtime

    with _lock:
        runtime.offload()
        try:
            return _run(img, mask, prompt, steps)
        finally:
            runtime.restore()


def _run(img: np.ndarray, mask: np.ndarray, prompt: str = "", steps: int = NUM_STEPS) -> np.ndarray:
    """在 mask 为真的区域重绘。

    参数
    ----
    img    : H×W×3 的 RGB 图
    mask   : H×W 的 bool 数组，True 表示要重绘的区域
    prompt : 希望这块区域变成什么样；留空表示「按周围环境补全」
    """
    global _last_vram_gb, _last_elapsed
    import cv2
    import torch
    from PIL import Image

    pipe = _load()
    t0 = time.time()
    h0, w0 = img.shape[:2]

    # 缩到最长边 MAX_SIDE，且边长是 16 的倍数（VAE 8 倍下采样 + patchify 2）
    scale = min(1.0, MAX_SIDE / max(h0, w0))
    w = max(16, int(w0 * scale) // 16 * 16)
    h = max(16, int(h0 * scale) // 16 * 16)
    pil = Image.fromarray(img).resize((w, h), Image.LANCZOS)
    mask_small = cv2.resize(mask.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST) > 0

    # 掩码略微外扩，避免原物体的边缘残留在结果里
    kernel = np.ones((9, 9), np.uint8)
    mask_dilated = cv2.dilate(mask_small.astype(np.uint8), kernel, iterations=2) > 0
    mask_pil = Image.fromarray(mask_dilated.astype(np.uint8) * 255, "L")

    text = prompt.strip() or "fill the masked area seamlessly with the surrounding background, keep it natural and consistent"
    LOGGER.info("FLUX Fill：%dx%d，掩码占比 %.0f%%，提示词「%s」", w, h, 100 * mask_dilated.mean(), text[:60])

    result = pipe(
        prompt=text,
        image=pil,
        mask_image=mask_pil,
        height=h,
        width=w,
        num_inference_steps=steps,
        guidance_scale=GUIDANCE_SCALE,
        max_sequence_length=256,
        output_type="np",
    ).images[0]
    if result.max() <= 1.5:  # 0~1 浮点 → 0~255
        result = (result * 255).round()
    out = result.astype(np.uint8)

    # 只把选中区域贴回原图，其余像素保持不动，规避模型对未选区域的轻微色偏
    out_full = cv2.resize(out, (w0, h0), interpolation=cv2.INTER_LANCZOS4)
    blend = cv2.GaussianBlur(mask.astype(np.uint8) * 255, (21, 21), 0).astype(np.float32) / 255.0
    blend = blend[..., None]
    final = (out_full.astype(np.float32) * blend + img.astype(np.float32) * (1 - blend)).round().astype(np.uint8)

    if torch.cuda.is_available():
        _last_vram_gb = torch.cuda.max_memory_allocated() / 1024 ** 3
        torch.cuda.reset_peak_memory_stats()
    _last_elapsed = time.time() - t0
    LOGGER.info("FLUX Fill 完成，耗时 %.1f 秒，峰值显存 %.1f GB", _last_elapsed, _last_vram_gb)
    return final


def info() -> dict:
    return {
        "loaded": _pipe is not None,
        "available": available(),
        "load_error": _load_error,
        "last_elapsed_s": round(_last_elapsed, 1),
        "last_peak_vram_gb": round(_last_vram_gb, 1),
    }
