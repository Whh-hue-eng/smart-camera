"""
端到端预览演示。

调用 infer_image 拿到三个字段，把 brightness / saturation 真正作用到画面上，
生成「美化前 / 美化后」并排对比图，用于确认参数调完是否真的更好看。

用法：
    python demo_preview.py
    python demo_preview.py samples/xxx.jpg
"""

import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from ai_pipeline.infer import infer_image, warmup

OUT_DIR = ROOT / "demo"
FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
]
PANEL_H = 620
HEADER_H = 96


def _font(size):
    for path in FONT_CANDIDATES:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def apply_preview(image_bgr, brightness, saturation):
    """按接口约定把系数作用到画面：亮度乘性，饱和度走 HSV 的 S 通道。"""
    out = np.clip(image_bgr.astype(np.float32) * float(brightness), 0, 255).astype(np.uint8)
    if abs(float(saturation) - 1.0) > 1e-3:
        hsv = cv2.cvtColor(out, cv2.COLOR_BGR2HSV).astype(np.float32)
        hsv[..., 1] = np.clip(hsv[..., 1] * float(saturation), 0, 255)
        out = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR)
    return out


def _fit(image_bgr, height):
    h, w = image_bgr.shape[:2]
    scale = height / float(h)
    return cv2.resize(image_bgr, (max(1, int(w * scale)), height), interpolation=cv2.INTER_AREA)


def compose(title, before, after, result):
    left = _fit(before, PANEL_H)
    right = _fit(after, PANEL_H)
    gap = 16
    width = left.shape[1] + right.shape[1] + gap * 3
    canvas = Image.new("RGB", (width, PANEL_H + HEADER_H + gap), (250, 250, 248))
    draw = ImageDraw.Draw(canvas)

    draw.text((gap, 14), title, font=_font(26), fill=(30, 30, 28))
    detail = (
        f"brightness={result['brightness']}   saturation={result['saturation']}"
        f"   note={result['note']}"
    )
    draw.text((gap, 52), detail, font=_font(20), fill=(90, 90, 86))

    canvas.paste(Image.fromarray(cv2.cvtColor(left, cv2.COLOR_BGR2RGB)), (gap, HEADER_H + gap // 2))
    canvas.paste(
        Image.fromarray(cv2.cvtColor(right, cv2.COLOR_BGR2RGB)),
        (gap * 2 + left.shape[1], HEADER_H + gap // 2),
    )

    draw.text((gap + 8, HEADER_H + gap // 2 + 8), "美化前", font=_font(22), fill=(255, 255, 255))
    draw.text(
        (gap * 2 + left.shape[1] + 8, HEADER_H + gap // 2 + 8),
        "美化后",
        font=_font(22),
        fill=(255, 255, 255),
    )
    return canvas


def _dim(image_bgr, factor):
    return np.clip(image_bgr.astype(np.float32) * factor, 0, 255).astype(np.uint8)


def _encode(image_bgr):
    ok, buffer = cv2.imencode(".jpg", image_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
    if not ok:
        raise RuntimeError("JPEG 编码失败")
    return buffer.tobytes()


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if len(sys.argv) > 1:
        cases = [(Path(p).stem, cv2.imread(p), None) for p in sys.argv[1:]]
    else:
        base = ROOT / "samples" / "a0d4afb8b1045c89c693880b303202c0.jpg"
        other = ROOT / "samples" / "d41258992dcbb47767e3994222b0f1f1.jpg"
        src = cv2.imread(str(base))
        alt = cv2.imread(str(other))
        cases = [
            ("正面人像 · 光线正常", src, None),
            ("正面人像 · 轻微偏暗", src, 0.85),
            ("正面人像 · 明显偏暗", src, 0.65),
            ("正面人像 · 背景杂乱", alt, None),
        ]

    warmup()
    for index, (title, image, dim_factor) in enumerate(cases, start=1):
        if image is None:
            print(f"跳过 {title}：读不到图片")
            continue
        target = _dim(image, dim_factor) if dim_factor else image
        result = infer_image(_encode(target))
        after = apply_preview(
            target, result["brightness"], result["saturation"]
        )
        canvas = compose(title, target, after, result)
        name = f"{index:02d}_{title.replace(' ', '')}.png"
        out_path = OUT_DIR / name
        canvas.save(out_path)
        print(f"{name}  {result}")

    print(f"\n输出目录：{OUT_DIR}")


if __name__ == "__main__":
    main()
