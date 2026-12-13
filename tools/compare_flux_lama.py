"""在同一批真实图片、同一块选中区域上对比 LaMa 与 FLUX.1-Fill 的填补效果。

用法（服务器上，先暂停服务再跑，避免争显存）：
    python tools/compare_flux_lama.py

输出：/tmp/fluxcmp/<名字>_对比.jpg（左原图｜中 LaMa｜右 FLUX），并打印耗时与显存峰值。
"""
from __future__ import annotations

import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from ai_v2 import concept, inpaint, fluxfill

PHOTO_DIR = Path("/root/autodl-tmp/user_photos")
OUT_DIR = Path("/tmp/fluxcmp")
OUT_DIR.mkdir(exist_ok=True)

# (图片, 找什么, 期望这块区域变成什么)
CASES = [
    ("umbrella.jpg", "umbrella", ""),
    ("backpack.jpg", "backpack", ""),
    ("bottle.jpg", "bottle", ""),
]


def main() -> None:
    for name, target, prompt in CASES:
        path = PHOTO_DIR / name
        if not path.exists():
            print(f"跳过 {name}：文件不存在")
            continue
        pil = Image.open(path).convert("RGB")
        pil.thumbnail((960, 960))
        img = np.array(pil)

        dets = concept.detect(img, target)
        if not dets:
            print(f"{name}：SAM 3 没找到 {target}，跳过")
            continue
        mask = dets[0]["mask"]
        print(f"\n=== {name}：掩码占比 {100 * mask.mean():.0f}%")

        t = time.time()
        lama_out = inpaint.run(img, mask, "remove", None, engine="lama", dilate=16)
        t_lama = time.time() - t
        print(f"  LaMa  {t_lama:5.1f}s")

        t = time.time()
        flux_out = fluxfill.run(img, mask, prompt)
        t_flux = time.time() - t
        print(f"  FLUX  {t_flux:5.1f}s  峰值显存 {fluxfill.info()['last_peak_vram_gb']} GB")

        h = 640
        tiles = [Image.fromarray(x) for x in (img, lama_out, flux_out)]
        tiles = [x.resize((int(x.width * h / x.height), h)) for x in tiles]
        labels = ["original", f"LaMa {t_lama:.1f}s", f"FLUX {t_flux:.1f}s"]
        canvas = Image.new("RGB", (sum(x.width for x in tiles) + 24, h + 28), "white")
        d = ImageDraw.Draw(canvas)
        x = 0
        for tile, label in zip(tiles, labels):
            canvas.paste(tile, (x, 28))
            d.text((x + 8, 8), label, fill="black")
            x += tile.width + 12
        out = OUT_DIR / f"{Path(name).stem}_compare.jpg"
        canvas.save(out, quality=90)
        print(f"  对比图: {out}")


if __name__ == "__main__":
    main()
