"""画质增强测试。

用法：
    python -m ai_v2.test_enhance <图片路径>              # 超分 2 倍
    python -m ai_v2.test_enhance <图片路径> face         # 人脸修复
"""

import base64
import io
import json
import os
import sys
import urllib.request
from pathlib import Path

from PIL import Image

API = os.getenv("CAMERA_API", "http://127.0.0.1:6006")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    src = Path(sys.argv[1])
    if not src.exists():
        print(f"图片不存在：{src}")
        return 1
    op = sys.argv[2] if len(sys.argv) > 2 else "upscale"

    img = Image.open(src).convert("RGB")
    # 超分要控制输入尺寸，否则 4 倍放大后体积太大
    if op == "upscale" and max(img.size) > 900:
        sc = 900 / max(img.size)
        img = img.resize((int(img.width * sc), int(img.height * sc)), Image.LANCZOS)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    payload = json.dumps({
        "image": base64.b64encode(buf.getvalue()).decode(),
        "op": op,
        "scale": 2.0,
    }).encode()

    print(f"输入：{src.name}  {img.size[0]}x{img.size[1]}  op={op}")
    req = urllib.request.Request(API + "/enhance", data=payload, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as resp:
        res = json.loads(resp.read())

    print(f"耗时 {res['elapsed_ms']}ms  {res.get('message','')}")
    if not res.get("ok"):
        print("失败，看服务端日志")
        return 1

    out_dir = src.parent / "_edit_out"
    out_dir.mkdir(exist_ok=True)
    result = Image.open(io.BytesIO(base64.b64decode(res["image"])))
    suffix = "超分" if op == "upscale" else "修脸"
    out_path = out_dir / f"{src.stem}_{suffix}.jpg"
    result.save(out_path, quality=92)
    print(f"结果 → {out_path}  ({result.size[0]}x{result.size[1]})")

    # 同时出一张「原图 | 结果」并排图，不对比看不出超分到底提升了多少
    w, h = img.size
    canvas = Image.new("RGB", (w * 2, h), (24, 24, 28))
    canvas.paste(img, (0, 0))
    # 超分结果尺寸不同，等比缩到原图高度再贴
    display = result.copy()
    display.thumbnail((w, h), Image.LANCZOS)
    canvas.paste(display, (w, 0))
    cmp_path = out_dir / f"{src.stem}_{suffix}_对比.jpg"
    canvas.save(cmp_path, quality=90)
    print(f"对比 → {cmp_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
