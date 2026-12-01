"""自动检测测试：不用点，直接说「去掉背景的人」。

用法：
    python -m ai_v2.test_auto <图片路径>
    python -m ai_v2.test_auto <图片路径>                     # 突出主体，背景虚化
    python -m ai_v2.test_auto <图片路径> background left     # 按方位删左边那个
    python -m ai_v2.test_auto <图片路径> background right    # 按方位删右边那个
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


def _post(path, payload):
    req = urllib.request.Request(
        API + path,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=300) as resp:
        return json.loads(resp.read())


def _b64(img):
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return base64.b64encode(buf.getvalue()).decode()


def _from_b64(s):
    return Image.open(io.BytesIO(base64.b64decode(s)))


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    src = Path(sys.argv[1])
    if not src.exists():
        print(f"图片不存在：{src}")
        return 1
    scope = sys.argv[2] if len(sys.argv) > 2 else "background"
    # 第三个参数：类别。person / bottle / cup / hanger / chair …
    # YOLO 认不出时后端会自动回退到 GroundingDINO
    arg3 = sys.argv[3] if len(sys.argv) > 3 else ""
    NON_POSITION = arg3 and arg3 not in ("left", "right", "center", "back", "front", "auto")
    POSITIONS = ("left", "right", "center", "back", "front", "auto")
    if NON_POSITION:
        target = arg3
        position = "auto"
        limit = 0
    else:
        target = "person"
        position = arg3 if arg3 in POSITIONS else "auto"
        limit = int(arg3) if arg3.isdigit() else 0

    img = Image.open(src).convert("RGB")
    if max(img.size) > 1280:
        sc = 1280 / max(img.size)
        img = img.resize((int(img.width * sc), int(img.height * sc)), Image.LANCZOS)
    print(f"输入：{src.name}  {img.size[0]}x{img.size[1]}  类别={target}  方位={position}")

    res = _post("/edit_auto", {
        "image": _b64(img),
        "op": "remove",
        "target": target,
        "scope": scope,
        "limit": limit,
        "position": position,
    })

    print(f"\n检测到 {len(res.get('detected', []))} 个目标：")
    for d in res.get("detected", []):
        print(f"  {d['cls']:<12} 面积 {d['area_ratio']*100:5.1f}%  conf {d['conf']}  中心 {d['center']}")
    if res.get("kept_main"):
        print(f"保留主体：{res['kept_main']['cls']} 面积 {res['kept_main']['area_ratio']*100:.1f}%")

    if not res.get("ok"):
        print(f"\n失败：{res.get('message')}  ({res.get('elapsed_ms')}ms)")
        return 1

    print(f"\n处理 {res['removed_count']} 个目标，耗时 {res['elapsed_ms']}ms")
    if res.get("message"):
        print(f"  ⚠ {res['message']}")

    out_dir = src.parent / "_edit_out"
    out_dir.mkdir(exist_ok=True)
    stem = src.stem

    prev = _from_b64(res["preview"])
    prev.save(out_dir / f"{stem}_a1_检出.jpg", quality=88)
    result = _from_b64(res["image"])
    result.save(out_dir / f"{stem}_a2_结果.jpg", quality=92)

    w, h = img.size
    canvas = Image.new("RGB", (w * 3, h), (24, 24, 28))
    canvas.paste(img, (0, 0))
    canvas.paste(prev, (w, 0))
    canvas.paste(result, (w * 2, 0))
    canvas.save(out_dir / f"{stem}_a3_对比.jpg", quality=90)

    print(f"  检出预览 → {out_dir / (stem + '_a1_检出.jpg')}")
    print(f"  结果    → {out_dir / (stem + '_a2_结果.jpg')}")
    print(f"  三连对比 → {out_dir / (stem + '_a3_对比.jpg')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
