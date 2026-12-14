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
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware
from PIL import Image
from pydantic import BaseModel, Field

from . import asr, concept, detect, enhance, fluxfill, grounding, inpaint, intent, lama, lexicon, prompt, runtime, segment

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
    """把掩码图转成布尔数组。

    阈值取 10 而不是 127：用户用画笔圈选时前端画的是红色笔迹，
    转灰度后大约 132，边缘抗锯齿会掉到 60~100，用 127 会漏掉边缘。
    SAM2 生成的是纯 0/255，用 10 同样正确。
    """
    raw = base64.b64decode(data.split(",")[-1])
    return np.array(Image.open(io.BytesIO(raw)).convert("L")) > 10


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
    raw: str | None = Field(None, description="用户原话，生成式操作用它保留数量、摆放、大小等修饰")
    dilate: int = Field(16, description="掩码外扩像素")
    force: bool = Field(False, description="用户明确坚持要 P，不再自动转虚化")


class EditResponse(BaseModel):
    ok: bool
    image: str
    elapsed_ms: int
    advice: str = Field("", description="给用户的建议，例如「面积较大，可改用模糊」")
    need_choice: bool = Field(False, description="面积超过阈值时置 true，等用户选 P 还是虚化")
    mask_ratio: float = Field(0.0, description="掩码占画面比例，前端可显示")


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

    # 「P 掉」与「模糊」是两件事，判断权在用户：
    #   . 用户说模糊            → 直接模糊，多大面积都行（这就是他想要的）
    #   . 用户说删除 + 面积小   → 直接删（阈值 8%，实测 13% 填充会留灰块）
    #   . 用户说删除 + 面积大   → 先不执行，返回 need_choice 让用户选
    #   . 用户带 force=true     → 尊重他的选择，坚持删除，只提示可能不自然
    actual_op = req.op
    ratio = float(mask.mean())
    if req.op == "remove" and ratio > 0.08 and not req.force:
        LOGGER.info("掩码 %.1f%% 超过阈值，返回选择项等用户决定", 100 * ratio)
        return EditResponse(
            ok=False,
            image="",
            elapsed_ms=int((time.time() - t0) * 1000),
            need_choice=True,
            mask_ratio=round(ratio, 4),
            advice=(
                f"选中面积 {ratio*100:.0f}%，直接填起来可能不自然。"
                "要继续去掉，还是把这块虚化？"
            ),
        )

    try:
        out = inpaint.run(img, mask, actual_op, _generative_prompt(req.description, req.raw), dilate=req.dilate)
    except Exception as exc:
        LOGGER.exception("编辑失败")
        return EditResponse(ok=False, image="", elapsed_ms=int((time.time() - t0) * 1000))

    elapsed = int((time.time() - t0) * 1000)
    advice = ""
    if req.force and ratio > 0.08:
        advice = "已按你的选择去掉。若边缘看起来不自然，可以撤销后改用虚化"
    return EditResponse(
        ok=True,
        image=_arr_to_b64(out, "JPEG", 92),
        elapsed_ms=elapsed,
        advice=advice,
        mask_ratio=round(ratio, 4),
    )


class EditAutoRequest(BaseModel):
    image: str = Field(..., description="base64 原图")
    op: str = Field("remove", description="remove / blur")
    target: str = Field("person", description="person / object")
    scope: str = Field("background", description="background 只删主体以外的；all 全删")
    description: str | None = None
    raw: str | None = None  # 用户原话，生成式操作用于保留数量、摆放、大小等修饰
    conf: float = Field(0.35, description="检测置信度门槛")
    limit: int = Field(0, description="最多处理几个目标，0 表示不限")
    strength: float = Field(1.0, description="背景虚化强度")
    dilate: int = Field(16, description="掩码外扩像素，用来吃掉物体边缘的半透明带和阴影")
    position: str = Field("auto", description="left/right/center/back/front/auto。指定了方位就删那一个，不指定则突出主体")
    force: bool = Field(False, description="面积超阈值时仍然坚持执行，不再返回 need_choice")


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
    # 这两个之前漏了定义，后端虽然 return 了，但 Pydantic 会把未声明字段丢掉，
    # 前端永远收到 undefined，导致「面积超阈值要不要改虚化」的弹窗从不出现。
    need_choice: bool = False
    mask_ratio: float = 0.0



