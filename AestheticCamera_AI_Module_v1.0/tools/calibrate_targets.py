"""
目标区间标定工具。

用法：
    python tools/calibrate_targets.py "C:\\Users\\xxx\\好照片文件夹"

对每张照片跑一遍场景门控，通过的照片统计人脸区域的亮度/饱和度分布，
据此给出建议的 TARGET_* 取值。只读取图片，不修改任何配置。
"""

import json
import statistics
import sys
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ai_pipeline.image_utils import decode_jpeg, resize_long_side
from ai_pipeline.mediapipe_features import extract_mediapipe_features
from ai_pipeline.opencv_features import extract_opencv_features, region_stats
from ai_pipeline.scene_gate import evaluate_gate

EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


def pct(values, p):
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    pos = (len(ordered) - 1) * p / 100.0
    lo = int(pos)
    hi = min(lo + 1, len(ordered) - 1)
    return ordered[lo] * (1 - (pos - lo)) + ordered[hi] * (pos - lo)


def main():
    if len(sys.argv) < 2:
        raise SystemExit("用法: python tools/calibrate_targets.py <照片文件夹>")
    folder = Path(sys.argv[1])
    if not folder.exists():
        raise SystemExit(f"文件夹不存在：{folder}")

    files = sorted(p for p in folder.iterdir() if p.suffix.lower() in EXTS)
    if not files:
        raise SystemExit("文件夹里没有图片")

    rows = []
    for path in files:
        data = path.read_bytes()
        try:
            image = resize_long_side(decode_jpeg(data), 900)
        except Exception as exc:
            rows.append({"file": path.name, "status": f"解码失败({type(exc).__name__})"})
            continue

        mp = extract_mediapipe_features(image)
        ocv = extract_opencv_features(image)
        box = (mp.get("face") or {}).get("primary_box")
        if box:
            ocv = {**ocv, "face": region_stats(image, box)}

        ok, guide, reason = evaluate_gate(mp, ocv)
        face = ocv.get("face") or {}
        rows.append(
            {
                "file": path.name,
                "status": "通过" if ok else f"剔除:{reason}",
                "guide": guide,
                "area": box.get("area_ratio") if box else None,
                "frontal": box.get("frontal") if box else None,
                "brightness": face.get("brightness"),
                "l_mean": face.get("l_mean"),
                "saturation": face.get("saturation"),
                "contrast": face.get("contrast"),
                "highlight": face.get("highlight_ratio"),
                "shadow": face.get("shadow_ratio"),
                "full_brightness": ocv.get("brightness"),
            }
        )

    print("=" * 96)
    print(f"{'文件':<38}{'状态':<18}{'脸亮度':>8}{'L*':>7}{'饱和':>7}{'高光':>7}{'暗部':>7}")
    print("=" * 96)
    for r in rows:
        if "解码失败" in r.get("status", ""):
            print(f"{r['file'][:36]:<38}{r['status']}")
            continue
        fmt = lambda v, n=1: ("-" if v is None else f"{v:.{n}f}")
        print(
            f"{r['file'][:36]:<38}{r['status']:<18}"
            f"{fmt(r['brightness']):>8}{fmt(r['l_mean']):>7}"
            f"{fmt(r['saturation'], 3):>7}{fmt(r['highlight'], 3):>7}{fmt(r['shadow'], 3):>7}"
        )

    passed = [r for r in rows if r["status"] == "通过"]
    print("=" * 96)
    print(f"总数 {len(rows)} 张，通过门控 {len(passed)} 张")

    if len(passed) < 5:
        print("\n通过样本太少，无法可靠标定。建议补充更多正面、光线正常的人像。")
        return

    b = [r["brightness"] for r in passed]
    s = [r["saturation"] for r in passed]
    l = [r["l_mean"] for r in passed]
    c = [r["contrast"] for r in passed]
    hi = [r["highlight"] for r in passed]

    def summary(name, values, digits=1):
        print(
            f"  {name:<12} 中位 {statistics.median(values):.{digits}f}  "
            f"P5 {pct(values, 5):.{digits}f}  P25 {pct(values, 25):.{digits}f}  "
            f"P75 {pct(values, 75):.{digits}f}  P95 {pct(values, 95):.{digits}f}  "
            f"范围 {min(values):.{digits}f}–{max(values):.{digits}f}"
        )

    print("\n人脸区域分布")
    summary("灰度亮度", b, 1)
    summary("L* 明度", l, 1)
    summary("饱和度", s, 3)
    summary("对比度", c, 1)
    summary("高光占比", hi, 3)

    rec = {
        "TARGET_FACE_BRIGHTNESS": round(statistics.median(b), 1),
        "TARGET_FACE_BRIGHTNESS_MIN": round(pct(b, 5), 1),
        "TARGET_FACE_BRIGHTNESS_MAX": round(pct(b, 95), 1),
        "TARGET_SATURATION": round(statistics.median(s), 3),
        "TARGET_SATURATION_MIN": round(pct(s, 5), 3),
        "TARGET_SATURATION_MAX": round(pct(s, 95), 3),
        "TARGET_HIGHLIGHT_MAX": round(max(pct(hi, 90), 0.02), 3),
        "sample_count": len(passed),
    }

    print("\n建议写入 config.py 的取值（区间取 P5–P95，目标取中位数）")
    for k, v in rec.items():
        print(f"  {k:<32} = {v}")

    out = ROOT / "tests" / "calibration.json"
    out.write_text(
        json.dumps({"recommendation": rec, "rows": rows}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"\n明细已写入：{out}")


if __name__ == "__main__":
    main()
