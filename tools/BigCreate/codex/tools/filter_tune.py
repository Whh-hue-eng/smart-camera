"""滤镜参数调优：在一张标准照片上渲染多组亮度/饱和度偏移，肉眼比较。

不改代码，只是把候选参数画出来看。
用法：python tools/filter_tune.py <图片路径>
"""

from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

AI_HOME = Path(r"D:\camera\AestheticCamera_AI_Module_v1.0")
sys.path.insert(0, str(AI_HOME))

from ai_pipeline.image_utils import decode_jpeg, resize_long_side  # noqa: E402
from ai_pipeline.infer import infer_image                          # noqa: E402

OUT_DIR = Path(__file__).resolve().parent.parent / "verify_out"

# 候选档位：(名称, 亮度偏移, 饱和度偏移)
# 设计原则：每档只主导一个维度，避免两个参数同时拉高导致肤色失真
CANDIDATES = [
    ("NATURAL", 0.00, 0.00),
    ("CLEAR  +bright", +0.12, 0.00),
    ("RICH   +sat", 0.00, +0.18),
    ("SOFT   -sat", +0.04, -0.22),
]


def render(image: np.ndarray, brightness: float, saturation: float) -> np.ndarray:
    scaled = (image.astype("float32") * float(brightness)).clip(0, 255).astype("uint8")
    hsv = cv2.cvtColor(scaled, cv2.COLOR_BGR2HSV).astype("float32")
    hsv[..., 1] = (hsv[..., 1] * float(saturation)).clip(0, 255)
    return cv2.cvtColor(hsv.astype("uint8"), cv2.COLOR_HSV2BGR)


def main() -> int:
    source = Path(sys.argv[1])
    image = resize_long_side(decode_jpeg(source.read_bytes()), 900)
    ai = infer_image(source.read_bytes())
    base_b, base_s = ai["brightness"], ai["saturation"]
    print(f"AI: brightness={base_b} saturation={base_s}  「{ai['note']}」")

    tiles = []
    for name, db, ds in CANDIDATES:
        b = float(np.clip(base_b + db, 0.5, 2.0))
        s = float(np.clip(base_s + ds, 0.0, 2.0))
        label = f"{name}  b={b:.2f} s={s:.2f}"
        tiles.append((label, render(image, b, s), db, ds))

    height = 560
    scaled = [(lab, cv2.resize(t, (int(t.shape[1] * height / t.shape[0]), height))) for lab, t, _, _ in tiles]
    gap = 6
    total_w = sum(t.shape[1] for _, t in scaled) + gap * (len(scaled) - 1)
    canvas = np.full((height + 34, total_w, 3), 245, dtype="uint8")
    x = 0
    for label, tile in scaled:
        canvas[34:, x : x + tile.shape[1]] = tile
        cv2.putText(canvas, label, (x + 6, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (30, 30, 30), 1, cv2.LINE_AA)
        x += tile.shape[1] + gap

    out = OUT_DIR / f"filter_{source.stem[:8]}.jpg"
    cv2.imwrite(str(out), canvas)
    print(f"对比图 -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