# Qwen 偶尔会输出中文名，GroundingDINO 的文本编码器对中文支持弱，
# 这里做一层映射兜底。同时把 "object" 这类泛称也挡掉，避免拿着泛词去搜。
_ZH2EN = {
    "瓶子": "bottle", "瓶": "bottle", "杯子": "cup", "茶杯": "cup", "水杯": "cup",
    "衣架": "hanger", "书": "book", "书本": "book", "椅子": "chair", "凳子": "chair",
    "键盘": "keyboard", "手机": "cell phone", "鼠标": "mouse", "遥控器": "remote",
    "花盆": "potted plant", "盆栽": "potted plant", "背包": "backpack", "包": "handbag",
    "雨伞": "umbrella", "眼镜": "glasses", "台灯": "lamp", "玩具": "toy",
    "画": "picture", "相框": "picture", "电视": "tv", "显示器": "tv",
    "沙发": "couch", "桌子": "dining table", "电脑": "laptop", "笔记本": "laptop",
    "香蕉": "banana", "苹果": "apple", "橘子": "orange", "食物": "food",
}

_GENERIC_TARGETS = {"object", "thing", "item", "stuff", "东西", "物体"}


def _english_description(raw: str | None) -> str:
    """把「换成 / 加上」的内容变成英文短语：FLUX 的文本编码器只认英文。

    先查本地中英词表（零延迟），查不到再让指令理解模型翻译一句（约 0.5 秒）。
    """
    t = (raw or "").strip()
    if not t:
        return "object"
    if not lexicon.has_cjk(t):
        return t
    hit = lexicon.find_in_text(t)
    if hit:
        return hit
    try:
        en = runtime.generate(
            [{"role": "user", "content": (
                "把下面的中文短语翻译成简短的英文名词短语，只输出英文本身，不要解释、不要句号：\n" + t
            )}],
            max_new_tokens=32,
        ).strip().strip('"').strip("。").strip()
        if en and not lexicon.has_cjk(en):
            LOGGER.info("生成内容翻译：%s → %s", t, en)
            return en
    except Exception as exc:
        LOGGER.warning("描述翻译失败，直接用原文：%s", exc)
    return t


def _generative_prompt(description: str | None, raw: str | None) -> str:
    """生成式编辑的提示词：优先按用户的整句话翻译，保留数量、摆放、大小等修饰。

    只给名词会丢信息——「把书包换成一沓竖着放的书」若只翻成 books，
    模型只能随便画，用户要的排列方式就没了。
    """
    raw_text = (raw or "").strip()
    if raw_text and lexicon.has_cjk(raw_text):
        try:
            en = runtime.generate(
                [{"role": "user", "content": prompt.GENERATIVE_TRANSLATE + raw_text}],
                max_new_tokens=48,
            ).strip().strip('"').strip().rstrip(".")
            if en and not lexicon.has_cjk(en):
                LOGGER.info("生成提示词（整句翻译）：%s → %s", raw_text, en)
                return en
        except Exception as exc:
            LOGGER.warning("整句翻译失败，退回名词翻译：%s", exc)
    return _english_description(description)


def _normalize_target(raw: str) -> str:
    """把用户/模型给的目标名规整成 GroundingDINO 能用的英文词。"""
    t = (raw or "").strip()
    if not t:
        return "person"
    if t in _GENERIC_TARGETS:
        # 泛称没法定位，交给调用方走「请点一下」的兜底
        return ""
    return _ZH2EN.get(t, t)

