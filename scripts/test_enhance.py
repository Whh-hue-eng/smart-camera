#!/usr/bin/env python
"""超分 / 修脸 测试脚本

用法：
    # 超分 4 倍
    python scripts/test_enhance.py 图片名 --op upscale --scale 4

    # 超分 2 倍（更快）
    python scripts/test_enhance.py 图片名 --op upscale --scale 2

    # 修脸
    python scripts/test_enhance.py 图片名 --op face

    # 同时跑，看两个功能都能不能用
    python scripts/test_enhance.py 图片名 --both
"""
import argparse
import base64
import glob
import io
import sys
from pathlib import Path

import requests
from PIL import Image


def find_image(pattern: str) -> Path:
    p = Path(pattern)
    if p.exists():
        return p
    for base in ("samples/test", "."):
        for ext in (".jpg", ".jpeg", ".png", ".webp"):
            cand = Path(base) / (pattern + ext)
            if cand.exists():
                return cand
        hits = glob.glob(str(Path(base) / (pattern + ".*")))
        if hits:
            return Path(hits[0])
    raise SystemExit(f"找不到图片：{pattern}")




def make_compare(src_img: Image.Image, up_img: Image.Image, out_path: Path, box_ratio=(0.3, 0.25, 0.7, 0.75)):
    """把原图和超分结果的同一个区域并排拼起来。

    为什么需要这个：5120×3840 的图在手机上看不出来，
    只有把同一块局部放大到同样大小并排，眼睛才能比较。
    """
    w, h = src_img.size
    box = (
        int(w * box_ratio[0]), int(h * box_ratio[1]),
        int(w * box_ratio[2]), int(h * box_ratio[3]),
    )
    a = src_img.crop(box)

    sx, sy = up_img.width / w, up_img.height / h
    b = up_img.crop((
        int(box[0] * sx), int(box[1] * sy),
        int(box[2] * sx), int(box[3] * sy),
    ))

    # 两边都缩到同样高度，保证可比
    H = 520
    a = a.resize((max(1, int(a.width * H / a.height)), H), Image.LANCZOS)
    b = b.resize((max(1, int(b.width * H / b.height)), H), Image.LANCZOS)

    gap = 10
    canvas = Image.new("RGB", (a.width + b.width + gap, H), (18, 20, 26))
    canvas.paste(a, (0, 0))
    canvas.paste(b, (a.width + gap, 0))
    canvas.save(out_path, "JPEG", quality=95)
    return out_path


def call(api: str, img: Image.Image, op: str, scale: int = 4, timeout: int = 180):
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=92)
    payload = {
        "image": base64.b64encode(buf.getvalue()).decode(),
        "op": op,
    }
    if op == "upscale":
        payload["scale"] = scale

    try:
        resp = requests.post(f"{api}/enhance", json=payload, timeout=timeout)
    except requests.exceptions.Timeout:
        return None, f"超时（{timeout} 秒）"
    except requests.exceptions.ConnectionError:
        return None, f"连不上 {api}"

    if resp.status_code != 200:
        return None, f"HTTP {resp.status_code}: {resp.text[:300]}"

    return resp.json(), None


def run_one(api: str, src: Path, img: Image.Image, op: str, scale: int, out_suffix: str):
    label = f"超分 {scale}×" if op == "upscale" else "修脸"
    print(f"\n--- {label} ---")
    print("请求中…")
    d, err = call(api, img, op, scale)
    if err:
        print("失败:", err)
        return False

    print(f"HTTP ok | ok={d.get('ok')} | 耗时={d.get('elapsed_ms')} ms")
    msg = d.get("message") or ""
    if msg:
        print("提示:", msg)

    if op == "face":
        print("检测到人脸:", d.get("faces"))

    if not d.get("image"):
        print("没有返回图片")
        return False

    out = Path("samples/test") / f"_enh_{src.stem[:8]}_{out_suffix}.jpg"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(base64.b64decode(d["image"]))

    result = Image.open(out)
    print(f"结果: {out}")
    print(f"尺寸: {img.size[0]}×{img.size[1]}  →  {result.size[0]}×{result.size[1]}")
    print(f"大小: {out.stat().st_size // 1024} KB")

    if op == "upscale":
        cmp_path = Path("samples/test") / f"_cmp_{src.stem[:8]}_x{scale}.jpg"
        make_compare(img, result, cmp_path)
        print(f"对比图: {cmp_path}")
        print("  ← 左边原图局部，右边超分局部，同一块地方")
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description="测试超分和人脸修复")
    ap.add_argument("image", help="图片路径，或 samples/test 下的文件名前缀")
    ap.add_argument("--op", choices=["upscale", "face"], default="upscale")
    ap.add_argument("--scale", type=int, default=4, help="超分倍数 2 或 4")
    ap.add_argument("--both", action="store_true", help="超分和修脸都测一遍")
    ap.add_argument("--api", default="http://127.0.0.1:6006")
    args = ap.parse_args()

    src = find_image(args.image)
    img = Image.open(src).convert("RGB")
    print(f"图片: {src}")
    print(f"原尺寸: {img.size[0]}×{img.size[1]}")

    if args.both:
        ok1 = run_one(args.api, src, img, "upscale", args.scale, f"x{args.scale}")
        ok2 = run_one(args.api, src, img, "face", 1, "face")
        return 0 if (ok1 and ok2) else 1

    ok = run_one(args.api, src, img, args.op, args.scale, args.op)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
