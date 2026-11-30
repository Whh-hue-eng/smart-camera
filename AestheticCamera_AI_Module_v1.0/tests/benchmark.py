import argparse
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ai_pipeline.infer import infer_image


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("image", help="JPEG image path")
    parser.add_argument("--runs", type=int, default=5)
    args = parser.parse_args()

    data = Path(args.image).read_bytes()
    times = []
    for index in range(args.runs):
        start = time.perf_counter()
        result = infer_image(data)
        elapsed = (time.perf_counter() - start) * 1000
        times.append(elapsed)
        print(f"run={index + 1} elapsed_ms={elapsed:.1f} result={result}")

    print(f"min_ms={min(times):.1f}")
    print(f"median_ms={statistics.median(times):.1f}")
    print(f"max_ms={max(times):.1f}")


if __name__ == "__main__":
    main()
