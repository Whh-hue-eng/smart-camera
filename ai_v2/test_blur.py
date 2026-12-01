"""背景虚化测试。

用法：
    python -m ai_v2.test_blur <图片路径> [强度]
    强度：0.5 轻微 / 1.0 标准（默认）/ 1.6 强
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
    strength = float(sys.argv[2]) if len(sys.argv) > 2 else 1.0

    img = Image.open(src).convert("RGB")
    if max(img.size) > 1280:
        sc = 1280 / max(img.size)
        img = img.resize((int(img.width * sc), int(img.height * sc)), Image.LANCZOS)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    payload = json.dumps({"image": base64.b64encode(buf.getvalue()).decode(), "strength": strength}).encode()

    req = urllib.request.Request(API + "/blur_bg", data=payload, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        res = json.loads(resp.read())

    if not res.get("ok"):
        print("虚化失败，看服务端日志")
        return 1

    print(f"背景虚化完成，耗时 {res['elapsed_ms']}ms  强度 {strength}")

    out_dir = src.parent / "_edit_out"
    out_dir.mkdir(exist_ok=True)
    stem = src.stem
    result = Image.open(io.BytesIO(base64.b64decode(res["image"])))
    result.save(out_dir / f"{stem}_b_虚化.jpg", quality=92)

    w, h = img.size
    canvas = Image.new("RGB", (w * 2, h), (24, 24, 28))
    canvas.paste(img, (0, 0))
    canvas.paste(result, (w, 0))
    canvas.save(out_dir / f"{stem}_b2_对比.jpg", quality=90)

    print(f"  结果    → {out_dir / (stem + '_b_虚化.jpg')}")
    print(f"  前后对比 → {out_dir / (stem + '_b2_对比.jpg')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
