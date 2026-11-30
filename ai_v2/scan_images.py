"""扫描测试图，报告每张里有什么。

用法（在项目根目录）：
    python ai_v2/scan_images.py samples/test
"""

import glob
import sys

sys.path.insert(0, ".")

import numpy as np
from PIL import Image

from ai_v2 import detect


def main():
    folder = sys.argv[1] if len(sys.argv) > 1 else "samples/test"
    files = sorted(glob.glob(f"{folder}/*.jpg") + glob.glob(f"{folder}/*.png"))
    if not files:
        print(f"{folder} 里没有图片")
        return 1

    print(f"{'文件':<16} {'人物':>4} {'其他目标'}")
    print("-" * 60)
    for f in files:
        try:
            img = np.array(Image.open(f).convert("RGB"))
            dets = detect.detect(img)
            persons = [d for d in dets if d["cls_id"] == 0]
            others = [f"{d['cls']}({d['area_ratio']*100:.0f}%)" for d in dets if d["cls_id"] != 0]
            name = f.split("/")[-1][:14]
            print(f"{name:<16} {len(persons):>4}  {', '.join(others[:4]) or '—'}")
        except Exception as exc:
            print(f"{f.split('/')[-1][:14]:<16} 出错: {exc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
