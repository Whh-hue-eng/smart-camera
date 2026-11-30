import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ai_pipeline.infer import infer_image
from ai_pipeline.output_parser import parse_model_output


def check_contract(result):
    assert isinstance(result, dict), type(result)
    assert set(result.keys()) == {"brightness", "saturation", "note"}, result
    assert type(result["brightness"]) is float, type(result["brightness"])
    assert type(result["saturation"]) is float, type(result["saturation"])
    assert type(result["note"]) is str, type(result["note"])
    assert 0.5 <= result["brightness"] <= 2.0, result
    assert 0.0 <= result["saturation"] <= 2.0, result
    assert len(result["note"]) <= 20, result
    json.dumps(result, ensure_ascii=False, allow_nan=False)
    return True


def make_blank_jpeg():
    image = np.full((480, 640, 3), 128, dtype=np.uint8)
    ok, buffer = cv2.imencode(".jpg", image)
    assert ok
    return buffer.tobytes()


def main():
    invalid = infer_image(b"not-a-jpeg")
    check_contract(invalid)
    assert invalid["brightness"] == 1.0
    assert invalid["saturation"] == 1.0

    blank = infer_image(make_blank_jpeg())
    check_contract(blank)
    assert blank["brightness"] == 1.0
    assert blank["saturation"] == 1.0

    parsed = parse_model_output('{"brightness": 1.12, "saturation": 0.92, "note": "逆光，适当提亮画面"}')
    assert parsed is not None
    check_contract(parsed)

    print("contract tests passed")
    print("invalid:", invalid)
    print("blank:", blank)
    print("parsed:", parsed)


if __name__ == "__main__":
    main()
