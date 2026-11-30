import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from ai_pipeline.infer import infer_image


def main():
    parser = argparse.ArgumentParser(description="Run the AI module on one JPEG image.")
    parser.add_argument("image", help="Path to a JPEG/PNG image.")
    args = parser.parse_args()

    image_path = Path(args.image)
    if not image_path.exists():
        raise SystemExit(f"Image not found: {image_path}")

    data = image_path.read_bytes()
    start = time.perf_counter()
    result = infer_image(data)
    elapsed = time.perf_counter() - start

    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    print(f"elapsed_s={elapsed:.2f}")


if __name__ == "__main__":
    main()
