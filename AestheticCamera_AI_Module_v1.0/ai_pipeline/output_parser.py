import json
import math
import re

from .config import (
    BRIGHTNESS_MIN,
    BRIGHTNESS_MAX,
    BRIGHTNESS_RECOMMENDED_MIN,
    BRIGHTNESS_RECOMMENDED_MAX,
    SATURATION_MIN,
    SATURATION_MAX,
    SATURATION_RECOMMENDED_MIN,
    SATURATION_RECOMMENDED_MAX,
    NOTE_MAX_CHARS,
)


def _finite_float(value):
    if isinstance(value, bool):
        raise ValueError("bool 不是有效数值")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("数值不是有限值")
    return number


def _clean_note(value):
    if not isinstance(value, str):
        raise ValueError("note 不是字符串")
    note = re.sub(r"\s+", " ", value).strip()
    if not note:
        raise ValueError("note 为空")
    if len(note) > NOTE_MAX_CHARS:
        note = note[:NOTE_MAX_CHARS].rstrip("，。；; ")
    return note


def parse_model_output(text):
    if not isinstance(text, str) or not text.strip():
        return None
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        payload = json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    try:
        brightness = _finite_float(payload["brightness"])
        saturation = _finite_float(payload["saturation"])
        note = _clean_note(payload["note"])
    except (KeyError, TypeError, ValueError):
        return None

    # 第一阶段使用温和调整区间，避免 2B 模型给出过度参数。
    brightness = max(BRIGHTNESS_RECOMMENDED_MIN, min(BRIGHTNESS_RECOMMENDED_MAX, brightness))
    saturation = max(SATURATION_RECOMMENDED_MIN, min(SATURATION_RECOMMENDED_MAX, saturation))
    brightness = max(BRIGHTNESS_MIN, min(BRIGHTNESS_MAX, brightness))
    saturation = max(SATURATION_MIN, min(SATURATION_MAX, saturation))
    return {
        "brightness": float(round(brightness, 3)),
        "saturation": float(round(saturation, 3)),
        "note": note,
    }


VALID_SCENES = {
    "outdoor_frontlit",
    "outdoor_overcast",
    "indoor_window",
    "indoor_artificial",
    "other",
}

# 光线方向：OpenCV 只能测平均亮度，测不出光从哪来，这是模型的专属职责
VALID_DIRECTIONS = {"front", "side", "top", "back", "flat"}
# 色调：OpenCV 的 HSV 统计没有色温概念，偏黄/偏蓝只能靠模型判断
VALID_COLORS = {"warm", "neutral", "cool"}
# 拍摄意图：同样的亮度值，可能是曝光失误，也可能是刻意的风格
VALID_INTENTS = {"normal", "intentional_dark", "artistic", "monochrome", "high_key"}

_V1_DEFAULT = {
    "scene": "other",
    "light_direction": "flat",
    "light_color": "neutral",
    "intent": "normal",
    "objects": [],
    "fact": "",
    "note": "",
}


def parse_scene_output(text):
    """
    解析 v1.3 输出（scene / light_direction / light_color / intent / fact / note）。

    模型输出任何异常都回落到安全默认值，绝不抛错——数值本来就不依赖它。
    """
    default = dict(_V1_DEFAULT)
    if not isinstance(text, str) or not text.strip():
        return default

    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start < 0 or end <= start:
        return default

    try:
        payload = json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError:
        return default
    if not isinstance(payload, dict):
        return default

    def _enum(key, valid, fallback):
        value = str(payload.get(key) or "").strip().lower()
        return value if value in valid else fallback

    def _clean(key):
        value = payload.get(key)
        if not isinstance(value, str):
            return ""
        return re.sub(r"\s+", " ", value).strip()[:NOTE_MAX_CHARS]

    # 模型给出的具体物体名，用来让建议不空洞（"身后床铺有点乱" > "背景较乱"）
    # 需要过滤三类噪声：人物自身、纯色背景、以及模型偶尔写的长描述
    raw_objects = str(payload.get("objects") or "")
    objects = [
        item.strip()
        for item in re.split(r"[、,，;；/|]", raw_objects)
        if item.strip()
    ]
    _SELF_WORDS = ("人物", "人", "脸", "头发", "衣服", "自己", "主体", "模特", "背景")
    _FLAT_BG = ("墙", "纯色", "背景布", "窗帘", "白板")
    objects = [
        o for o in objects
        if o not in {"无", "没有", "none", "无物体", "空"}
        and 1 < len(o) <= 6
        and not any(w in o for w in _SELF_WORDS)
        and not any(w in o for w in _FLAT_BG)
    ][:2]

    return {
        "scene": _enum("scene", VALID_SCENES, "other"),
        "light_direction": _enum("light_direction", VALID_DIRECTIONS, "flat"),
        "light_color": _enum("light_color", VALID_COLORS, "neutral"),
        "intent": _enum("intent", VALID_INTENTS, "normal"),
        "objects": objects,
        "fact": _clean("fact"),
        "note": _clean("note"),
    }
