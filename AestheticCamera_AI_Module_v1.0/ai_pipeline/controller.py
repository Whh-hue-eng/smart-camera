"""
v1 参数控制律。

思路：把「美」表达成一组目标区间，于是「往好的方向调」变成一个控制问题——
测量当前值，和目标的偏离量决定调整系数，方向与幅度都由差值给出。

系数只由客观测量决定，模型不参与计算；模型只负责挑选场景，从而影响目标值。
"""

import logging

from .config import (
    BRIGHTNESS_MAX,
    BRIGHTNESS_MIN,
    CONTROL_BRIGHTNESS_MAX,
    CONTROL_BRIGHTNESS_MIN,
    CONTROL_SATURATION_MAX,
    CONTROL_SATURATION_MIN,
    NOTE_MAX_CHARS,
    SATURATION_MAX,
    SATURATION_MIN,
    SCENE_TARGETS,
    TARGET_FACE_BRIGHTNESS_MAX,
    TARGET_FACE_BRIGHTNESS_MIN,
    TARGET_HIGHLIGHT_MAX,
    TARGET_SATURATION_MAX,
    TARGET_SATURATION_MIN,
)

LOGGER = logging.getLogger(__name__)


def _clamp(value, low, high):
    return max(low, min(high, value))


def resolve_target(scene_key):
    """场景不存在或没解析出来时回落到 default，保证永不因模型输出异常而失败。"""
    return SCENE_TARGETS.get(scene_key) or SCENE_TARGETS["default"]


def compute_adjustment(opencv_features, scene_key="default"):
    """
    根据人脸区域测量值与场景目标，算出 brightness / saturation 系数。

    返回 (系数字典, 解释信息)。
    """
    target = resolve_target(scene_key)
    face = opencv_features.get("face") or {}

    current_face = face.get("brightness")
    if current_face is None:
        current_face = opencv_features.get("brightness")
    current_face = float(current_face) if current_face is not None else None

    brightness = 1.0
    if current_face is not None and current_face > 1.0:
        # 落在目标区间内就不动，避免"为了凑中心值"做无意义的微调
        if TARGET_FACE_BRIGHTNESS_MIN <= current_face <= TARGET_FACE_BRIGHTNESS_MAX:
            brightness = 1.0
        else:
            brightness = target["face_brightness"] / current_face
            brightness = _clamp(brightness, CONTROL_BRIGHTNESS_MIN, CONTROL_BRIGHTNESS_MAX)

            highlight = float(opencv_features.get("highlight_ratio") or 0.0)
            if brightness > 1.0 and highlight > TARGET_HIGHLIGHT_MAX:
                # 已经接近过曝时压住提亮幅度，防止把高光彻底打爆
                if highlight >= TARGET_HIGHLIGHT_MAX * 2:
                    brightness = 1.0
                else:
                    brightness = max(1.0, brightness * 0.85)

    current_sat = face.get("saturation")
    if current_sat is None:
        current_sat = opencv_features.get("saturation")
    current_sat = float(current_sat) if current_sat is not None else None

    saturation = 1.0
    if current_sat is not None and current_sat > 0.02:
        if TARGET_SATURATION_MIN <= current_sat <= TARGET_SATURATION_MAX:
            saturation = 1.0
        else:
            saturation = target["saturation"] / current_sat
            saturation = _clamp(saturation, CONTROL_SATURATION_MIN, CONTROL_SATURATION_MAX)

    detail = {
        "scene": scene_key,
        "current_face_brightness": None if current_face is None else round(current_face, 2),
        "target_face_brightness": target["face_brightness"],
        "current_saturation": None if current_sat is None else round(current_sat, 4),
        "target_saturation": target["saturation"],
    }
    return {
        "brightness": round(float(brightness), 3),
        "saturation": round(float(saturation), 3),
    }, detail


def finalize(brightness, saturation, note):
    """最后一道保险：范围夹紧、note 截断，格式永远合法。"""
    text = str(note or "").strip()
    if not text:
        text = "保持当前画面"
    return {
        "brightness": round(_clamp(float(brightness), BRIGHTNESS_MIN, BRIGHTNESS_MAX), 3),
        "saturation": round(_clamp(float(saturation), SATURATION_MIN, SATURATION_MAX), 3),
        "note": text[:NOTE_MAX_CHARS],
    }


