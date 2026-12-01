"""端到端测试：分割 + 编辑，结果存成图片。

用法：
    python -m ai_v2.test_edit <图片路径> [x] [y] [op] [描述]

示例：
    python -m ai_v2.test_edit AestheticCamera_AI_Module_v1.0/samples/good/xxx.jpg
    python -m ai_v2.test_edit photo.jpg 0.5 0.3 replace 一盆绿植

x / y 是归一化坐标（0~1），默认取画面中心。
"""

import base64
import io
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

from PIL import Image

API = os.getenv("CAMERA_API", "http://127.0.0.1:6006")


def _post(path: str, payload: dict) -> dict:
    req = urllib.request.Request(
        API + path,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        return json.loads(resp.read())


def _to_b64(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return base64.b64encode(buf.getvalue()).decode()


def _from_b64(s: str) -> Image.Image:
    return Image.open(io.BytesIO(base64.b64decode(s)))


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1

    src = Path(sys.argv[1])
    if not src.exists():
        print(f"图片不存在：{src}")
        return 1

    x = float(sys.argv[2]) if len(sys.argv) > 2 else 0.5
    y = float(sys.argv[3]) if len(sys.argv) > 3 else 0.5
    op = sys.argv[4] if len(sys.argv) > 4 else "remove"
    desc = sys.argv[5] if len(sys.argv) > 5 else None

    img = Image.open(src).convert("RGB")
    # 太长的边先缩一下，减少传输量；后端也会缩
    if max(img.size) > 1280:
        scale = 1280 / max(img.size)
        img = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS)
    print(f"输入：{src.name}  {img.size[0]}x{img.size[1]}  点=({x:.2f},{y:.2f})  op={op}")

    out_dir = src.parent / "_edit_out"
    out_dir.mkdir(exist_ok=True)

    # ① 分割
    t0 = time.time()
    seg = _post("/segment", {"image": _to_b64(img), "point": [x, y]})
    print(f"分割：面积 {seg['area_ratio']*100:.1f}%  耗时 {seg['elapsed_ms']}ms")

    preview = _from_b64(seg["preview"])
    preview.save(out_dir / f"{src.stem}_1_预览.jpg", quality=88)
    print(f"  预览（红色=选中）→ {out_dir / (src.stem + '_1_预览.jpg')}")

    # ② 编辑
    t1 = time.time()
    res = _post("/edit", {
        "image": _to_b64(img),
        "mask": seg["mask"],
        "op": op,
        "description": desc,
    })
    if not res.get("ok"):
        print("编辑失败，看服务端日志")
        return 1
    print(f"编辑：{op}  耗时 {res['elapsed_ms']}ms")

    result = _from_b64(res["image"])
    result.save(out_dir / f"{src.stem}_2_结果.jpg", quality=92)
    print(f"  结果 → {out_dir / (src.stem + '_2_结果.jpg')}")

    # ③ 三张并排，方便对比
    w, h = img.size
    canvas = Image.new("RGB", (w * 3, h), (24, 24, 28))
    canvas.paste(img, (0, 0))
    canvas.paste(preview, (w, 0))
    canvas.paste(result, (w * 2, 0))
    canvas.save(out_dir / f"{src.stem}_3_对比.jpg", quality=90)
    print(f"  三连对比 → {out_dir / (src.stem + '_3_对比.jpg')}")
    print(f"\n总耗时 {int((time.time()-t0)*1000)} ms")
    return 0


if __name__ == "__main__":
    sys.exit(main())
