import logging
import time

from .config import MODEL_ENABLED, TARGET_FACE_BRIGHTNESS_MAX
from .controller import compose_note, compute_adjustment, finalize
from .image_utils import ImageDecodeError, decode_jpeg, resize_long_side
from .mediapipe_features import extract_mediapipe_features
from .opencv_features import extract_opencv_features, region_stats
from .output_parser import parse_scene_output
from .prompt import build_prompt
from .qwen_runtime import generate_text, warmup as _warmup_runtime
from .scene_gate import evaluate_gate

LOGGER = logging.getLogger(__name__)


def _neutral(note):
    return {
        "brightness": 1.0,
        "saturation": 1.0,
        "note": note,
    }


# 这两类意图下画面一律不动：用户是故意拍成这样，纠正反而毁了作品。
# 命中这些意图就整帧保持原样：用户是故意拍成这样，纠正反而毁了作品。
# 这是纯数值方法永远分不出来的地方——
#   亮度 63 可能是曝光失误，也可能是暗调创作；
#   亮度 158 可能是过曝失误，也可能是日系高调；
#   饱和 0.02 可能是雾天发灰，也可能是黑白照。
HOLD_INTENTS = {"intentional_dark", "artistic", "monochrome", "high_key"}

# 保持原样时给用户的话，按意图区分，避免所有情况一句"保持"
_HOLD_NOTES = {
    "intentional_dark": "暗调处理得不错，保持",
    "artistic": "造型有想法，保持这个感觉",
    "monochrome": "黑白调很干净，保持",
    "high_key": "通透的高调，保持这个亮度",
}

# 人脸饱和度低于此值时才怀疑是黑白照（雾天灰图也落在这个区间，所以还要模型确认）
GRAY_SAT_THRESHOLD = 0.06


def _with_measure(result, face_stats):
    """
    把实测值附在响应里，让前端能显示「AI 到底看到了什么」。

    这两个字段是可选的：老前端不认识它们也不会出错，协议的前三个字段保持不变。
    没有实测值时（例如解码失败）就不带这两个键，前端显示「—」。
    """
    out = dict(result)
    if face_stats:
        bright = face_stats.get("brightness")
        sat = face_stats.get("saturation")
        if bright is not None:
            out["face_brightness"] = round(float(bright), 1)
        if sat is not None:
            out["face_saturation"] = round(float(sat), 3)
    return out


def _classify(image_bgr, opencv_features, mediapipe_features, max_side=None, compact=True):
    """调用模型做语义分类，任何失败都返回 None，由调用方降级处理。"""
    try:
        text = generate_text(
            image_bgr,
            build_prompt(opencv_features, mediapipe_features, mode="portrait", compact=compact),
            max_side=max_side,
        )
        return parse_scene_output(text)
    except Exception as exc:
        LOGGER.exception("qwen inference failed: %s", exc)
        return None


