"""图像编辑：一个管线，六种能力。

SDXL Inpaint 的本质是「按提示重绘一块区域」，
所以「去掉」「换成花盆」「加一杯咖啡」只是提示词不同，代码是同一条。

速度优化：
- 优先加载 LCM-LoRA，采样步数从 25 降到 8，耗时约 6s → 2s
- LCM 加载失败时自动降级到普通调度器（慢但能用）
"""

import logging
import os
import threading
import time
from pathlib import Path

import numpy as np

from . import lama

LOGGER = logging.getLogger(__name__)

# 默认不用 LCM：它是蒸馏版，8 步出图快但填充质量明显下降，
# 抹掉中等大小的物体会留下灰块。需要速度时再设 USE_LCM=1 打开。
USE_LCM = os.getenv("USE_LCM", "0") == "1"

_DEFAULT_DIR = Path(__file__).resolve().parent.parent / "models" / "sdxl-inpaint"
MODEL_DIR = Path(os.getenv("SDXL_MODEL_DIR", str(_DEFAULT_DIR)))

_lock = threading.Lock()
_pipe = None
_use_lcm = False
_load_error = None

NEGATIVE = (
    "blurry, distorted, deformed, artifacts, watermark, text, logo, "
    "low quality, oversaturated, cartoon, painting"
)

# 每种操作对应的提示词。{desc} 由模型从用户原话里提取。
PROMPT_TEMPLATES = {
    "remove":   "clean seamless background, natural lighting, photorealistic",
    "replace":  "{desc}, photorealistic, natural lighting, matching the scene",
    "add":      "{desc}, photorealistic, naturally placed, correct perspective",
    "recolor":  "{desc} colored object, photorealistic, matching lighting",
    "outpaint": "natural continuation of the scene, consistent lighting",
}


def _load():
    global _pipe, _use_lcm, _load_error
    if _pipe is not None:
        return
    if _load_error is not None:
        raise RuntimeError(_load_error)

    import torch
    from diffusers import AutoPipelineForInpainting

    if not MODEL_DIR.exists():
        _load_error = f"SDXL 目录不存在：{MODEL_DIR}"
        raise RuntimeError(_load_error)

    t0 = time.time()
    try:
        try:
            pipe = AutoPipelineForInpainting.from_pretrained(
                str(MODEL_DIR), torch_dtype=torch.float16, variant="fp16"
            )
        except Exception:
            pipe = AutoPipelineForInpainting.from_pretrained(
                str(MODEL_DIR), torch_dtype=torch.float16
            )

        # 尝试挂 LCM-LoRA：步数 25→8，速度约快 3 倍
        # 优先读本地目录（预下载好就不依赖网络），没有再走在线仓库
        if not USE_LCM:
            LOGGER.info("LCM 已关闭（USE_LCM=0），使用标准调度器 30 步")
            _use_lcm = False
            pipe.to("cuda")
            pipe.set_progress_bar_config(disable=True)
            _pipe = pipe
            LOGGER.info("SDXL 加载完成，耗时 %.1f 秒", time.time() - t0)
            return

        try:
            from diffusers import LCMScheduler

            local_lora = MODEL_DIR.parent / "lcm-lora-sdxl"
            lora_source = str(local_lora) if local_lora.exists() else "latent-consistency/lcm-lora-sdxl"

            pipe.scheduler = LCMScheduler.from_config(pipe.scheduler.config)
            pipe.load_lora_weights(lora_source, adapter_name="lcm")
            pipe.set_adapters(["lcm"], adapter_weights=[1.0])
            _use_lcm = True
            LOGGER.info("LCM-LoRA 已启用（来源 %s），采样步数 8", lora_source)
        except Exception as exc:
            _use_lcm = False
            LOGGER.warning("LCM 不可用，退回普通调度器（25 步）：%s", exc)

        pipe.to("cuda")
        pipe.set_progress_bar_config(disable=True)
        _pipe = pipe
    except Exception as exc:
        _load_error = f"SDXL 加载失败：{type(exc).__name__}: {exc}"
        LOGGER.exception(_load_error)
        raise RuntimeError(_load_error) from exc

    LOGGER.info("SDXL 加载完成，耗时 %.1f 秒", time.time() - t0)


def _fit(image, mask, max_side=1024):
    """长边超过 max_side 就等比缩小，处理完再放大回去。

    大图直接跑 SDXL 会从 2 秒涨到 20 秒，得不偿失；
    缩到 1024 再放大，肉眼几乎看不出差别（掩码区域本来就是重绘的）。
    """
    from PIL import Image

    w, h = image.size
    scale = min(1.0, max_side / max(w, h))
    if scale >= 1.0:
        return image, mask, 1.0
    size = (int(w * scale), int(h * scale))
    return image.resize(size, Image.LANCZOS), mask.resize(size, Image.NEAREST), scale


