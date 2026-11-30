"""
v1 场景门控。

v1 只支持「正面人像 + 光线充足」。其余输入一律直接返回一句引导语：
既能省掉约 1.4 秒的模型推理，也避免在不适用的场景里给出错误参数。

门控只依赖 MediaPipe 与 OpenCV 的客观结果，不调用模型。
"""

import logging

from .config import (
    GATE_BACKLIT_MIN_DIFF,
    GATE_BACKLIT_RATIO,
    GATE_FACE_BRIGHTNESS_MAX,
    GATE_FACE_BRIGHTNESS_MIN,
    GATE_FACE_MIN_AREA,
    GATE_FRONTAL_MIN,
)

LOGGER = logging.getLogger(__name__)

GUIDE_NO_FACE = "请正对镜头，让脸部完整入镜"
GUIDE_FACE_TOO_SMALL = "请靠近一些，让面部更突出"
GUIDE_SIDE_FACE = "请正对镜头，避免侧脸"
GUIDE_TOO_DARK = "光线不足，请面向光源"
GUIDE_BACKLIT = "背光了，请转身面向光源"
GUIDE_OVEREXPOSED = "脸部过曝，请避开强光直射"


def evaluate_gate(mediapipe_features, opencv_features):
    """
    返回 (是否放行, 引导语, 原因标签)。

    放行时引导语为 None。
    """
    if not mediapipe_features.get("available"):
        # 检测组件不可用时无法门控，交给后面的流程自行降级，不在这里拦死
        return True, None, "mediapipe_unavailable"

    face = mediapipe_features.get("face") or {}
    face_stats = opencv_features.get("face") or {}

    if not face.get("detected"):
        return False, GUIDE_NO_FACE, "no_face"

    box = face.get("primary_box") or {}
    area = float(box.get("area_ratio") or 0.0)
    if area < GATE_FACE_MIN_AREA:
        return False, GUIDE_FACE_TOO_SMALL, "face_too_small"

    frontal = box.get("frontal")
    if frontal is not None and float(frontal) < GATE_FRONTAL_MIN:
        return False, GUIDE_SIDE_FACE, "side_face"

    face_brightness = face_stats.get("brightness")
    if face_brightness is None:
        return True, None, "no_face_stats"

    face_brightness = float(face_brightness)
    global_brightness = float(opencv_features.get("brightness") or 0.0)

    # 逆光优先判断：人脸暗但背景明显更亮，给出的建议应该是"转身"而不是"提亮"
    if (
        face_brightness < GATE_FACE_BRIGHTNESS_MIN
        and global_brightness >= face_brightness * GATE_BACKLIT_RATIO
        and global_brightness - face_brightness >= GATE_BACKLIT_MIN_DIFF
    ):
        return False, GUIDE_BACKLIT, "backlit"

    if face_brightness < GATE_FACE_BRIGHTNESS_MIN:
        return False, GUIDE_TOO_DARK, "too_dark"

    if face_brightness > GATE_FACE_BRIGHTNESS_MAX:
        return False, GUIDE_OVEREXPOSED, "overexposed"

    return True, None, "ok"
