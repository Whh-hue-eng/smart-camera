"""AI 推理桥接层：把 ai_pipeline 接入 WebSocket 通道。

传输层只认这一个函数：

    process(jpeg_bytes: bytes, timestamp: int) -> dict

返回 dict 会被 router 包装成 ``{"type": "adjust_command", **result}`` 发回前端，
所以这里必须只返回 brightness / saturation / note 三个字段。

三条硬约束（都是为了画面不崩，而不是为了好看）：

1. **永不抛异常**。传输层捕获异常会下发 ``{"type":"error"}``，而前端只处理
   ``adjust_command``，收到 error 会静默丢弃、画面停在上一帧。宁可返回旧的
   系数，也不要让前端收不到消息。
2. **推理全局串行**。Qwen 模型实例不是线程安全的，两个客户端同时推理会争抢
   显存并触发不可预期的错误。抢不到锁的请求直接返回上一次结果。
3. **失败沿用上次结果**。返回 1.0 会让已经把画面调亮的用户看到画面突然变暗
   （即"闪屏"），沿用上一次系数在观感上更稳。
"""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path
from typing import Optional

from ..utils.logger import LOGGER

# AI 模块根目录（其下包含 ai_pipeline 包）。可用环境变量覆盖，便于换机器部署。
AI_HOME_ENV = "CAMERA_AI_HOME"
AI_HOME_DEFAULT = r"D:\camera\AestheticCamera_AI_Module_v1.0"

# 只有一个字段被前端使用，其余（scene / fact）不进入协议层。
OUTPUT_FIELDS = ("brightness", "saturation", "note")

BRIGHTNESS_RANGE = (0.5, 2.0)
SATURATION_RANGE = (0.0, 2.0)
NOTE_MAX_CHARS = 20

NEUTRAL_RESULT = {"brightness": 1.0, "saturation": 1.0, "note": "正在识别画面"}

# 推理串行锁：非阻塞获取，抢不到就走上一次结果。
_INFER_LOCK = threading.Lock()

# 最近一次成功结果。Python 里整体替换引用是原子操作，无需额外加锁。
_last_result: Optional[dict] = None

# 延迟初始化，避免 import 阶段就把模型读进显存。
_infer_image = None
_ai_warmup = None
_init_error: Optional[str] = None
_init_lock = threading.Lock()


def _ai_home() -> Path:
    return Path(os.environ.get(AI_HOME_ENV, AI_HOME_DEFAULT))


def _load_ai_module() -> bool:
    """把 AI 模块加入 sys.path 并取到 infer_image / warmup。只在首次调用时执行。"""

    global _infer_image, _ai_warmup, _init_error

    if _infer_image is not None:
        return True
    if _init_error is not None:
        return False

    with _init_lock:
        if _infer_image is not None:
            return True
        if _init_error is not None:
            return False

        home = _ai_home()
        package = home / "ai_pipeline"
        if not (package / "__init__.py").is_file():
            _init_error = f"未找到 AI 模块：{package}"
            LOGGER.error("%s（可用环境变量 %s 指定）", _init_error, AI_HOME_ENV)
            return False

        if str(home) not in sys.path:
            sys.path.insert(0, str(home))

        try:
            from ai_pipeline.infer import infer_image, warmup  # noqa: WPS433
        except Exception as exc:  # 缺依赖、模型路径错都会走到这里
            _init_error = f"导入 ai_pipeline 失败：{type(exc).__name__}: {exc}"
            LOGGER.exception("导入 AI 模块失败 home=%s", home)
            return False

        _infer_image = infer_image
        _ai_warmup = warmup
        LOGGER.info("AI 模块已就绪 home=%s", home)
        return True


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _sanitize(result: object) -> dict:
    """只放行三个字段，并夹紧到协议允许范围。"""

    if not isinstance(result, dict):
        raise TypeError(f"infer_image 返回 {type(result).__name__}，应为 dict")

    brightness = float(result.get("brightness", 1.0))
    saturation = float(result.get("saturation", 1.0))
    note = str(result.get("note") or "").strip()

    out = {
        "brightness": round(_clamp(brightness, *BRIGHTNESS_RANGE), 3),
        "saturation": round(_clamp(saturation, *SATURATION_RANGE), 3),
        "note": (note or "保持当前画面")[:NOTE_MAX_CHARS],
    }
    # 可选的实测值：只用于前端显示「AI 到底看到了什么」。
    # 老前端不认识这两个键也不会出错，协议的前三个字段保持不变。
    for key, digits in (("face_brightness", 1), ("face_saturation", 3)):
        value = result.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            out[key] = round(float(value), digits)
    return out


def _fallback(reason: str) -> dict:
    """返回上一次成功结果；从没成功过就返回中性值。"""

    if _last_result is not None:
        LOGGER.warning("processor fallback=%s 沿用上一次结果 %s", reason, _last_result)
        return dict(_last_result)

    LOGGER.warning("processor fallback=%s 尚无历史结果，返回中性值", reason)
    return dict(NEUTRAL_RESULT)


def warmup() -> bool:
    """服务启动时预热：把模型加载和首帧编译开销从第一帧挪到启动阶段。"""

    if not _load_ai_module():
        return False
    try:
        started = time.perf_counter()
        # AI 模块内部有全局单例，重复调用只会空跑一次推理。
        _ai_warmup()
        LOGGER.info("AI 预热完成 elapsed_ms=%.0f", (time.perf_counter() - started) * 1000)
        return True
    except Exception as exc:
        LOGGER.exception("AI 预热失败：%s", exc)
        return False


def process(jpeg_bytes: bytes, timestamp: int) -> dict:
    """处理一帧。任何情况下都返回合法的三字段 dict。"""

    global _last_result

    if not _load_ai_module():
        return _fallback(_init_error or "AI 模块不可用")

    # 已有推理在跑：不排队，直接沿用上一次结果，避免延迟累积。
    if not _INFER_LOCK.acquire(blocking=False):
        return _fallback("busy")

    try:
        started = time.perf_counter()
        raw = _infer_image(jpeg_bytes)
        result = _sanitize(raw)
        _last_result = result
        LOGGER.info(
            "ai frame timestamp=%s cost_ms=%.0f result=%s",
            timestamp,
            (time.perf_counter() - started) * 1000,
            result,
        )
        return dict(result)
    except Exception as exc:
        LOGGER.exception("AI 推理失败 timestamp=%s", timestamp)
        return _fallback(f"{type(exc).__name__}")
    finally:
        _INFER_LOCK.release()


def runtime_info() -> dict:
    """给运维看的自检信息，不进协议。"""

    return {
        "ai_home": str(_ai_home()),
        "loaded": _infer_image is not None,
        "init_error": _init_error,
        "last_result": _last_result,
        "fields": list(OUTPUT_FIELDS),
    }
