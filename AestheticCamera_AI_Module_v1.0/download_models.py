import os
import urllib.request
from pathlib import Path

from modelscope import snapshot_download


def main():
    model_root = Path(os.getenv("AI_MODEL_ROOT", r"D:\ai_models"))
    model_root.mkdir(parents=True, exist_ok=True)

    print("Downloading MediaPipe task files...")
    tasks = {
        "face_landmarker.task": "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task",
        "pose_landmarker_lite.task": "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task",
    }
    for name, url in tasks.items():
        target = model_root / name
        if not target.exists():
            urllib.request.urlretrieve(url, target)
        print(target, target.stat().st_size)

    print("Downloading Qwen3-VL-2B-Instruct...")
    snapshot_download(
        "Qwen/Qwen3-VL-2B-Instruct",
        local_dir=str(model_root / "Qwen3-VL-2B-Instruct"),
    )
    print("Done:", model_root)
    print("Now copy ai_pipeline/local_settings.example.py to ai_pipeline/local_settings.py")
    print("and set ASCII_MODEL_DIR to this model_root path.")


if __name__ == "__main__":
    main()
