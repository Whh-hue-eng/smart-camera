"""探测 Qwen 对「光线方向 / 色调 / 拍摄意图」的判断能力。

只读，不改任何配置。用于决定是否值得把这三个字段接入控制链路。
用法：python tools/probe_semantics.py
"""

from __future__ import annotations

import sys
from pathlib import Path

AI_HOME = Path(r"D:\camera\AestheticCamera_AI_Module_v1.0")
sys.path.insert(0, str(AI_HOME))

from ai_pipeline.image_utils import decode_jpeg, resize_long_side   # noqa: E402
from ai_pipeline.mediapipe_features import extract_mediapipe_features  # noqa: E402
from ai_pipeline.opencv_features import extract_opencv_features, region_stats  # noqa: E402
from ai_pipeline.output_parser import parse_scene_output            # noqa: E402
from ai_pipeline.prompt import build_prompt                         # noqa: E402
from ai_pipeline.qwen_runtime import generate_text, warmup          # noqa: E402

SAMPLES = AI_HOME / "samples"

CASES = [
    ("彩妆暗调照", SAMPLES / "good" / "81816ed47a89c5a0429387e8fabf1c65.jpg"),
    ("暖光室内照", SAMPLES / "zhenglian" / "e735f01e5cd4ae6b1fc3743b973a877c.jpg"),
    ("户外正常照", SAMPLES / "good" / "1fdf19f9e4fbbe9d688a396718b4eef3.jpg"),
    ("夜色氛围照", SAMPLES / "good" / "137ef4e7a1fc10fbc12c63492e1295da.jpg"),
    ("室内白墙照", SAMPLES / "good" / "d6aa15985c56385760e83ca0e6ca48b7.jpg"),
    ("过曝逆光照", SAMPLES / "good" / "154e3cfd21757e0c22582526d3957262.jpg"),
]


def probe(path: Path) -> None:
    image = resize_long_side(decode_jpeg(path.read_bytes()), 900)
    ocv = extract_opencv_features(image)
    mp = extract_mediapipe_features(image)
    box = (mp.get("face") or {}).get("primary_box")
    if box:
        ocv = {**ocv, "face": region_stats(image, box)}

    raw = generate_text(image, build_prompt(ocv, mp, mode="portrait"))
    parsed = parse_scene_output(raw)

    face = ocv.get("face") or {}
    print(f"\n── {path.name[:10]} ── 实测：脸亮度 {face.get('brightness', 0):.1f} / 饱和 {face.get('saturation', 0):.3f}")
    print(f"   模型原始输出：{raw[:260].replace(chr(10), ' ')}")
    print(f"   解析结果：scene={parsed['scene']}  direction={parsed['light_direction']}  "
          f"color={parsed['light_color']}  intent={parsed['intent']}")
    print(f"   fact：{parsed['fact']}")


def main() -> int:
    print("加载模型...")
    warmup()
    for label, path in CASES:
        if not path.exists():
            print(f"[跳过] 找不到 {path}")
            continue
        print(f"\n════ {label} ════")
        try:
            probe(path)
        except Exception as exc:
            print(f"   出错：{type(exc).__name__}: {exc}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