# 模型常见的空话，命中就不采用
_BOILERPLATE = (
    "适合拍摄",
    "无需调整",
    "构图协调",
    "保持自然",
    "调整构图",
    "调整视角",
    "构图不错",
    "光线柔和",
)

# 「模型看到的事实」→「可执行建议」
# 实测结论：2B 模型能准确描述画面内容，但给不出好建议，所以建议由代码按事实生成。
# 位置、留白、裁切这类几何信息全部用实测坐标判断，不采用模型的判断。
_FACT_RULES = (
    (("抢眼", "杂乱", "很乱", "干扰", "标识", "招牌", "广告", "拥挤", "杂物"), "背景较乱，换个角度拍"),
    (("侧脸", "背对", "背面"), "请正对镜头"),
)


def _geometry_note(face_box):
    """用实测坐标判断构图问题。只在极端情况下提示，避免对轻微偏移过度指导。"""
    if not face_box:
        return ""

    center_x = face_box.get("center_x")
    if center_x is not None:
        if float(center_x) < 0.15:
            return "人物太靠左，请居中一些"
        if float(center_x) > 0.85:
            return "人物太靠右，请居中一些"

    top = face_box.get("y")
    if top is not None and float(top) < 0.02:
        return "头顶被裁切，请拉远一点"

    area = face_box.get("area_ratio")
    if area is not None and float(area) < 0.06:
        return "面部偏小，请靠近些"

    return ""


def _param_note(adjust):
    if adjust["brightness"] >= 1.08:
        return "已适当提亮画面"
    if adjust["brightness"] <= 0.95:
        return "已适当降低亮度"
    if adjust["saturation"] >= 1.05:
        return "已适当增加色彩"
    if adjust["saturation"] <= 0.95:
        return "已适当降低饱和度"
    return ""


def _object_note(objects, face_box):
    """
    用模型认出来的具体物体组一句建议。

    这是模型真正不可替代的地方：规则只知道"背景边缘密度高"，但模型能说出"床铺""衣架"。
    同一句话里有具体物体，用户才知道该躲什么、往哪让。
    模板用物体名的字符和长度做种子，保证同一物体每次得到同一句（可复现），
    不同物体则落在不同模板上，避免所有照片都是同一句话。
    """
    if not objects:
        return ""

    obj = objects[0]
    others = objects[1] if len(objects) > 1 else ""

    # 让人觉得往画面中心挪：人在左就往右让，人在右就往左让
    cx = face_box.get("center_x") if face_box else None
    side = "右"
    if cx is not None and float(cx) > 0.5:
        side = "左"

    seed = sum(ord(ch) for ch in obj) + len(obj)
    if others:
        templates = (
            f"身后{obj}和{others}有点抢眼，往{side}挪一点",
            f"背景的{obj}太满，往{side}让半步",
        )
    else:
        templates = (
            f"身后的{obj}有点抢眼，往{side}挪一点",
            f"{obj}太显眼，往{side}让半步更干净",
            f"{obj}入镜了，往{side}让一让",
        )
    return templates[seed % len(templates)]


def compose_note(fact, model_note, adjust, face_box=None, objects=None):
    """
    决定最终给用户看的那一句话。

    优先级：极端构图问题 > 模型认出的具体物体 > 模型观察到的背景问题
            > 本次实际做的参数调整 > 模型建议 > 中性文案。
    模型建议放最后，因为它容易输出"适合拍摄"这类空话。
    """
    geometry_advice = _geometry_note(face_box)
    if geometry_advice:
        return geometry_advice

    object_advice = _object_note(objects or [], face_box)
    if object_advice:
        return object_advice

    text = str(fact or "")
    for keywords, advice in _FACT_RULES:
        if any(word in text for word in keywords):
            return advice

    param_advice = _param_note(adjust)
    if param_advice:
        return param_advice

    candidate = str(model_note or "").strip()
    if candidate and not any(word in candidate for word in _BOILERPLATE):
        return candidate

    return "构图协调，保持即可"