def infer_image(image_bytes: bytes) -> dict:
    """
    输入：JPEG原始字节流，不是Base64。
    返回：只包含 brightness、saturation、note 的Python dict。

    v1 流程：
      解码 → MediaPipe 定位与门控 → OpenCV 人脸区域测量
      → Qwen 判断场景与建议 → 控制律算系数 → 输出
    """
    started = time.perf_counter()
    try:
        image_bgr = decode_jpeg(image_bytes)
    except (ImageDecodeError, ValueError, TypeError) as exc:
        LOGGER.warning("image decode failed: %s", exc)
        return _neutral("画面读取失败，请重试")

    analysis_image = resize_long_side(image_bgr, 900)

    try:
        opencv_features = extract_opencv_features(analysis_image)
    except Exception as exc:
        LOGGER.exception("opencv feature extraction failed: %s", exc)
        opencv_features = {}

    try:
        mediapipe_features = extract_mediapipe_features(analysis_image)
    except Exception as exc:
        LOGGER.exception("mediapipe feature extraction failed: %s", exc)
        mediapipe_features = {
            "available": False,
            "error": str(exc),
            "face": {"detected": False, "count": 0, "boxes": []},
            "pose": {"detected": False, "subjects": []},
        }

    face_box = (mediapipe_features.get("face") or {}).get("primary_box")
    if opencv_features and face_box:
        opencv_features = {
            **opencv_features,
            "face": region_stats(analysis_image, face_box),
        }

    # 场景门控：不在 v1 支持范围内就直接给引导语，省掉模型推理
    allowed, guide, gate_reason = evaluate_gate(mediapipe_features, opencv_features)
    LOGGER.info("scene gate allowed=%s reason=%s", allowed, gate_reason)

    face_stats = opencv_features.get("face") or {}
    face_bright = float(face_stats.get("brightness") or 0.0)
    face_sat = float(face_stats.get("saturation") or 0.0)

    # 黑白照：这件事模型判不准（实测把黑白照判成 normal），但 OpenCV 判得死准——
    # 真实彩色照片的全图平均饱和度不可能低到 0.03 以下。所以这里不走模型，直接放行。
    # 注意不能用 `x or 1.0`：黑白照的饱和度正好是 0.0，而 0.0 是假值，
    # 会被 or 换成 1.0，导致这条规则永远不成立。
    _gs = opencv_features.get("saturation")
    global_sat = 1.0 if _gs is None else float(_gs)
    if allowed and global_sat < 0.03:
        LOGGER.info("monochrome detected by saturation=%.4f, hold original", global_sat)
        return _with_measure(finalize(1.0, 1.0, "黑白调很干净，保持"), face_stats)

    # 日系高调：高亮度 + 低饱和。这两个条件合起来能和「真过曝」分开——
    # 实测 7 张日系脸饱和均值 0.217，而那张真过曝的照片是 0.395。
    # 只判「亮」会误伤过曝，加上「不艳」才准。
    if (
        allowed
        and face_bright > TARGET_FACE_BRIGHTNESS_MAX
        and 0.0 < face_sat < 0.25
    ):
        LOGGER.info(
            "high-key detected: bright=%.1f sat=%.3f, hold original", face_bright, face_sat
        )
        return _with_measure(finalize(1.0, 1.0, "通透的高调，保持这个亮度"), face_stats)

    # 三种情况需要额外问一句「这是不是刻意的风格」，其余帧不受影响：
    #   ① 太暗（已被门控拦）—— 可能是暗调创作
    #   ② 偏亮（超过目标带上限 151.2）—— 可能是日系高调，现在会被误压暗
    #   ③ 几乎无彩色 —— 可能是黑白照，现在会被误提饱和

    needs_style_check = (
        (not allowed and gate_reason == "too_dark")
        or (allowed and face_bright > TARGET_FACE_BRIGHTNESS_MAX)
        or (allowed and 0.0 < face_sat < GRAY_SAT_THRESHOLD)
    )

    parsed = None
    if needs_style_check and MODEL_ENABLED:
        parsed = _classify(
            analysis_image, opencv_features, mediapipe_features, max_side=768, compact=False
        )
        if parsed and parsed["intent"] in HOLD_INTENTS:
            LOGGER.info(
                "style detected, hold original: intent=%s bright=%.1f sat=%.3f",
                parsed["intent"],
                face_bright,
                face_sat,
            )
            allowed = True

    if not allowed:
        elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
        LOGGER.info("infer_image elapsed_ms=%s gate_blocked=%s", elapsed_ms, gate_reason)
        return _with_measure(_neutral(guide), face_stats)

    if parsed is None and MODEL_ENABLED:
        parsed = _classify(analysis_image, opencv_features, mediapipe_features)
    if parsed is None:
        parsed = parse_scene_output("")

    scene_key = parsed["scene"]
    model_fact = parsed["fact"]
    model_note = parsed["note"]

    # 刻意的风格：参数一律不动，只给一句肯定
    if parsed["intent"] in HOLD_INTENTS:
        note = _HOLD_NOTES.get(parsed["intent"], "保持当前画面")
        result = finalize(1.0, 1.0, note)
        LOGGER.info(
            "infer_image elapsed_ms=%s intent=%s hold-original",
            round((time.perf_counter() - started) * 1000, 1),
            parsed["intent"],
        )
        return _with_measure(result, face_stats)

    adjust, detail = compute_adjustment(opencv_features, scene_key)
    note = compose_note(model_fact, model_note, adjust, face_box, parsed.get("objects"))
    result = finalize(adjust["brightness"], adjust["saturation"], note)

    elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
    LOGGER.info(
        "infer_image elapsed_ms=%s scene=%s intent=%s light=%s/%s detail=%s fact=%s result=%s",
        elapsed_ms,
        scene_key,
        parsed["intent"],
        parsed["light_direction"],
        parsed["light_color"],
        detail,
        model_fact,
        result,
    )
    return _with_measure(result, face_stats)


def warmup() -> bool:
    """
    服务启动时调用一次：加载模型并跑一遍预热推理。

    infer_image 的接口与返回字段完全不变，这只是把一次性开销提前付掉，
    避免第一帧耗时被模型加载和 CUDA 初始化拉长。
    """
    return _warmup_runtime()
