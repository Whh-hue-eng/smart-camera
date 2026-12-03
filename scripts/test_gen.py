#!/usr/bin/env python
"""生成功能测试脚本

为什么单独做成脚本：
  在 FinalShell 之类的终端里粘多行 python（heredoc）会被吞成一行，
  卡在 `>` 提示符。做成文件就没这个问题。

用法：
    # 最简单：给图片名（前缀或完整路径）
    python scripts/test_gen.py 8eea584933b451f2d8e37dc4c2ad0af5

    # 换描述和位置
    python scripts/test_gen.py 图.jpg --desc "a cup of coffee" --x 0.5 --y 0.5

    # 半径放大（掩码区域更大）
    python scripts/test_gen.py 图.jpg --desc "a red rose" --r 80

    # 只看结果在哪，不覆盖旧文件
    python scripts/test_gen.py 图.jpg --out samples/test/_gen_2.jpg
"""
import argparse
import base64
import glob
import io
import sys
from pathlib import Path

import requests
from PIL import Image, ImageDraw


def find_image(pattern: str) -> Path:
    """容忍只给前缀、没给扩展名的情况。"""
    p = Path(pattern)
    if p.exists():
        return p

    # 当完整路径找不到，就在 samples/test 下按前缀找
    for base in ("samples/test", "."):
        for ext in (".jpg", ".jpeg", ".png", ".webp"):
            cand = Path(base) / (pattern + ext)
            if cand.exists():
                return cand
        hits = glob.glob(str(Path(base) / (pattern + ".*")))
        if hits:
            return Path(hits[0])

    raise SystemExit(f"找不到图片：{pattern}")


def main() -> int:
    ap = argparse.ArgumentParser(description="测试局部生成（op=add）")
    ap.add_argument("image", help="图片路径，或 samples/test 下的文件名前缀")
    ap.add_argument("--desc", default="a red rose", help="要生成什么（英文效果更好）")
    ap.add_argument("--x", type=float, default=0.5, help="掩码中心横向位置 0~1")
    ap.add_argument("--y", type=float, default=0.35, help="掩码中心纵向位置 0~1")
    ap.add_argument("--r", type=int, default=50, help="掩码半径（像素）")
    ap.add_argument("--op", default="add", choices=["add", "replace"], help="生成还是替换")
    ap.add_argument("--out", default="samples/test/_gen_test.jpg", help="结果保存路径")
    ap.add_argument("--api", default="http://127.0.0.1:6006", help="后端地址")
    ap.add_argument("--timeout", type=int, default=180, help="请求超时秒数")
    args = ap.parse_args()

    src = find_image(args.image)
    img = Image.open(src).convert("RGB")
    w, h = img.size
    print(f"图片：{src}")
    print(f"尺寸：{w} × {h}")

    cx, cy = int(w * args.x), int(h * args.y)
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).ellipse(
        [cx - args.r, cy - args.r, cx + args.r, cy + args.r], fill=255
    )
    print(f"掩码：中心 ({cx}, {cy}) 半径 {args.r}")
    print(f"生成：{args.desc}")

    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=92)
    mbuf = io.BytesIO()
    mask.save(mbuf, "PNG")

    print("请求中（首次调用会加载 SDXL，可能需要 30 秒以上）…")
    try:
        resp = requests.post(
            f"{args.api}/edit",
            json={
                "image": base64.b64encode(buf.getvalue()).decode(),
                "mask": base64.b64encode(mbuf.getvalue()).decode(),
                "op": args.op,
                "description": args.desc,
                "dilate": 0,
            },
            timeout=args.timeout,
        )
    except requests.exceptions.Timeout:
        print(f"超时（{args.timeout} 秒）。可能是 SDXL 首次加载太慢，"
              f"加大 --timeout 再试，或先跑一次预热。")
        return 1
    except requests.exceptions.ConnectionError:
        print(f"连不上 {args.api}，服务起了吗？试 bash scripts/service.sh status")
        return 1

    print(f"HTTP {resp.status_code}")
    if resp.status_code != 200:
        print("返回内容：")
        print(resp.text[:800])
        return 1

    data = resp.json()
    print(f"ok: {data.get('ok')}    耗时: {data.get('elapsed_ms')} ms")
    msg = data.get("message") or ""
    if msg:
        print(f"提示: {msg}")

    if data.get("image"):
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(base64.b64decode(data["image"]))
        print(f"结果：{out}")
        print(f"大小：{out.stat().st_size // 1024} KB")
        return 0

    print("没有拿到结果图，看上面的提示。")
    return 1


if __name__ == "__main__":
    sys.exit(main())
