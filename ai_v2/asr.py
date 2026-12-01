"""语音识别：把录音转成文字。

用 faster-whisper 而不是官方 openai-whisper，原因：
- 快约 4 倍（实时语音对延迟敏感）
- int8 量化后显存只占 1.5GB（medium）
- 不依赖系统 ffmpeg（用 av 库解码）

这条链路的作用：国产安卓没有 Google 服务，浏览器自带的语音识别调不起来，
所以录音上传到服务器、由这里转文字，是唯一可靠的兜底。
"""

import io
import logging
import os
import threading
import time
from pathlib import Path

LOGGER = logging.getLogger(__name__)

_DEFAULT_DIR = Path(__file__).resolve().parent.parent / "models" / "whisper-medium"
MODEL_DIR = Path(os.getenv("WHISPER_DIR", str(_DEFAULT_DIR)))
MODEL_SIZE = os.getenv("WHISPER_SIZE", "medium")

_lock = threading.Lock()
_model = None
_load_error = None


def _load():
    global _model, _load_error
    if _model is not None:
        return
    if _load_error is not None:
        raise RuntimeError(_load_error)
    try:
        from faster_whisper import WhisperModel

        # download_root 下是 HuggingFace 的缓存格式（blobs/ + snapshots/），
        # 不能直接喂给 WhisperModel，得先拿到 snapshots 里的真实路径。
        # local_files_only=True 保证只读本地缓存：既避免联网，也绕过
        # huggingface_hub 新版 httpcore 的 TypeError。
        source = MODEL_SIZE
        if MODEL_DIR.exists():
            try:
                from huggingface_hub import snapshot_download

                source = snapshot_download(
                    "Systran/faster-whisper-medium",
                    cache_dir=str(MODEL_DIR),
                    local_files_only=True,
                )
                LOGGER.info("使用本地缓存的模型：%s", source)
            except Exception as exc:
                LOGGER.warning("本地快照不可用，退回按名称加载：%s", exc)
                source = MODEL_SIZE
        _model = WhisperModel(
            source,
            device="cuda",
            compute_type="int8_float16",   # 显存减半，速度更快
            download_root=str(MODEL_DIR),
        )
        LOGGER.info("Whisper 加载完成（%s）", source)
    except Exception as exc:
        _load_error = f"Whisper 加载失败：{type(exc).__name__}: {exc}"
        LOGGER.exception(_load_error)
        raise RuntimeError(_load_error) from exc


def transcribe(audio_bytes: bytes, language: str | None = "zh") -> dict:
    """把一段音频转成文字。

    参数
    ----
    audio_bytes : 音频二进制（webm / wav / mp3 / m4a 都行，av 库能解）
    language    : 指定语言能显著提升准确率；None 表示自动检测

    返回
    ----
    {"text": "...", "language": "zh", "duration": 2.3, "elapsed": 0.9}
    """
    with _lock:
        _load()
        t0 = time.time()

        # faster-whisper 接受文件路径或文件对象，这里用 BytesIO 免落盘
        stream = io.BytesIO(audio_bytes)
        segments, info = _model.transcribe(
            stream,
            language=language,
            beam_size=5,
            vad_filter=True,            # 过滤静音段，避免把电流声识别成字
            vad_parameters={"min_silence_duration_ms": 300},
        )
        text = "".join(seg.text for seg in segments).strip()

    elapsed = round(time.time() - t0, 2)
    LOGGER.info("识别完成 | %r | 语言 %s | 音频 %.1fs | 耗时 %.2fs",
                text, info.language, info.duration, elapsed)
    return {
        "text": text,
        "language": info.language,
        "duration": round(float(info.duration), 2),
        "elapsed": elapsed,
    }


def info():
    import torch
    return {
        "model_dir": str(MODEL_DIR),
        "size": MODEL_SIZE,
        "loaded": _model is not None,
        "load_error": _load_error,
        "vram_allocated_gb": round(torch.cuda.memory_allocated() / 1024**3, 2)
        if torch.cuda.is_available() else 0,
    }
