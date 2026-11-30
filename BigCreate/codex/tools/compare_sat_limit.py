"""对比「饱和度提升上限」取 1.25 与 1.12 时，同一批照片的输出差异。

只做只读对比，不修改任何配置。
用法：python tools/compare_sat_limit.py
"""

from __future__ import annotations

import sys
from pathlib import Path

AI_HOME = Path(r"D:\camera\AestheticCamera_AI_Module_v1.0")
sys.path.insert(0, str(AI_HOME))

import ai_pipeline.controller as ctrl                                  # noqa: E402
from ai_pipeline.image_utils import decode_jpeg, resize_long_side      # noqa: E402
from ai_pipeline.infer import warmup                                   # noqa: E402
from ai_pipeline.mediapipe_features import extract_mediapipe_features  # noqa: E402
from ai_pipeline.opencv_features import extract_opencv_features, region_stats  # noqa: E402
from ai_pipeline.output_parser import parse_scene_output               # noqa: E402
from ai_pipeline.prompt import build_prompt                            # noqa: E402
from ai_pipeline.qwen_runtime import generate_text                     # noqa: E402
from ai_pipeline.scene_gate import evaluate_gate                       # noqa: E402

DIRS = [
    AI_HOME / "samples" / "good",
    AI_HOME / "samples" / "zhenglian",
]


def main() -> int:
    files: list[Path] = []
    for folder in DIRS:
        files.extend(sorted(p for p in folder.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png"}))

    print(f"共 {len(files)} 张，加载模型...")
    warmup()

    changed = []
    print(f"\n{'文件':<14}{'脸饱和':>7}{'1.25':>7}{'1.12':>7}  差异")
    print("-" * 46)

    for path in files:
        raw = path.read_bytes()
        image = resize_long_side(decode_jpeg(raw), 900)
        opencv = extract_opencv_features(image)
        mp = extract_mediapipe_features(image)
        face_box = (mp.get("face") or {}).get("primary_box")
        if opencv and face_box:
            opencv = {**opencv, "face": region_stats(image, face_box)}

        allowed, _guide, _reason = evaluate_gate(mp, opencv)
        scene = "other"
        if allowed:
            try:
                text = generate_text(image, build_prompt(opencv, mp, mode="portrait"))
                scene = parse_scene_output(text)["scene"]
            except Exception:
                pass

        ctrl.CONTROL_SATURATION_MAX = 1.25
        old, detail = ctrl.compute_adjustment(opencv, scene)
        ctrl.CONTROL_SATURATION_MAX = 1.12
        new, _ = ctrl.compute_adjustment(opencv, scene)

        sat_in = detail.get("current_saturation")
        sat_in = float(sat_in) if sat_in is not None else 0.0
        if old["saturation"] != new["saturation"]:
            changed.append((path.name, sat_in, old["saturation"], new["saturation"]))
            print(f"{path.name[:12]:<14}{sat_in:>7.3f}{old['saturation']:>7.2f}{new['saturation']:>7.2f}  ← 变化")

    ctrl.CONTROL_SATURATION_MAX = 1.25  # 还原

    print()
    print(f"总 {len(files)} 张，其中 {len(changed)} 张输出会变，{len(files) - len(changed)} 张完全不变")
    if changed:
        print("受影响的条件：人脸饱和度 < TARGET_SATURATION_MIN(0.291)，即「需要提饱和」的那一类")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
