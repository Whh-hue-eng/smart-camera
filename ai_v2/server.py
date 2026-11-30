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

from . import detect, inpaint, intent, runtime, segment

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


class EditAutoRequest(BaseModel):
    image: str = Field(..., description="base64 原图")
    op: str = Field("remove", description="remove / blur")
    target: str = Field("person", description="person / object")
    scope: str = Field("background", description="background 只删主体以外的；all 全删")
    description: str | None = None
    conf: float = Field(0.35, description="检测置信度门槛")
    limit: int = Field(0, description="最多处理几个目标，0 表示不限。先试删 1 个看效果")


class EditAutoResponse(BaseModel):
    ok: bool
    image: str = ""
    mask: str = ""
    preview: str = ""
    detected: list = []
    kept_main: dict | None = None
    removed_count: int = 0
    elapsed_ms: int = 0
    message: str = ""


@app.post("/edit_auto", response_model=EditAutoResponse)
def do_edit_auto(req: EditAutoRequest):
    """不用点，只给指令：自动找出要删的人/物。

    流程：YOLO 检测 → 排除主体 → SAM2 逐个分割 → 合并掩码 → 一次重绘。
    """
    t0 = time.time()
    img = _b64_to_rgb(req.image)
    h, w = img.shape[:2]

    ambiguous = False
    if req.target == "person":
        others, main, all_dets, ambiguous = detect.pick_background_persons(img, conf=req.conf)
        targets = others if req.scope == "background" else [d for d in all_dets if d["cls_id"] == 0]
    else:
        all_dets = detect.detect(img, conf=req.conf)
        targets = all_dets
        main = None

    # 几个人大小接近时，不替用户决定「谁是主体」，把候选交回去让用户选
    if ambiguous and req.limit == 0:
        persons = [d for d in all_dets if d["cls_id"] == 0]
        return EditAutoResponse(
            ok=False,
            elapsed_ms=int((time.time() - t0) * 1000),
            detected=persons,
            kept_main=main,
            message=(
                "检测到多个人物且大小接近，无法判断谁是主体。"
                "请指定保留哪一个（用 /edit 传 point 或 mask），"
                "或设 limit=1 只处理面积最小的那个"
            ),
        )

    if req.limit and req.limit > 0:
        targets = targets[:req.limit]

    if not targets:
        return EditAutoResponse(
            ok=False,
            elapsed_ms=int((time.time() - t0) * 1000),
            detected=all_dets,
            message="没有找到要处理的目标",
        )

    # 逐个分割后合并成一张大掩码
    merged = np.zeros((h, w), dtype=bool)
    for d in targets:
        try:
            m = segment.segment_in_box(img, d["box"])
            merged |= m
        except Exception as exc:
            LOGGER.warning("某个目标分割失败，跳过：%s", exc)

    if not merged.any():
        return EditAutoResponse(
            ok=False,
            elapsed_ms=int((time.time() - t0) * 1000),
            detected=all_dets,
            message="目标分割结果为空",
        )

    # 带框和红色高亮的预览，让用户确认「删的是不是这些」
    preview = img.astype(np.float32)
    preview[merged] = preview[merged] * 0.35 + np.array([255, 60, 60], dtype=np.float32) * 0.65
    preview = np.clip(preview, 0, 255).astype(np.uint8)

    # 面积策略：小的删除，大的虚化。
    # 一次删掉画面 40% 的内容，SDXL 要凭空造一大片场景，必然糊；
    # 而虚化在视觉上更接近真实的大光圈效果，也更稳。
    mask_ratio = float(merged.mean())
    actual_op = req.op
    auto_note = ""
    if req.op == "remove" and mask_ratio > 0.15:
        actual_op = "blur"
        auto_note = f"选中面积 {mask_ratio*100:.0f}%，已自动改为虚化（更自然）"
        LOGGER.info("面积 %.1f%% 超过阈值，自动改为虚化", 100 * mask_ratio)

    try:
        out = inpaint.run(img, merged, actual_op, req.description)
    except Exception as exc:
        LOGGER.exception("自动编辑失败")
        return EditAutoResponse(
            ok=False,
            elapsed_ms=int((time.time() - t0) * 1000),
            detected=all_dets,
            message=f"重绘失败：{type(exc).__name__}",
        )

    elapsed = int((time.time() - t0) * 1000)
    LOGGER.info(
        "自动编辑完成 | %d 个目标 | 面积 %.1f%% | 实际动作 %s | %d ms",
        len(targets), 100 * mask_ratio, actual_op, elapsed,
    )
    return EditAutoResponse(
        ok=True,
        image=_arr_to_b64(out, "JPEG", 92),
        mask=_mask_to_b64(merged),
        preview=_arr_to_b64(preview, "JPEG", 85),
        detected=all_dets,
        kept_main=main,
        removed_count=len(targets),
        elapsed_ms=elapsed,
        message=auto_note,
    )


class BlurBgRequest(BaseModel):
    image: str = Field(..., description="base64 原图")
    strength: float = Field(1.0, description="虚化强度，0.5 轻微 / 1.0 标准 / 1.6 强")


@app.post("/blur_bg", response_model=EditResponse)
def do_blur_bg(req: BlurBgRequest):
    """背景虚化：保住主体清晰，把主体以外全部糊掉。

    和 /edit_auto 正好相反——那个模糊掩码内，这个模糊掩码外。
    不需要生成模型，一条高斯模糊，几百毫秒出图。
    """
    import numpy as np

    t0 = time.time()
    img = _b64_to_rgb(req.image)

    others, main, dets, _ = detect.pick_background_persons(img, conf=0.25)
    if main is None:
        return EditResponse(ok=False, image="", elapsed_ms=int((time.time() - t0) * 1000))

    try:
        subject = segment.segment_in_box(img, main["box"])
    except Exception as exc:
        LOGGER.exception("主体分割失败")
        return EditResponse(ok=False, image="", elapsed_ms=int((time.time() - t0) * 1000))

    # 稍微膨胀主体掩码一圈，避免人像边缘出现"光环"
    from PIL import Image, ImageFilter

    m = Image.fromarray((subject.astype(np.uint8) * 255), "L")
    m = m.filter(ImageFilter.MaxFilter(9))
    subject_wide = np.array(m) > 127

    bg_mask = ~subject_wide

    # strength 通过放大半径实现
    base = max(8, min(img.shape[:2]) // 30)
    radius = int(base * max(0.4, req.strength))

    blurred = Image.fromarray(img).filter(ImageFilter.GaussianBlur(radius=radius))
    soft = Image.fromarray((bg_mask.astype(np.uint8) * 255), "L").filter(
        ImageFilter.GaussianBlur(radius=max(3, radius // 3))
    )
    out = Image.composite(blurred, Image.fromarray(img), soft)

    elapsed = int((time.time() - t0) * 1000)
    LOGGER.info("背景虚化 | 主体面积 %.1f%% | 半径 %d | %d ms", 100 * subject_wide.mean(), radius, elapsed)
    return EditResponse(ok=True, image=_arr_to_b64(np.array(out), "JPEG", 92), elapsed_ms=elapsed)


@app.get("/models")
def models_status():
    return {
        "intent": runtime.info(),
        "segment": segment.info(),
        "inpaint": inpaint.info(),
        "detect": detect.info(),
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