def run(image_rgb: np.ndarray, mask: np.ndarray, op: str, description: str | None = None,
        engine: str = "auto", dilate: int = 16):
    """执行一次编辑，返回 RGB 数组。

    image_rgb : HxWx3, uint8
    mask      : HxW, bool，True 表示这块要被重绘
    op        : remove / replace / add / recolor / outpaint / blur
    description : 用户想要的具体内容，replace/add/recolor 必填
    """
    import torch
    from PIL import Image

    h, w = image_rgb.shape[:2]
    image = Image.fromarray(image_rgb).convert("RGB")

    # 虚化不需要生成模型，直接对掩码区域做高斯模糊
    if op == "blur":
        from PIL import ImageFilter

        radius = max(8, min(w, h) // 30)
        blurred = image.filter(ImageFilter.GaussianBlur(radius=radius))

        # 掩码边缘羽化：直接按硬掩码混合会产生生硬的分界线，
        # 先用小幅高斯把掩码本身柔化，再按灰度比重混合
        hard = Image.fromarray((mask.astype(np.uint8) * 255), "L")
        soft = hard.filter(ImageFilter.GaussianBlur(radius=max(4, radius // 2)))
        out = Image.composite(blurred, image, soft)
        LOGGER.info("虚化完成 | 半径 %d | 掩码占比 %.1f%%", radius, 100 * mask.mean())
        return np.array(out)

    # ---- 掩码膨胀 ----
    # 半透明物体（饮料瓶、玻璃杯）和物体边缘的阴影，往往落在掩码之外。
    # 只抹掉「瓶身轮廓」，剩下的边缘和半透明过渡带会让它看起来仍像个瓶子。
    # 往外扩几像素可以把这些残留一起吃掉。
    if dilate and dilate > 0 and op in ("remove", "replace"):
        from PIL import Image as _Img, ImageFilter as _F

        _m = _Img.fromarray((mask.astype(np.uint8) * 255), "L")
        _m = _m.filter(_F.MaxFilter(dilate * 2 + 1))
        mask = np.array(_m) > 127

    # ---- 引擎选择 ----
    # remove 走 LaMa（专精「延续纹理填洞」，0.5 秒，不留残影）
    # replace / add / recolor 走 SDXL（需要凭空造新内容，LaMa 做不到）
    mask_ratio = float(mask.mean())
    if engine == "auto":
        engine = "lama" if (op == "remove" and lama.available()) else "sdxl"

    if engine == "lama":
        try:
            t_lama = time.time()
            filled = lama.run(image_rgb, mask)
            final = np.array(image).copy()
            final[mask] = filled[mask]        # 掩码外逐像素不动
            LOGGER.info("LaMa 完成 | 面积 %.1f%% | %.2fs",
                        100 * mask_ratio, time.time() - t_lama)
            return final
        except Exception as exc:
            LOGGER.warning("LaMa 失败，回退 SDXL：%s", exc)

    template = PROMPT_TEMPLATES.get(op, PROMPT_TEMPLATES["remove"])
    prompt = template.format(desc=(description or "object")) if "{desc}" in template else template

    # 大掩码（超过 15%）用"虚化"的描述：生成一片虚化街景
    # 比生成清晰街景容易得多，也更像真实的景深效果
    if op == "remove" and mask_ratio > 0.15:
        prompt = (
            "out of focus background, bokeh, blurred street scene, "
            "buildings and trees in soft focus, shallow depth of field, photorealistic"
        )

    mask_img = Image.fromarray((mask.astype(np.uint8) * 255), "L")
    small_image, small_mask, scale = _fit(image, mask_img)

    # 长宽必须是 8 的倍数，否则 SDXL 报错
    sw, sh = small_image.size
    sw8, sh8 = (sw // 8) * 8, (sh // 8) * 8
    if (sw8, sh8) != (sw, sh):
        small_image = small_image.resize((sw8, sh8), Image.LANCZOS)
        small_mask = small_mask.resize((sw8, sh8), Image.NEAREST)

    if _use_lcm:
        # LCM 蒸馏版：8 步能出图但填充弱，中等物体填不实
        steps = 18 if mask_ratio <= 0.2 else 22
        guidance = 1.5
    else:
        # 标准 SDXL：30 步，填充质量是 LCM 版的另一个档
        steps = 30 if mask_ratio <= 0.2 else 40
        guidance = 7.0

    with _lock:
        _load()
        t0 = time.time()
        result = _pipe(
            prompt=prompt,
            negative_prompt=NEGATIVE,
            image=small_image,
            mask_image=small_mask,
            height=sh8,
            width=sw8,
            num_inference_steps=steps,
            guidance_scale=guidance,
            strength=0.95 if mask_ratio > 0.15 else 1.0,
        ).images[0]
        LOGGER.info(
            "编辑完成 | op=%s steps=%d 耗时 %.1fs | prompt=%r", op, steps, time.time() - t0, prompt
        )

    # pipeline 内部会按 8 的倍数对齐、也可能改写尺寸，
    # 所以这里无条件按原图尺寸校正一次，否则下面贴回时会越界
    if result.size != (w, h):
        result = result.resize((w, h), Image.LANCZOS)

    # 只把掩码区域贴回原图，掩码之外保证与原图逐像素一致
    final = np.array(image).copy()
    out_arr = np.array(result)
    final[mask] = out_arr[mask]
    return final


def info():
    import torch
    return {
        "model_dir": str(MODEL_DIR),
        "loaded": _pipe is not None,
        "lcm": _use_lcm,
        "load_error": _load_error,
        "vram_allocated_gb": round(torch.cuda.memory_allocated() / 1024**3, 2)
        if torch.cuda.is_available() else 0,
    }


def warmup():
    """启动时跑一次小图，把权重拉进显存，避免第一次真实请求等加载。"""
    try:
        dummy = np.full((256, 256, 3), 128, dtype=np.uint8)
        m = np.zeros((256, 256), dtype=bool)
        m[100:150, 100:150] = True
        run(dummy, m, "remove")
        return True
    except Exception as exc:
        LOGGER.warning("SDXL 预热失败：%s", exc)
        return False
