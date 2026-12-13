"""FLUX.1-Fill 的第二轮实验：提示词对「去掉」的影响，以及「换成」「加上」是否可用。

服务器上运行（先暂停服务）：PYTHONPATH=. python tools/test_flux_prompts.py
输出：/tmp/fluxcmp2/*.jpg（左原图｜右结果）
"""
from __future__ import annotations

import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from ai_v2 import concept, fluxfill

PHOTOS = Path("/root/autodl-tmp/user_photos")
OUT = Path("/tmp/fluxcmp2")
OUT.mkdir(exist_ok=True)

# 去掉：同一把雨伞，三种提示词策略
REMOVALS = [
    ("R1_short", "empty white tiled wall"),
    ("R2_instruction", "remove the black umbrella and restore the plain white tiled wall behind it"),
    ("R3_texture", "white ceramic wall tiles with thin grout lines, nothing else, no objects"),
]
# 换成别的 / 加上东西：这类任务本来就需要模型画东西
EDITS = [
    ("replace_bottle", "bottle.jpg", "bottle", "a red aluminum soda can"),
    ("replace_backpack", "backpack.jpg", "backpack", "a stack of three hardcover books"),
]


def load(name: str) -> np.ndarray:
    pil = Image.open(PHOTOS / name).convert("RGB")
    pil.thumbnail((960, 960))
    return np.array(pil)


def save(tag: str, img: np.ndarray, out: np.ndarray, note: str) -> None:
    h = 560
    tiles = [Image.fromarray(x) for x in (img, out)]
    tiles = [x.resize((int(x.width * h / x.height), h)) for x in tiles]
    canvas = Image.new("RGB", (sum(x.width for x in tiles) + 12, h + 24), "white")
    d = ImageDraw.Draw(canvas)
    x = 0
    for tile, label in zip(tiles, ["original", tag]):
        canvas.paste(tile, (x, 24))
        d.text((x + 6, 6), label, fill="black")
        x += tile.width + 12
    canvas.save(OUT / f"{tag}.jpg", quality=90)
    print(f"  保存 {tag}.jpg（{note}）", flush=True)


def main() -> None:
    img = load("umbrella.jpg")
    mask = concept.detect(img, "umbrella")[0]["mask"]
    print(f"雨伞掩码 {100 * mask.mean():.0f}%", flush=True)
    for tag, prompt in REMOVALS:
        t = time.time()
        out = fluxfill.run(img, mask, prompt)
        print(f"{tag} 用时 {time.time() - t:.1f}s", flush=True)
        save(tag, img, out, prompt[:60])

    for tag, name, target, prompt in EDITS:
        img = load(name)
        mask = concept.detect(img, target)[0]["mask"]
        t = time.time()
        out = fluxfill.run(img, mask, prompt)
        print(f"{tag} 用时 {time.time() - t:.1f}s", flush=True)
        save(tag, img, out, prompt)

    # 加上东西：在瓶子的那张图里，选墙上的一块空白区域
    img = load("bottle.jpg")
    h, w = img.shape[:2]
    mask = np.zeros((h, w), bool)
    mask[int(h * 0.15):int(h * 0.40), int(w * 0.55):int(w * 0.85)] = True
    t = time.time()
    out = fluxfill.run(img, mask, "a framed landscape painting hanging on the white wall")
    print(f"add_painting 用时 {time.time() - t:.1f}s", flush=True)
    save("add_painting", img, out, "framed painting")
    print("ROUND2_DONE", flush=True)


if __name__ == "__main__":
    main()
