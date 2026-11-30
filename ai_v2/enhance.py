"""画质增强：超分 + 人脸修复。

两个能力：
- upscale：Real-ESRGAN 把画面放大 2x，同时补出细节（比单纯插值锐利）
- restore_face：GFPGAN 把糊掉的人脸恢复出五官

都依赖 basicsr 生态。basicsr 对 torch 版本敏感，加载失败时给出明确提示，
不让调用方拿到一个看不懂的异常。
"""

import logging
import os
import sys
import threading
from pathlib import Path

# basicsr（2020 年的库）依赖 torchvision.transforms.functional_tensor，
# 但 torchvision 0.17+ 已把它合并进 functional 并删除了旧名字。
# 这里在导入 basicsr 之前补一个别名，否则会 ModuleNotFoundError。
try:
    import torchvision.transforms.functional_tensor  # noqa: F401
except ModuleNotFoundError:
    import torchvision.transforms.functional as _tvf

    sys.modules["torchvision.transforms.functional_tensor"] = _tvf

import numpy as np

LOGGER = logging.getLogger(__name__)

_MODEL_DIR = Path(os.getenv("ENHANCE_MODEL_DIR", str(Path(__file__).resolve().parent.parent / "models")))
ESRGAN_WEIGHTS = _MODEL_DIR / "RealESRGAN_x4plus.pth"
GFPGAN_WEIGHTS = _MODEL_DIR / "GFPGANv1.4.pth"

_lock = threading.Lock()
_upsampler = None
_restorer = None
_load_error = {}


def _load_esrgan():
    global _upsampler
    if _upsampler is not None:
        return
    if "esrgan" in _load_error:
        raise RuntimeError(_load_error["esrgan"])
    try:
        from basicsr.archs.rrdbnet_arch import RRDBNet
        from realesrgan import RealESRGANer

        if not ESRGAN_WEIGHTS.exists():
            _load_error["esrgan"] = f"权重不存在：{ESRGAN_WEIGHTS}（跑 download_all.sh）"
            raise RuntimeError(_load_error["esrgan"])

        model = RRDBNet(num_in_ch=3, num_out_ch=3, num_feat=64, num_block=23, num_grow_ch=32, scale=4)
        _upsampler = RealESRGANer(
            scale=4,
            model_path=str(ESRGAN_WEIGHTS),
            model=model,
            tile=512,          # 分块处理，避免大图爆显存
            tile_pad=16,
            pre_pad=0,
            half=True,
        )
        LOGGER.info("Real-ESRGAN 加载完成")
    except Exception as exc:
        _load_error["esrgan"] = f"Real-ESRGAN 加载失败：{type(exc).__name__}: {exc}"
        LOGGER.exception(_load_error["esrgan"])
        raise RuntimeError(_load_error["esrgan"]) from exc


def _load_gfpgan():
    global _restorer
    if _restorer is not None:
        return
    if "gfpgan" in _load_error:
        raise RuntimeError(_load_error["gfpgan"])
    try:
        from gfpgan import GFPGANer

        if not GFPGAN_WEIGHTS.exists():
            _load_error["gfpgan"] = f"权重不存在：{GFPGAN_WEIGHTS}（跑 download_all.sh）"
            raise RuntimeError(_load_error["gfpgan"])

        _restorer = GFPGANer(
            model_path=str(GFPGAN_WEIGHTS),
            upscale=2,
            arch="clean",
            channel_multiplier=2,
            bg_upsampler=None,     # 只修脸，背景不动
        )
        LOGGER.info("GFPGAN 加载完成")
    except Exception as exc:
        _load_error["gfpgan"] = f"GFPGAN 加载失败：{type(exc).__name__}: {exc}"
        LOGGER.exception(_load_error["gfpgan"])
        raise RuntimeError(_load_error["gfpgan"]) from exc


def upscale(image_rgb: np.ndarray, scale: float = 2.0) -> np.ndarray:
    """超分放大。scale 建议 2（4 倍太慢，2 倍已经明显）。"""
    with _lock:
        _load_esrgan()
        out, _ = _upsampler.enhance(image_rgb, outscale=scale)
    LOGGER.info("超分完成 | %s → %s | x%.1f", image_rgb.shape[:2], out.shape[:2], scale)
    return out


def restore_face(image_rgb: np.ndarray) -> tuple[np.ndarray, int]:
    """修复人脸。返回 (结果图, 检测到的人脸数)。

    没检测到人脸时原样返回，让调用方能给出「这张图里没找到人脸」的提示，
    而不是让用户等半天拿到一张没变化的图。
    """
    import cv2

    with _lock:
        _load_gfpgan()
        bgr = cv2.cvtColor(image_rgb, cv2.COLOR_RGB2BGR)
        _, _, output = _restorer.enhance(
            bgr,
            has_aligned=False,
            only_center_face=False,
            paste_back=True,
        )
    if output is None:
        return image_rgb, 0
    # 属性名是 all_face_pts（不是 alls_face_pts）；
    # 用 getattr 兜底，避免不同版本 gfpgan 改名时整条链路挂掉
    helper = getattr(_restorer, "face_helper", None)
    try:
        faces = len(getattr(helper, "all_face_pts", []) or [])
    except Exception:
        faces = 0
    if faces == 0:
        faces = len(getattr(helper, "det_faces", []) or [])
    LOGGER.info("人脸修复完成 | 检测到 %d 张脸", faces)
    return cv2.cvtColor(output, cv2.COLOR_BGR2RGB), faces


def info():
    return {
        "esrgan": {
            "weights": str(ESRGAN_WEIGHTS),
            "exists": ESRGAN_WEIGHTS.exists(),
            "loaded": _upsampler is not None,
            "error": _load_error.get("esrgan"),
        },
        "gfpgan": {
            "weights": str(GFPGAN_WEIGHTS),
            "exists": GFPGAN_WEIGHTS.exists(),
            "loaded": _restorer is not None,
            "error": _load_error.get("gfpgan"),
        },
    }
