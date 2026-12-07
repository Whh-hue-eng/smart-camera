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
        # 直接读 snapshots 下的目录即可。
        # 不走 snapshot_download，原因有二：
        #  1. 它会做完整性检查，缺 .gitattributes / README.md 这类无关文件就报错
        #  2. 它一旦联网会触发 httpcore 与 h2 的版本冲突（process() 参数不匹配）
        source = MODEL_SIZE
        if MODEL_DIR.exists():
            snaps = sorted(MODEL_DIR.glob("models--Systran--faster-whisper-medium/snapshots/*"))
            if snaps and (snaps[0] / "model.bin").exists():
                source = str(snaps[0])
                LOGGER.info("使用本地快照：%s", source)
            else:
                LOGGER.warning("本地快照不完整，退回按名称加载（需联网）")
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


def _decode_audio_16k(audio_bytes: bytes):
    """把浏览器录的音频（webm / mp4）解码成 16kHz 单声道的 float32 数组。

    不把文件直接交给 faster-whisper 解码，是因为它内部会调用
    av.open(..., metadata_errors="ignore")，而 PyAV 19 起删掉了这个参数，
    结果每次识别都报 "open() got an unexpected keyword argument 'metadata_errors'"。
    这里自己解码，任何版本的 PyAV 都不受影响。
    """
    import av
    import numpy as np

    chunks = []
    with av.open(io.BytesIO(audio_bytes)) as container:
        audio_streams = container.streams.audio
        if len(audio_streams) == 0:
            raise ValueError("录音里没有音轨")
        resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
        for frame in container.decode(audio_streams[0]):
            for out in resampler.resample(frame):
                chunks.append(out.to_ndarray())
        # 重采样器里可能还留着最后一点数据，取不出来也不影响
        try:
            for out in resampler.resample(None):
                chunks.append(out.to_ndarray())
        except Exception:
            pass

    if not chunks:
        return np.zeros(0, dtype=np.float32)
    # s16 是打包格式，每块形状是 (1, 采样数)，沿采样方向拼接
    pcm = np.concatenate(chunks, axis=1)
    return np.ascontiguousarray(pcm.reshape(-1), dtype=np.float32) / 32768.0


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

        # 先自己解码成数组再交给模型（见 _decode_audio_16k 的说明）。
        # 万一自己解码失败，再退回 faster-whisper 自带的解码（旧版 PyAV 下可用）。
        try:
            audio = _decode_audio_16k(audio_bytes)
            if getattr(audio, "size", 1) == 0:
                raise ValueError("没有解码出声音")
        except Exception as exc:
            LOGGER.warning("自行解码音频失败，改用 faster-whisper 自带解码：%s", exc)
            audio = io.BytesIO(audio_bytes)

        segments, info = _model.transcribe(
            audio,
            language=language,
            beam_size=5,
            # 告诉模型这段录音里会出现哪些词：「超分」「修脸」是自造的短词，
            # 不提示的话容易被写成同音字或繁体字
            initial_prompt="以下是普通话的相机语音指令，例如：超分、修一下脸、背景虚化、"
                           "把瓶子去掉、亮一点、暗一点、暖一点、黑白、复位。",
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
