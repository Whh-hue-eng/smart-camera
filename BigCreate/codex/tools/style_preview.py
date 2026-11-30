"""把 AI 参数与几档风格参数渲染到同一张图上，用于肉眼比较。

风格设计原则：**不改 AI 的基础校正**，只在它上面加一个偏移量。
这样"AI 判断该提亮"和"用户想要更浓郁"两件事可以叠加，后端一行不用改。

用法：
    python tools/style_preview.py <图片路径> [输出路径]
"""

from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np

AI_HOME = Path(r"D:\camera\AestheticCamera_AI_Module_v1.0")
sys.path.insert(0, str(AI_HOME))

from ai_pipeline.image_utils import decode_jpeg, resize_long_side   # noqa: E402
from ai_pipeline.infer import infer_image                           # noqa: E402

OUT_DIR = Path(__file__).resolve().parent.parent / "verify_out"

# (显示名, 亮度偏移, 饱和度偏移)。标签用英文，cv2 画不了中文。
STYLES = [
    ("ORIGINAL", None, None),
    ("AI", 0.00, 0.00),
    ("CLEAR", +0.04, +0.06),
    ("RICH", 0.00, +0.12),
    ("SOFT", 0.00, -0.14),
    ("BRIGHT", +0.10, 0.00),
]


def render(image: np.ndarray, brightness: float, saturation: float) -> np.ndarray:
    scaled = (image.astype("float32") * float(brightness)).clip(0, 255).astype("uint8")
    hsv = cv2.cvtColor(scaled, cv2.COLOR_BGR2HSV).astype("float32")
    hsv[..., 1] = (hsv[..., 1] * float(saturation)).clip(0, 255)
    return cv2.cvtColor(hsv.astype("uint8"), cv2.COLOR_HSV2BGR)


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    source = Path(sys.argv[1])
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else OUT_DIR / f"style_{source.stem[:8]}.jpg"

    image = resize_long_side(decode_jpeg(source.read_bytes()), 900)
    result = infer_image(source.read_bytes())
    base_b, base_s = result["brightness"], result["saturation"]
    print(f"AI 判定：brightness={base_b}  saturation={base_s}  「{result['note']}」")

    tiles = []
    for name, db, ds in STYLES:
        if db is None:
            tile, label = image.copy(), "ORIGINAL"
        else:
            b = float(np.clip(base_b + db, 0.5, 2.0))
            s = float(np.clip(base_s + ds, 0.0, 2.0))
            tile, label = render(image, b, s), f"{name}  b={b:.2f} s={s:.2f}"
        tiles.append((label, tile))

    height = 520
    scaled = []
    for label, tile in tiles:
        ratio = height / tile.shape[0]
        resized = cv2.resize(tile, (int(tile.shape[1] * ratio), height), interpolation=cv2.INTER_AREA)
        scaled.append((label, resized))

    gap = 6
    total_w = sum(t.shape[1] for _, t in scaled) + gap * (len(scaled) - 1)
    canvas = np.full((height + 34, total_w, 3), 245, dtype="uint8")
    x = 0
    for label, tile in scaled:
        canvas[34:, x : x + tile.shape[1]] = tile
        cv2.putText(canvas, label, (x + 6, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (40, 40, 40), 1, cv2.LINE_AA)
        x += tile.shape[1] + gap

    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), canvas)
    print(f"对比图 -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
