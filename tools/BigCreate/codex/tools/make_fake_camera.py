"""把一张静态照片做成 Chrome 伪摄像头可用的 y4m 视频。

用途：在没有真实摄像头（或不想占用摄像头）的环境里，把验证页跑起来截图。
Chrome 用 ``--use-file-for-fake-video-capture=xxx.y4m`` 读取这个文件当摄像头画面。

用法：
    python tools/make_fake_camera.py 输入.jpg 输出.y4m [帧数]

生成的文件体积 = 宽 × 高 × 1.5 × 帧数。默认 640×480×30 帧约 13.8 MB，
只是测试素材，不需要时直接删。
"""

from __future__ import annotations

import sys
from pathlib import Path

import cv2


def build(source: Path, target: Path, width: int = 640, height: int = 480, frames: int = 30) -> None:
    image = cv2.imread(str(source))
    if image is None:
        raise SystemExit(f"读不到图片：{source}")

    # Chrome 的伪摄像头按固定分辨率喂帧，这里直接拉伸，测试用足够了。
    resized = cv2.resize(image, (width, height), interpolation=cv2.INTER_AREA)
    # I420 的平面顺序（Y / U / V，4:2:0）正好是 y4m 需要的字节序列。
    i420 = cv2.cvtColor(resized, cv2.COLOR_BGR2YUV_I420)

    header = f"YUV4MPEG2 W{width} H{height} F30:1 Ip A1:1 C420jpeg\n".encode("ascii")
    body = i420.tobytes()
    with target.open("wb") as handle:
        handle.write(header)
        for _ in range(frames):
            handle.write(b"FRAME\n")
            handle.write(body)

    size_mb = target.stat().st_size / 1024 / 1024
    print(f"{target}  {width}x{height}  {frames} 帧  {size_mb:.1f} MB")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        raise SystemExit(2)
    build(Path(sys.argv[1]), Path(sys.argv[2]), frames=int(sys.argv[3]) if len(sys.argv) > 3 else 30)
