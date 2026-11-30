"""
GPU 性能基准。

与 benchmark.py 的区别：本脚本在**同一个进程内**先加载模型再连续推理，
从而把「模型加载 + 首帧预热」和「稳态单帧推理」这两件事分开。

用法：
    python tests/warm_benchmark.py samples/顺光.jpg --runs 5
    python tests/warm_benchmark.py samples/*.jpg --runs 5 --json perf_gpu.json
"""

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ai_pipeline.infer import infer_image, warmup
from ai_pipeline.qwen_runtime import get_runtime_info

try:
    import torch
except ImportError:  # 极端情况下 torch 缺失也不应让脚本起不来
    torch = None


def _percentile(values, pct):
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    pos = (len(ordered) - 1) * (pct / 100.0)
    low = int(pos)
    high = min(low + 1, len(ordered) - 1)
    frac = pos - low
    return float(ordered[low] * (1 - frac) + ordered[high] * frac)


def _detect_summary(image_bytes):
    """单独跑一次 MediaPipe，只为在报告里标注这张图是否有人脸/人体。"""
    try:
        import cv2
        import numpy as np

        from ai_pipeline.image_utils import resize_long_side
        from ai_pipeline.mediapipe_features import extract_mediapipe_features

        array = np.frombuffer(image_bytes, dtype=np.uint8)
        image = cv2.imdecode(array, cv2.IMREAD_COLOR)
        if image is None:
            return "解码失败"
        features = extract_mediapipe_features(resize_long_side(image, 900))
        face = features.get("face") or {}
        pose = features.get("pose") or {}
        return f"人脸{face.get('count', 0)} 人体{len(pose.get('subjects') or [])}"
    except Exception as exc:
        return f"检测失败({type(exc).__name__})"


def _vram_peak_gb():
    if torch is None or not torch.cuda.is_available():
        return None
    return round(torch.cuda.max_memory_allocated() / 1024 ** 3, 2)


def main():
    parser = argparse.ArgumentParser(description="GPU 暖启动性能基准")
    parser.add_argument("images", nargs="+", help="一张或多张 JPEG/PNG")
    parser.add_argument("--runs", type=int, default=5, help="每张图的有效推理次数")
    parser.add_argument("--no-warmup", action="store_true", help="跳过预热，测最坏情况")
    parser.add_argument("--json", default=None, help="把结果写到指定 JSON 文件")
    parser.add_argument("--label", default="", help="本次测试的场景标签")
    args = parser.parse_args()

    paths = [Path(p) for p in args.images]
    for path in paths:
        if not path.exists():
            raise SystemExit(f"图片不存在：{path}")

    runs = max(1, args.runs)
    report = {
        "label": args.label,
        "runs_per_image": runs,
        "runtime": get_runtime_info(),
        "warmup_ms": None,
        "load_seconds": None,
        "images": [],
    }

    print("=" * 72)
    print("运行环境")
    print("=" * 72)
    info = get_runtime_info()
    for key in ("enabled", "device", "dtype", "attn", "max_side", "max_new_tokens"):
        print(f"  {key:16s} = {info.get(key)}")

    if torch is not None and torch.cuda.is_available():
        print(f"  {'gpu':16s} = {torch.cuda.get_device_name(0)}")
        free, total = torch.cuda.mem_get_info()
        print(f"  {'vram_total_gb':16s} = {total / 1024 ** 3:.2f}")
        print(f"  {'vram_free_gb':16s} = {free / 1024 ** 3:.2f}")
        torch.cuda.reset_peak_memory_stats()

    if not args.no_warmup:
        print("-" * 72)
        started = time.perf_counter()
        ok = warmup()
        warmup_ms = (time.perf_counter() - started) * 1000.0
        report["warmup_ms"] = round(warmup_ms, 1)
        report["load_seconds"] = get_runtime_info().get("load_seconds")
        print(
            f"预热 {'成功' if ok else '失败'}：加载+首次推理 {warmup_ms:.0f} ms"
            f"（其中模型加载 {report['load_seconds']} s）"
        )
        if not ok:
            print(f"加载错误：{get_runtime_info().get('load_error')}")

    print("-" * 72)
    all_times = []
    for path in paths:
        data = path.read_bytes()
        detect = _detect_summary(data)
        times = []
        last_result = None
        for index in range(runs):
            started = time.perf_counter()
            last_result = infer_image(data)
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            times.append(elapsed_ms)
            print(
                f"{path.name:24s} run{index + 1} {elapsed_ms:8.1f} ms  {last_result}"
            )

        all_times.extend(times)
        entry = {
            "file": path.name,
            "detect": detect,
            "times_ms": [round(t, 1) for t in times],
            "min_ms": round(min(times), 1),
            "median_ms": round(statistics.median(times), 1),
            "p95_ms": round(_percentile(times, 95), 1),
            "max_ms": round(max(times), 1),
            "result": last_result,
        }
        report["images"].append(entry)
        print(
            f"  -> {detect} | 中位 {entry['median_ms']} ms | P95 {entry['p95_ms']} ms"
            f" | 最大 {entry['max_ms']} ms"
        )
        print("-" * 72)

    if all_times:
        report["summary"] = {
            "min_ms": round(min(all_times), 1),
            "median_ms": round(statistics.median(all_times), 1),
            "p95_ms": round(_percentile(all_times, 95), 1),
            "max_ms": round(max(all_times), 1),
            "count": len(all_times),
        }
        print(
            f"总计 {len(all_times)} 次：中位 {report['summary']['median_ms']} ms，"
            f"P95 {report['summary']['p95_ms']} ms，最大 {report['summary']['max_ms']} ms"
        )

    peak = _vram_peak_gb()
    report["vram_peak_gb"] = peak
    if peak is not None:
        print(f"显存峰值：{peak} GB")

    # 加载完成后刷新一次，确保报告里的 device / load_seconds 是真实值
    report["runtime"] = get_runtime_info()
    report["load_seconds"] = report["runtime"].get("load_seconds")

    if args.json:
        target = Path(args.json)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"结果已写入：{target}")


if __name__ == "__main__":
    main()
