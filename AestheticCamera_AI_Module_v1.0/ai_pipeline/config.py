import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# local_settings.py 是本机专用配置，不进版本库；缺失时全部走环境变量与默认值。
try:
    from . import local_settings as _LOCAL_SETTINGS
except Exception:  # ImportError 或配置写错都不应让模块起不来
    _LOCAL_SETTINGS = None


def _local(name, default=None):
    if _LOCAL_SETTINGS is None:
        return default
    return getattr(_LOCAL_SETTINGS, name, default)


def _pick(env_name, local_name, default):
    """优先级：环境变量 > local_settings > 内置默认值。"""
    env_value = os.getenv(env_name)
    if env_value is not None and str(env_value).strip() != "":
        return str(env_value)
    local_value = _local(local_name)
    if local_value is not None and str(local_value).strip() != "":
        return str(local_value)
    return default


MODEL_DIR = Path(
    _pick(
        "QWEN_MODEL_DIR",
        "QWEN_MODEL_DIR",
        str(BASE_DIR / "models" / "Qwen3-VL-2B-Instruct"),
    )
)

_MODEL_ASCII_DIR = _pick("AI_ASCII_MODEL_DIR", "ASCII_MODEL_DIR", "")
ASCII_MODEL_DIR = Path(_MODEL_ASCII_DIR) if _MODEL_ASCII_DIR else None


def _task_path(env_name, filename):
    explicit = os.getenv(env_name)
    if explicit:
        return Path(explicit)
    if ASCII_MODEL_DIR is not None:
        ascii_path = ASCII_MODEL_DIR / filename
        if ascii_path.exists():
            return ascii_path
    return BASE_DIR / "models" / filename


FACE_MODEL_PATH = _task_path("FACE_LANDMARKER_PATH", "face_landmarker.task")
POSE_MODEL_PATH = _task_path("POSE_LANDMARKER_PATH", "pose_landmarker_lite.task")

MODEL_ENABLED = os.getenv("AI_MODEL_ENABLED", "true").lower() not in {"0", "false", "no", "off"}
MODEL_MAX_SIDE = int(_pick("AI_MODEL_MAX_SIDE", "MODEL_MAX_SIDE", "384"))
MODEL_MAX_NEW_TOKENS = int(_pick("AI_MODEL_MAX_NEW_TOKENS", "MODEL_MAX_NEW_TOKENS", "64"))
MODEL_DEVICE = _pick("AI_MODEL_DEVICE", "MODEL_DEVICE", "cpu")
MODEL_TORCH_DTYPE = _pick("AI_MODEL_TORCH_DTYPE", "MODEL_TORCH_DTYPE", "float32")

# 显存不足时自动降到的输入边长，避免直接抛错导致整帧失败。
MODEL_OOM_FALLBACK_SIDE = int(_pick("AI_MODEL_OOM_FALLBACK_SIDE", "MODEL_OOM_FALLBACK_SIDE", "256"))
MODEL_WARMUP = _pick("AI_MODEL_WARMUP", "MODEL_WARMUP", "true").lower() in {"1", "true", "yes", "on"}
MODEL_ATTN_IMPLEMENTATION = _pick("AI_MODEL_ATTN", "MODEL_ATTN_IMPLEMENTATION", "sdpa")

BRIGHTNESS_MIN = 0.5
BRIGHTNESS_MAX = 2.0
BRIGHTNESS_RECOMMENDED_MIN = 0.85
BRIGHTNESS_RECOMMENDED_MAX = 1.4
SATURATION_MIN = 0.0
SATURATION_MAX = 2.0
SATURATION_RECOMMENDED_MIN = 0.8
SATURATION_RECOMMENDED_MAX = 1.4
NOTE_MAX_CHARS = 20

# ============================================================
# v1 场景限定：仅支持「正面人像 + 光线充足」
# 其余场景（侧脸、背光、弱光、多人、风景）只返回引导语，不输出调整参数。
# ============================================================

# --- 场景门控阈值 ---
GATE_FACE_MIN_AREA = 0.03           # 人脸占画面比例下限，低于此视为"人太小"

# 亮度下限由「目标下限 ÷ 最大提亮倍数」推出来：
# 90.6 / 1.35 ≈ 67，取 70 作下限。
# 低于这个值说明即使全力提亮也到不了目标，此时应该引导用户换光线，而不是给个无力的参数。
GATE_FACE_BRIGHTNESS_MIN = 70.0
GATE_FACE_BRIGHTNESS_MAX = 200.0    # 人脸平均亮度上限，超过视为过曝
GATE_FRONTAL_MIN = 0.55             # 正面程度，1.0 为完全正脸
GATE_BACKLIT_RATIO = 2.5            # 全图亮度 / 人脸亮度 超过此比值判为逆光
GATE_BACKLIT_MIN_DIFF = 35.0        # 同时要求绝对差值足够大，避免误判

# --- 目标区间 ---
# 已用 23 张真实"好照片"标定（通过门控 19 张），取中位数为目标、P5–P95 为容差带
# （即 90% 的参考照片落在带内，不需要调整）。
# 标定明细见 tests/calibration.json，复现命令：
#   python tools/calibrate_targets.py <好照片文件夹>
TARGET_FACE_BRIGHTNESS = 120.9      # 人脸区域目标平均亮度（0-255）
TARGET_FACE_BRIGHTNESS_MIN = 90.6
TARGET_FACE_BRIGHTNESS_MAX = 151.2
TARGET_SATURATION = 0.395           # 目标饱和度
TARGET_SATURATION_MIN = 0.291
TARGET_SATURATION_MAX = 0.507
TARGET_HIGHLIGHT_MAX = 0.055        # 高光溢出像素占比上限

# --- 控制律允许的调整幅度（v1 只做温和调整）---
CONTROL_BRIGHTNESS_MIN = 0.85
CONTROL_BRIGHTNESS_MAX = 1.35
CONTROL_SATURATION_MIN = 0.85
CONTROL_SATURATION_MAX = 1.25

# --- 按场景微调目标；Qwen 判断失败时用 default ---
# 整体以标定中位数 120 / 0.395 为基准，各场景只做 ±6% 的偏移。
SCENE_TARGETS = {
    "outdoor_frontlit": {"face_brightness": 128.0, "saturation": 0.40},
    "outdoor_overcast": {"face_brightness": 122.0, "saturation": 0.38},
    "indoor_window": {"face_brightness": 120.0, "saturation": 0.40},
    "indoor_artificial": {"face_brightness": 116.0, "saturation": 0.395},
    "other": {"face_brightness": 120.0, "saturation": 0.395},
    "default": {"face_brightness": 120.0, "saturation": 0.395},
}

NEUTRAL_RESULT = {
    "brightness": 1.0,
    "saturation": 1.0,
    "note": "保持当前画面",
}
