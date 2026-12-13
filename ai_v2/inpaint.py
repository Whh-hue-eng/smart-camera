"""图像编辑的引擎分工（2026-12-13 实测后确定）。

去掉（remove）     → LaMa：延续周围纹理，约 0.5~4 秒，不编造内容
换成 / 加上        → FLUX.1-Fill（FP8）：按提示词在选中区域作画，约 35 秒
虚化（blur）       → 不走模型，直接高斯模糊
改颜色 / 扩展画面  → 未实现，前端直接提示

为什么去掉不用 FLUX：实测它对「去掉」会编造内容——
空墙提示下把瓶子画成黑色镜子、书包画成白色人头、雨伞画成挂画或毛巾；
即使明确说 "remove the umbrella" 也会把伞重新画出来。
而 SDXL 在大面积上同样编造，且质量更差，已从服务器删除。
"""

import logging
import time

import numpy as np

from . import fluxfill, lama

LOGGER = logging.getLogger(__name__)

# 每种生成式操作对应的提示词。{desc} 是用户想要的内容，调用前需转成英文。
PROMPT_TEMPLATES = {
    "replace": "{desc}, photorealistic, natural lighting, matching the scene",
    "add": "{desc}, photorealistic, naturally placed, correct perspective",
    "recolor": "{desc}, photorealistic, natural lighting, keep the same shape, size and position",
}


def run(image_rgb: np.ndarray, mask: np.ndarray, op: str, description: str | None = None,
        engine: str = "auto", dilate: int = 16):
    """执行一次编辑，返回 RGB 数组。

    image_rgb : HxWx3, uint8
    mask      : HxW, bool，True 表示这块要被重绘
    op        : remove / replace / add / blur
    description : replace / add 必填，英文短语效果最好
    """
    from PIL import Image

    h, w = image_rgb.shape[:2]
    image = Image.fromarray(image_rgb).convert("RGB")

    if op == "blur":
        from PIL import ImageFilter

        radius = max(8, min(w, h) // 30)
        blurred = image.filter(ImageFilter.GaussianBlur(radius=radius))
        hard = Image.fromarray((mask.astype(np.uint8) * 255), "L")
        # 掩码边缘羽化，否则直接按硬掩码混合会有生硬的分界线
        soft = hard.filter(ImageFilter.GaussianBlur(radius=max(4, radius // 2)))
        out = Image.composite(blurred, image, soft)
        LOGGER.info("虚化完成 | 半径 %d | 掩码占比 %.1f%%", radius, 100 * mask.mean())
        return np.array(out)

    # 掩码外扩：半透明物体（饮料瓶、玻璃杯）和边缘阴影往往落在掩码之外，
    # 只抹轮廓会留下一圈「还像个瓶子」的残留。
    if dilate and dilate > 0 and op in ("remove", "replace"):
        from PIL import Image as _Img, ImageFilter as _F

        _m = _Img.fromarray((mask.astype(np.uint8) * 255), "L")
        _m = _m.filter(_F.MaxFilter(dilate * 2 + 1))
        mask = np.array(_m) > 127

    mask_ratio = float(mask.mean())
    if engine == "auto":
        engine = "lama" if (op == "remove" and lama.available()) else "flux"

    if engine == "lama":
        t_lama = time.time()
        filled = lama.run(image_rgb, mask)
        final = np.array(image).copy()
        final[mask] = filled[mask]        # 掩码外逐像素不动
        LOGGER.info("LaMa 完成 | 面积 %.1f%% | %.2fs", 100 * mask_ratio, time.time() - t_lama)
        return final

    if op == "remove":
        # 不再退回生成式模型：它会编造内容，比直接报错更糟
        raise RuntimeError("LaMa 未能完成这次去除，请重试或改用虚化")

    if not fluxfill.available():
        raise RuntimeError("生成式模型（FLUX）的权重不在服务器上，暂时无法换成或加上东西")

    template = PROMPT_TEMPLATES.get(op, PROMPT_TEMPLATES["replace"])
    prompt = template.format(desc=(description or "object"))
    LOGGER.info("FLUX 编辑 | op=%s | 面积 %.1f%% | prompt=%r", op, 100 * mask_ratio, prompt)
    return fluxfill.run(image_rgb, mask, prompt)


def info():
    return {
        "engine_remove": "lama",
        "engine_generate": "flux",
        "lama_loaded": lama.info().get("loaded"),
        "flux": fluxfill.info(),
    }


def warmup():
    """预热一次 LaMa，避免第一次真实请求等加载。FLUX 的预热由服务端单独决定。"""
    try:
        dummy = np.full((256, 256, 3), 128, dtype=np.uint8)
        m = np.zeros((256, 256), dtype=bool)
        m[100:150, 100:150] = True
        run(dummy, m, "remove")
        return True
    except Exception as exc:
        LOGGER.warning("LaMa 预热失败：%s", exc)
        return False