@app.post("/edit_auto", response_model=EditAutoResponse)
def do_edit_auto(req: EditAutoRequest):
    """不用点，只给指令：突出主体。

    原本想「逐个分割每个路人再合并掩码」，但实测失败率很高：
    SAM2 对每个人各分一次，其中任何一个分错（比如只分出半张脸），
    合并后整片区域就废了。

    改成「只分主体 + 背景全糊」：
    只依赖一次分割，只要主体对，背景糊成什么样都无所谓，
    而且效果更像真实的大光圈景深，不是「打马赛克」。
    """
    import numpy as np

    t0 = time.time()
    img = _b64_to_rgb(req.image)
    h, w = img.shape[:2]

    target = _normalize_target(req.target)
    if not target:
        return EditAutoResponse(
            ok=False,
            elapsed_ms=int((time.time() - t0) * 1000),
            message="不确定要处理哪个东西，请说得具体一点，或直接点一下它",
        )

    all_dets = detect.detect(img, conf=req.conf)

    # 指定了具体类别（瓶子、水杯、椅子…）：找到该类别的实例，走删除
    if target not in ("person", "background", "bg"):
        hits = [d for d in all_dets if d["cls"] == target]

        # 找物体的三级顺序：
        #   1. YOLO：认 COCO 那 80 类，最快
        #   2. SAM 3：YOLO 没找到时，按描述直接找出物体和轮廓（一步完成，不用再描边）
        #   3. GroundingDINO + SAM2：SAM 3 也没有结果时的最后一道
        if not hits and concept.available():
            try:
                hits = concept.detect(img, target)
                if hits:
                    LOGGER.info("YOLO 未命中，SAM 3 找到 %d 个「%s」", len(hits), req.target)
            except Exception as exc:
                LOGGER.warning("SAM 3 不可用：%s", exc)

        if not hits:
            try:
                # 用规整后的英文词去搜（模型偶尔会直接输出中文，GroundingDINO 对中文支持弱）。
                # 这是最后一道，门槛比默认高：实测它在没有目标物体的图里也会「找到」，
                # 门槛从 0.28 提到 0.35 可以去掉一部分这种误认。
                hits = grounding.detect(img, target, box_threshold=0.35, text_threshold=0.3)
                if hits:
                    LOGGER.info("前两级未命中，GroundingDINO 找到 %d 个「%s」", len(hits), req.target)
            except Exception as exc:
                LOGGER.warning("GroundingDINO 不可用：%s", exc)

        if not hits:
            # 不再罗列「当前能识别的有 xxx」——用户会误以为系统只能识别那几类。
            # 实际上前两级没有类别限制，只是这张图没找到。
            return EditAutoResponse(
                ok=False,
                elapsed_ms=int((time.time() - t0) * 1000),
                detected=all_dets,
                message=f"这张图里没找到「{req.target}」，可以直接点一下它或圈一圈",
            )

        pick = max(hits, key=lambda d: d["area_ratio"])
        try:
            # SAM 3 的结果自带精确轮廓，直接使用；方框结果再交给 SAM2 描一遍
            if pick.get("mask") is not None:
                mask = pick["mask"]
            else:
                mask = segment.segment_in_box(img, pick["box"])
        except Exception:
            LOGGER.exception("分割失败")
            return EditAutoResponse(
                ok=False, elapsed_ms=int((time.time() - t0) * 1000),
                detected=all_dets, message="分割失败",
            )

        ratio = float(mask.mean())
        if ratio > 0.08 and not req.force and req.op in ("remove", "blur"):
            # 也要给预览图：用户得先看到「选中了哪块」，才好判断要不要继续
            prev_img = img.astype(np.float32)
            prev_img[mask] = prev_img[mask] * 0.35 + np.array([255, 60, 60], dtype=np.float32) * 0.65
            return EditAutoResponse(
                ok=False,
                preview=_arr_to_b64(np.clip(prev_img, 0, 255).astype(np.uint8), "JPEG", 85),
                mask=_mask_to_b64(mask),
                elapsed_ms=int((time.time() - t0) * 1000),
                detected=all_dets,
                kept_main=pick,
                need_choice=True,
                mask_ratio=round(ratio, 4),
                message=f"「{req.target}」占画面 {ratio*100:.0f}%，直接去掉可能不自然，改成虚化？",
            )

        actual = "blur" if (ratio > 0.08 and req.force and req.op == "blur") else "remove"
        if req.op in ("replace", "add", "recolor"):
            # 生成式操作：保留用户要的动作，绝不能降级成「去掉」
            actual = req.op
        try:
            desc_en = _generative_prompt(req.description, req.raw)
            if actual == "recolor" and target and not req.raw:
                # 改颜色必须把东西的名字一起给模型（「red umbrella」而不是「red colored object」），
                # 否则它不知道要保留什么，会画成一个不相干的东西
                desc_en = f"{desc_en} {target}"
            out = inpaint.run(img, mask, actual, desc_en, dilate=req.dilate)
        except Exception:
            LOGGER.exception("处理失败")
            return EditAutoResponse(
                ok=False, elapsed_ms=int((time.time() - t0) * 1000),
                detected=all_dets, message="重绘失败",
            )

        prev = img.astype(np.float32)
        prev[mask] = prev[mask] * 0.35 + np.array([255, 60, 60], dtype=np.float32) * 0.65
        elapsed = int((time.time() - t0) * 1000)
        LOGGER.info("类别删除 | %s | 面积 %.1f%% | %d ms", req.target, 100 * ratio, elapsed)
        return EditAutoResponse(
            ok=True,
            image=_arr_to_b64(np.array(out), "JPEG", 92),
            mask=_mask_to_b64(mask),
            preview=_arr_to_b64(np.clip(prev, 0, 255).astype(np.uint8), "JPEG", 85),
            detected=all_dets,
            removed_count=1,
            elapsed_ms=elapsed,
            message=f"已处理「{req.target}」（占画面 {ratio*100:.0f}%）",
        )

    # 用户说了方位：「把左边那个人 P 掉」——就删那一个，不替他判断谁是主体
    if req.position and req.position != "auto":
        persons = [d for d in all_dets if d["cls_id"] == 0]
        target = detect.pick_by_position(persons, req.position)
        if target is None:
            return EditAutoResponse(
                ok=False,
                elapsed_ms=int((time.time() - t0) * 1000),
                detected=all_dets,
                message=f"按方位「{req.position}」没有找到人物",
            )

        try:
            mask = segment.segment_in_box(img, target["box"])
        except Exception:
            LOGGER.exception("分割失败")
            return EditAutoResponse(
                ok=False, elapsed_ms=int((time.time() - t0) * 1000),
                detected=all_dets, message="分割失败",
            )

        # 明确说了「去掉」，就走删除，不自动转虚化——但面积大时提醒一句
        try:
            out = inpaint.run(img, mask, "remove", req.description, dilate=req.dilate)
        except Exception:
            LOGGER.exception("删除失败")
            return EditAutoResponse(
                ok=False, elapsed_ms=int((time.time() - t0) * 1000),
                detected=all_dets, message="重绘失败",
            )

        prev = img.astype(np.float32)
        prev[mask] = prev[mask] * 0.35 + np.array([255, 60, 60], dtype=np.float32) * 0.65
        prev = np.clip(prev, 0, 255).astype(np.uint8)

        elapsed = int((time.time() - t0) * 1000)
        ratio = float(mask.mean())
        note = f"已按「{req.position}」删除 1 个目标（占画面 {ratio*100:.0f}%）"
        if ratio > 0.15:
            note += "；面积较大，边缘可能不够自然"
        LOGGER.info("方位删除 | %s | 面积 %.1f%% | %d ms", req.position, 100 * ratio, elapsed)
        return EditAutoResponse(
            ok=True,
            image=_arr_to_b64(np.array(out), "JPEG", 92),
            mask=_mask_to_b64(mask),
            preview=_arr_to_b64(prev, "JPEG", 85),
            detected=all_dets,
            removed_count=1,
            elapsed_ms=elapsed,
            message=note,
        )

    others, main, _, ambiguous = detect.pick_background_persons(img, conf=req.conf, dets=all_dets)

    if main is None:
        return EditAutoResponse(
            ok=False,
            elapsed_ms=int((time.time() - t0) * 1000),
            detected=all_dets,
            message="画面里没有检测到人物",
        )

    # 几个人大小接近时，谁是主体是审美判断，交回用户
    if ambiguous and req.limit == 0:
        persons = [d for d in all_dets if d["cls_id"] == 0]
        return EditAutoResponse(
            ok=False,
            elapsed_ms=int((time.time() - t0) * 1000),
            detected=persons,
            kept_main=main,
            message="检测到多个人物且大小接近，无法判断谁是主体，请指定保留哪一个",
        )

    # 只分割主体这一下
    try:
        subject = segment.segment_in_box(img, main["box"])
    except Exception as exc:
        LOGGER.exception("主体分割失败")
        return EditAutoResponse(
            ok=False, elapsed_ms=int((time.time() - t0) * 1000),
            detected=all_dets, message="主体分割失败",
        )

    from PIL import Image, ImageFilter

    # 掩码膨胀几像素，避免主体边缘出现「清晰的人 + 一圈糊边」的光环
    m = Image.fromarray((subject.astype(np.uint8) * 255), "L")
    m = m.filter(ImageFilter.MaxFilter(11))
    subject_wide = np.array(m) > 127

    bg_mask = ~subject_wide
    if bg_mask.mean() < 0.02:
        return EditAutoResponse(
            ok=False, elapsed_ms=int((time.time() - t0) * 1000),
            detected=all_dets,
            message="主体几乎占满画面，没有可虚化的背景",
        )

    base = max(8, min(h, w) // 30)
    radius = int(base * max(0.6, req.strength if hasattr(req, "strength") else 1.0))

    blurred = Image.fromarray(img).filter(ImageFilter.GaussianBlur(radius=radius))
    # 羽化半径取半径的一半，过渡带更宽；太窄会在主体周围留下明显分界线
    soft = Image.fromarray((bg_mask.astype(np.uint8) * 255), "L").filter(
        ImageFilter.GaussianBlur(radius=max(5, radius // 2))
    )
    out = Image.composite(blurred, Image.fromarray(img), soft)
    out_arr = np.array(out)

    # 给用户看的预览：背景铺一层淡红，说明「这些地方会被糊」
    preview = img.astype(np.float32)
    preview[bg_mask] = preview[bg_mask] * 0.72 + np.array([255, 90, 90], dtype=np.float32) * 0.28
    preview = np.clip(preview, 0, 255).astype(np.uint8)

    elapsed = int((time.time() - t0) * 1000)
    LOGGER.info(
        "主体突出完成 | 主体 %.1f%% | 背景 %.1f%% | 半径 %d | %d ms",
        100 * subject_wide.mean(), 100 * bg_mask.mean(), radius, elapsed,
    )
    return EditAutoResponse(
        ok=True,
        image=_arr_to_b64(out_arr, "JPEG", 92),
        mask=_mask_to_b64(bg_mask),
        preview=_arr_to_b64(preview, "JPEG", 85),
        detected=all_dets,
        kept_main=main,
        removed_count=len(others),
        elapsed_ms=elapsed,
        message=f"已突出主体，背景虚化（半径 {radius}，{len(others)} 个路人变糊）",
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
    # 羽化半径取半径的一半，过渡带更宽；太窄会在主体周围留下明显分界线
    soft = Image.fromarray((bg_mask.astype(np.uint8) * 255), "L").filter(
        ImageFilter.GaussianBlur(radius=max(5, radius // 2))
    )
    out = Image.composite(blurred, Image.fromarray(img), soft)

    elapsed = int((time.time() - t0) * 1000)
    LOGGER.info("背景虚化 | 主体面积 %.1f%% | 半径 %d | %d ms", 100 * subject_wide.mean(), radius, elapsed)
    return EditResponse(ok=True, image=_arr_to_b64(np.array(out), "JPEG", 92), elapsed_ms=elapsed)


class EnhanceRequest(BaseModel):
    image: str = Field(..., description="base64 原图")
    op: str = Field("upscale", description="upscale 超分 / face 人脸修复")
    scale: float = Field(2.0, description="超分倍数，2 或 4")


class EnhanceResponse(BaseModel):
    ok: bool
    image: str
    elapsed_ms: int
    faces: int = 0
    message: str = ""


@app.post("/enhance", response_model=EnhanceResponse)
def do_enhance(req: EnhanceRequest):
    """画质增强：放大 或 修脸。"""
    t0 = time.time()
    img = _b64_to_rgb(req.image)

    try:
        if req.op == "upscale":
            # 4 倍太慢且收益边际，默认 2 倍
            # 只接受 2 和 4。Real-ESRGAN 底层是 4 倍模型，
            # 超过 4 的部分只是插值拉伸，细节不会增加，给用户多选项只会造成困惑。
            scale = 4.0 if float(req.scale or 4) >= 3 else 2.0
            out = enhance.upscale(img, scale)
            elapsed = int((time.time() - t0) * 1000)
            LOGGER.info("超分 | %s → %s | %d ms", img.shape[:2], out.shape[:2], elapsed)
            return EnhanceResponse(
                ok=True, image=_arr_to_b64(out, "JPEG", 92), elapsed_ms=elapsed,
                message=f"已放大 {scale:.0f} 倍（{img.shape[1]}×{img.shape[0]} → {out.shape[1]}×{out.shape[0]}）",
            )

        if req.op == "face":
            out, faces = enhance.restore_face(img)
            elapsed = int((time.time() - t0) * 1000)
            if faces == 0:
                return EnhanceResponse(
                    ok=False, image="", elapsed_ms=elapsed, faces=0,
                    message="这张图里没检测到人脸",
                )
            return EnhanceResponse(
                ok=True, image=_arr_to_b64(out, "JPEG", 92), elapsed_ms=elapsed,
                faces=faces, message=f"修复了 {faces} 张脸",
            )

        return EnhanceResponse(ok=False, image="", elapsed_ms=0, message=f"未知操作 {req.op}")
    except Exception as exc:
        LOGGER.exception("画质增强失败")
        return EnhanceResponse(
            ok=False, image="", elapsed_ms=int((time.time() - t0) * 1000),
            message=f"{type(exc).__name__}: {exc}",
        )


class AsrRequest(BaseModel):
    audio: str = Field(..., description="base64 音频（webm/wav/mp3/m4a 均可）")


class AsrResponse(BaseModel):
    ok: bool
    text: str = ""
    language: str = ""
    duration: float = 0.0
    elapsed: float = 0.0
    message: str = ""


@app.post("/asr", response_model=AsrResponse)
def do_asr(req: AsrRequest):
    """录音转文字。国产安卓浏览器没有语音识别时，走这条路。"""
    try:
        raw = base64.b64decode(req.audio.split(",")[-1])
    except Exception:
        return AsrResponse(ok=False, message="音频解码失败")

    # 10MB 约等于 5 分钟 webm，超过就没必要了
    if len(raw) > 10 * 1024 * 1024:
        return AsrResponse(ok=False, message="音频太长（上限 10MB）")

    if len(raw) < 800:
        return AsrResponse(ok=False, message="音频太短，没录到声音")

    try:
        result = asr.transcribe(raw)
    except Exception as exc:
        LOGGER.exception("语音识别失败")
        return AsrResponse(ok=False, message=f"{type(exc).__name__}: {exc}")

    if not result["text"]:
        return AsrResponse(
            ok=False, duration=result["duration"], elapsed=result["elapsed"],
            message="没听清，再说一遍？",
        )

    return AsrResponse(ok=True, **result)


@app.get("/models")
def models_status():
    return {
        "intent": runtime.info(),
        "segment": segment.info(),
        "inpaint": inpaint.info(),
        "detect": detect.info(),
        "lama": lama.info(),
        "enhance": enhance.info(),
        "asr": asr.info(),
        "grounding": grounding.info(),
        "sam3": concept.info(),
        "flux": fluxfill.info(),
    }


@app.on_event("startup")
def _startup_warmup():
    """后台预热，避免第一条真实请求等 10 秒加载。"""
    def _run():
        time.sleep(0.5)
        LOGGER.info("开始预热模型…")
        runtime.warmup()
        segment._load()
        try:
            lama._load()
        except Exception as exc:
            LOGGER.warning("LaMa 未能预热：%s", exc)
        # 生成式任务已改用 FLUX.1-Fill（SDXL 已删除）。FLUX 的预热放在本轮最后，
        # 见下方：它闲置时权重在内存里，不占显存。
        import contextlib
        import torch
        for name, module, loader in (
            ("YOLO", detect, detect._load),
            ("Whisper", asr, asr._load),
            ("GroundingDINO", grounding, grounding._load),
            ("SAM 3", concept, concept._load),
            ("Real-ESRGAN", enhance, enhance._load_esrgan),
            ("GFPGAN", enhance, enhance._load_gfpgan),
        ):
            try:
                with getattr(module, "_lock", contextlib.nullcontext()):
                    loader()
                LOGGER.info("%s 预热完成", name)
            except Exception as exc:
                LOGGER.warning("%s 未能预热：%s", name, exc)
        LOGGER.info("预热结束，显存占用 %.1f GB", torch.cuda.memory_allocated() / 1024 ** 3 if torch.cuda.is_available() else 0)
        # FLUX 放在最后预热：它开了组件级 CPU offload，闲置时权重在内存里、几乎不占显存，
        # 提前加载好可以避免第一次「换成 / 加上」时等三分钟。权重不在就跳过。
        if fluxfill.available():
            try:
                fluxfill._load()
                LOGGER.info("FLUX 预热完成（闲置时权重在内存，不占显存）")
            except Exception as exc:
                LOGGER.warning("FLUX 未能预热：%s", exc)
    threading.Thread(target=_run, daemon=True).start()


# ============================================================
# 前端静态文件：让 API 和页面同源
# 这样手机上打开 https://xxx 就能同时访问页面和接口，
# 不再有跨域、也不再需要单独跑一个静态服务器。
# 必须放在所有路由之后定义，否则 "/" 会吞掉 API 请求。
# ============================================================
_FRONTEND_DIR = Path(__file__).resolve().parent.parent / "smart camera"
if _FRONTEND_DIR.exists():
    # HTML / CSS / JS 一律不缓存。
    # 手机浏览器会把 index.html 缓存起来，改了前端却看不到变化，
    # 每次都要用户手动清缓存，这在演示时非常要命。
    # 静态资源本来就不大，不缓存对速度影响可以忽略。
    class _NoCacheHTML(BaseHTTPMiddleware):
        async def dispatch(self, request, call_next):
            response = await call_next(request)
            path = request.url.path
            if path.endswith((".html", ".css", ".js")) or path in ("", "/"):
                response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
                response.headers["Pragma"] = "no-cache"
                response.headers["Expires"] = "0"
            return response

    app.add_middleware(_NoCacheHTML)
    app.mount("/", StaticFiles(directory=str(_FRONTEND_DIR), html=True), name="frontend")
    LOGGER.info("前端已挂载：%s", _FRONTEND_DIR)
else:
    LOGGER.warning("未找到前端目录 %s，仅提供 API", _FRONTEND_DIR)
