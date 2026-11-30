"""指令解析服务。

最小可用：两个接口
- GET  /health     看模型加载状态和显存
- POST /interpret  一句话 → 指令

启动：
    uvicorn ai_v2.server:app --host 0.0.0.0 --port 8000
"""

import base64
import io
import logging
import threading
import time

import numpy as np
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from PIL import Image
from pydantic import BaseModel, Field

from . import inpaint, intent, runtime, segment

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s | %(message)s",
)
LOGGER = logging.getLogger(__name__)

app = FastAPI(title="摄影指令解析服务", version="2.0.0")

# 本地开发时前端在 8443、后端在 8000，需要放行跨域
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class InterpretRequest(BaseModel):
    text: str = Field(..., description="用户说的原话，中文口语")


class InterpretResponse(BaseModel):
    ok: bool
    command: dict
    elapsed_ms: int


@app.get("/health")
def health():
    return {"status": "ok", "runtime": runtime.info()}


@app.post("/warmup")
def warmup():
    ok = runtime.warmup()
    return {"ok": ok, "runtime": runtime.info()}


@app.post("/interpret", response_model=InterpretResponse)
def do_interpret(req: InterpretRequest):
    t0 = time.time()
    cmd = intent.interpret(req.text)
    payload = intent.to_frontend(cmd)
    elapsed = int((time.time() - t0) * 1000)
    LOGGER.info("请求完成 | %r → %s | %d ms", req.text, payload.get("type"), elapsed)
    return InterpretResponse(ok=payload.get("type") != "unknown", command=payload, elapsed_ms=elapsed)


# ============================================================
# 图像编辑：两段式，先分割让用户确认，再重绘
# ============================================================


def _b64_to_rgb(data: str) -> np.ndarray:
    raw = base64.b64decode(data.split(",")[-1])
    return np.array(Image.open(io.BytesIO(raw)).convert("RGB"))


def _arr_to_b64(arr: np.ndarray, fmt: str = "JPEG", quality: int = 92) -> str:
    buf = io.BytesIO()
    img = Image.fromarray(arr)
    if fmt == "JPEG":
        img.save(buf, format="JPEG", quality=quality)
    else:
        img.save(buf, format=fmt)
    return base64.b64encode(buf.getvalue()).decode()


def _mask_to_b64(mask: np.ndarray) -> str:
    """掩码存成灰度 PNG，体积小且无损。"""
    buf = io.BytesIO()
    Image.fromarray((mask.astype(np.uint8) * 255), mode="L").save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


def _b64_to_mask(data: str) -> np.ndarray:
    raw = base64.b64decode(data.split(",")[-1])
    return np.array(Image.open(io.BytesIO(raw)).convert("L")) > 127


class SegmentRequest(BaseModel):
    image: str = Field(..., description="base64 图片")
    point: list[float] = Field(..., description="[x, y]，归一化到 0~1")


class SegmentResponse(BaseModel):
    ok: bool
    mask: str
    preview: str = Field(..., description="带红色高亮的预览图，让用户确认选对了没有")
    area_ratio: float
    elapsed_ms: int


class EditRequest(BaseModel):
    image: str = Field(..., description="base64 原图")
    mask: str = Field(..., description="base64 掩码，白色为要重绘的区域")
    op: str = Field("remove", description="remove/replace/add/recolor/blur/outpaint")
    description: str | None = Field(None, description="replace/add/recolor 时必填")


class EditResponse(BaseModel):
    ok: bool
    image: str
    elapsed_ms: int


@app.post("/segment", response_model=SegmentResponse)
def do_segment(req: SegmentRequest):
    import numpy as np  # 局部再引一次，避免顶层顺序问题

    t0 = time.time()
    img = _b64_to_rgb(req.image)
    h, w = img.shape[:2]
    x = float(np.clip(req.point[0], 0, 1)) * (w - 1)
    y = float(np.clip(req.point[1], 0, 1)) * (h - 1)

    mask = segment.segment_at_point(img, x, y)

    # 红色半透明高亮，前端拿这张图直接盖在画面上让用户看「选中了什么」
    preview = img.astype(np.float32)
    preview[mask] = preview[mask] * 0.35 + np.array([255, 60, 60], dtype=np.float32) * 0.65
    preview = np.clip(preview, 0, 255).astype(np.uint8)

    elapsed = int((time.time() - t0) * 1000)
    LOGGER.info("分割 | 面积占比 %.1f%% | %d ms", 100 * mask.mean(), elapsed)
    return SegmentResponse(
        ok=True,
        mask=_mask_to_b64(mask),
        preview=_arr_to_b64(preview, "JPEG", 85),
        area_ratio=round(float(mask.mean()), 4),
        elapsed_ms=elapsed,
    )


@app.post("/edit", response_model=EditResponse)
def do_edit(req: EditRequest):
    t0 = time.time()
    img = _b64_to_rgb(req.image)
    mask = _b64_to_mask(req.mask)

    if mask.shape[:2] != img.shape[:2]:
        return EditResponse(ok=False, image="", elapsed_ms=0)

    try:
        out = inpaint.run(img, mask, req.op, req.description)
    except Exception as exc:
        LOGGER.exception("编辑失败")
        return EditResponse(ok=False, image="", elapsed_ms=int((time.time() - t0) * 1000))

    elapsed = int((time.time() - t0) * 1000)
    return EditResponse(ok=True, image=_arr_to_b64(out, "JPEG", 92), elapsed_ms=elapsed)


@app.get("/models")
def models_status():
    return {
        "intent": runtime.info(),
        "segment": segment.info(),
        "inpaint": inpaint.info(),
    }


@app.on_event("startup")
def _startup_warmup():
    """后台预热，避免第一条真实请求等 10 秒加载。"""
    def _run():
        time.sleep(0.5)
        LOGGER.info("开始预热模型…")
        runtime.warmup()
        segment._load()
        # SDXL 6.5GB，加载慢但只发生一次；先加载着，第一次编辑就不用干等
        try:
            inpaint._load()
        except Exception as exc:
            LOGGER.warning("SDXL 未能预热：%s", exc)
    threading.Thread(target=_run, daemon=True).start()
