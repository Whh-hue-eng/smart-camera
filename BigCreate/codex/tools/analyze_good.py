"""批量分析一组人像照片，走真实推理链路，输出参数与客观指标。

用途：
  1. 判断「已经很好看的照片」经过系统后会不会被误调（回归测试）
  2. 观察门控、意图判断、控制律的实际行为

用法：
    python tools/analyze_good.py [目录路径]
"""

from __future__ import annotations

import csv
import sys
import time
from pathlib import Path

AI_HOME = Path(r"D:\camera\AestheticCamera_AI_Module_v1.0")
sys.path.insert(0, str(AI_HOME))

from ai_pipeline.image_utils import decode_jpeg, resize_long_side   # noqa: E402
from ai_pipeline.infer import infer_image, warmup                   # noqa: E402
from ai_pipeline.mediapipe_features import extract_mediapipe_features  # noqa: E402
from ai_pipeline.opencv_features import extract_opencv_features, region_stats  # noqa: E402
from ai_pipeline.scene_gate import evaluate_gate                    # noqa: E402

OUT_CSV = Path(__file__).resolve().parent.parent / "verify_out" / "good_analysis.csv"


def analyse(path: Path) -> dict:
    """走真实链路 infer_image()，再单独补算客观指标用于对照。"""
    raw = path.read_bytes()

    started = time.perf_counter()
    result = infer_image(raw)
    cost = time.perf_counter() - started

    image = resize_long_side(decode_jpeg(raw), 900)
    opencv = extract_opencv_features(image)
    mp = extract_mediapipe_features(image)
    face_box = (mp.get("face") or {}).get("primary_box")
    face_stats = region_stats(image, face_box) if face_box else {}
    allowed, _guide, reason = evaluate_gate(mp, opencv)

    return {
        "file": path.name,
        "cost_s": round(cost, 2),
        "gate": "pass" if allowed else reason,
        "face_bright": round(float(face_stats.get("brightness", 0) or 0), 1),
        "face_sat": round(float(face_stats.get("saturation", 0) or 0), 3),
        "out_bright": result["brightness"],
        "out_sat": result["saturation"],
        "note": result["note"][:22],
    }


def main() -> int:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(
        r"D:\camera\AestheticCamera_AI_Module_v1.0\samples\good"
    )
    files = sorted([p for p in target.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png"}])
    if not files:
        print(f"目录里没有图片：{target}")
        return 1

    print(f"分析 {len(files)} 张：{target}")
    print("加载模型（约 5 秒）...")
    warmup()

    rows = []
    header = f"{'文件':<14}{'门控':<10}{'脸亮度':>7}{'脸饱和':>7}{'→亮度':>7}{'→饱和':>7}{'耗时':>7}  note"
    print(header)
    print("-" * 96)

    started = time.perf_counter()
    for path in files:
        try:
            row = analyse(path)
        except Exception as exc:
            print(f"{path.name[:12]:<14}ERROR {type(exc).__name__}: {exc}")
            continue
        rows.append(row)
        print(
            f"{row['file'][:12]:<14}{row['gate']:<10}"
            f"{row['face_bright']:>7}{row['face_sat']:>7}"
            f"{row['out_bright']:>7}{row['out_sat']:>7}{row['cost_s']:>7}  {row['note']}"
        )

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUT_CSV.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    untouched = sum(1 for r in rows if r["out_bright"] == 1.0 and r["out_sat"] == 1.0)
    cost = time.perf_counter() - started
    print()
    print(f"合计 {len(rows)} 张，用时 {cost:.1f}s（{cost/max(len(rows),1):.2f}s/张）")
    print(f"原样返回 1.0/1.0 的：{untouched} 张")
    print(f"明细已写入 {OUT_CSV}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
