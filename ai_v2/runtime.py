"""纯文本模型的加载与推理。

相比 v1 的多模态加载，这里简单很多：
- 不需要 processor（图片预处理）
- 不需要视觉编码器
- 输入只有文本 token

Qwen2.5-3B-Instruct 约 6 GB 显存，float16 加载。
"""

import logging
import os
import threading
import time
from pathlib import Path

LOGGER = logging.getLogger(__name__)

# 默认路径与服务器上的布局一致；本地跑测试时用环境变量覆盖
_DEFAULT_DIR = Path(__file__).resolve().parent.parent / "models" / "Qwen2.5-3B-Instruct"
MODEL_DIR = Path(os.getenv("INTENT_MODEL_DIR", str(_DEFAULT_DIR)))

_lock = threading.Lock()
_model = None
_tokenizer = None
_load_error = None
_loaded_at = None


def _load():
    """惰性加载，只加载一次。失败时记录原因，后续调用直接抛同一异常。"""
    global _model, _tokenizer, _load_error, _loaded_at
    if _model is not None:
        return
    if _load_error is not None:
        raise RuntimeError(_load_error)

    from transformers import AutoModelForCausalLM, AutoTokenizer

    if not MODEL_DIR.exists():
        _load_error = f"模型目录不存在：{MODEL_DIR}"
        raise RuntimeError(_load_error)

    t0 = time.time()
    try:
        _tokenizer = AutoTokenizer.from_pretrained(str(MODEL_DIR), trust_remote_code=True)
        # transformers 4.56+ 用 dtype=，旧版用 torch_dtype=，两种都试
        try:
            _model = AutoModelForCausalLM.from_pretrained(
                str(MODEL_DIR), dtype="float16", device_map="cuda", trust_remote_code=True
            )
        except TypeError:
            import torch
            _model = AutoModelForCausalLM.from_pretrained(
                str(MODEL_DIR), torch_dtype=torch.float16, device_map="cuda", trust_remote_code=True
            )
        _model.eval()
    except Exception as exc:  # 显存不够、权重损坏、版本不兼容都会到这里
        _load_error = f"模型加载失败：{type(exc).__name__}: {exc}"
        LOGGER.exception(_load_error)
        raise RuntimeError(_load_error) from exc

    _loaded_at = time.time()
    LOGGER.info("模型加载完成，耗时 %.1f 秒，目录 %s", _loaded_at - t0, MODEL_DIR)


def generate(messages, max_new_tokens: int = 96) -> str:
    """给一段对话，返回模型生成的文本。

    指令很短（一个 JSON），96 个 token 足够；温度取 0 保证同一句话每次结果一致。
    """
    with _lock:
        _load()
        text = _tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        inputs = _tokenizer([text], return_tensors="pt").to("cuda")
        prompt_len = inputs["input_ids"].shape[1]

        with _no_grad():
            out = _model.generate(
                **inputs,
                max_new_tokens=max_new_tokens,
                do_sample=False,          # 贪心解码：同一输入永远同一输出
                repetition_penalty=1.05,
            )

        new_tokens = out[0][prompt_len:]
        return _tokenizer.decode(new_tokens, skip_special_tokens=True).strip()


class _no_grad:
    """避免顶层 import torch，本地没装 torch 时也能导入本模块做单元测试。"""

    def __enter__(self):
        import torch
        self._ctx = torch.no_grad()
        self._ctx.__enter__()
        return self

    def __exit__(self, *exc):
        return self._ctx.__exit__(*exc)


def offload():
    """把模型临时挪到内存，让出约 6 GB 显存。

    给 FLUX 这种一次性要吃十几 GB 显存的生成式任务用：
    跑之前 offload()，跑完 restore()。指令理解不在生成过程中使用，挪动不影响结果。
    """
    if _model is None:
        return
    import torch

    with _lock:
        _model.to("cpu")
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        LOGGER.info("指令理解模型已挪到内存，为生成式任务让出显存")


def restore():
    """offload() 之后把模型挪回显卡。"""
    if _model is None:
        return
    with _lock:
        _model.to("cuda")
        LOGGER.info("指令理解模型已挪回显卡")


def info():
    """返回运行时状态，供 /health 接口使用。"""
    import torch
    return {
        "model_dir": str(MODEL_DIR),
        "loaded": _model is not None,
        "load_error": _load_error,
        "cuda": torch.cuda.is_available(),
        "vram_allocated_gb": round(torch.cuda.memory_allocated() / 1024**3, 2) if torch.cuda.is_available() else 0,
    }


def warmup():
    """预热一次，避免第一条真实请求等模型加载。"""
    try:
        generate([{"role": "user", "content": "亮一点"}], max_new_tokens=32)
        return True
    except Exception as exc:
        LOGGER.warning("预热失败：%s", exc)
        return False
