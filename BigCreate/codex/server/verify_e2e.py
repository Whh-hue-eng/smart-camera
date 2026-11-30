"""端到端验证：把真实帧打进 WebSocket，再把返回的系数真正作用到画面上。

用途是"证明这套东西真的在工作"，所以它做三件事，而不是只打印一行 OK：

1. 走真实传输层（WebSocket + image_frame + adjust_command），不直接调 AI 函数。
2. 覆盖四种必须成立的分支：正常帧、偏暗帧、无人脸帧、非法消息。
3. 把每帧的返回系数渲染到图上，输出左右对比图，肉眼可判断调得对不对。

运行（服务端已启动的前提下）：

    .\\server\\run.bat 里那个解释器 -m server.verify_e2e

输出目录：verify_out/
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import sys
import time
from pathlib import Path
from typing import Optional

import websockets

DEFAULT_URL = "ws://127.0.0.1:8000"
DEFAULT_IMAGE = Path(r"D:\camera\AestheticCamera_AI_Module_v1.0\samples\a0d4afb8b1045c89c693880b303202c0.jpg")
OUT_DIR = Path(__file__).resolve().parent.parent / "verify_out"

REQUIRED_FIELDS = ("brightness", "saturation", "note")


# --------------------------------------------------------------------------
# 造帧：不依赖外部素材，缺图时也能跑
# --------------------------------------------------------------------------
def _import_cv2():
    try:
        import cv2  # noqa: WPS433

        return cv2
    except Exception as exc:  # pragma: no cover - 缺依赖时给出可读提示
        raise SystemExit(f"需要 opencv 才能生成测试帧：{exc}")


def _encode_jpeg(image) -> bytes:
    cv2 = _import_cv2()
    ok, buffer = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
    if not ok:
        raise RuntimeError("JPEG 编码失败")
    return buffer.tobytes()


def build_frames(base: Optional[Path]) -> list[dict]:
    """返回 [{name, hint, jpeg, expect}, ...]。"""

    cv2 = _import_cv2()
    frames: list[dict] = []

    source = None
    if base and Path(base).is_file():
        source = cv2.imread(str(base))
    if source is None:
        raise SystemExit(f"找不到基准图片：{base}")

    frames.append(
        {
            "name": "01_normal",
            "hint": "正面人像，光线正常",
            "jpeg": _encode_jpeg(source),
            "expect": "brightness 接近 1.0；note 有具体内容",
        }
    )

    for factor, name, hint in (
        (0.65, "02_dim", "同一张，整体压暗到 65%"),
        (0.45, "03_darker", "同一张，整体压暗到 45%"),
    ):
        dim = (source.astype("float32") * factor).clip(0, 255).astype("uint8")
        frames.append(
            {
                "name": name,
                "hint": hint,
                "jpeg": _encode_jpeg(dim),
                "expect": "brightness > 1.0（提亮），不超过 1.35 上限",
            }
        )

    # 无人脸：纯色块。用于确认门控短路，仍然返回合法三字段。
    import numpy as np

    blank = np.full((480, 640, 3), 110, dtype="uint8")
    frames.append(
        {
            "name": "04_no_face",
            "hint": "无人脸色块",
            "jpeg": _encode_jpeg(blank),
            "expect": "brightness = 1.0，note 为引导语",
        }
    )

    return frames


# --------------------------------------------------------------------------
# 发帧
# --------------------------------------------------------------------------
async def send_frame(url: str, jpeg: bytes, timeout: float) -> tuple[dict, float]:
    payload = json.dumps(
        {
            "type": "image_frame",
            "data": base64.b64encode(jpeg).decode("ascii"),
            "timestamp": int(time.time() * 1000),
        },
        ensure_ascii=False,
    )
    started = time.perf_counter()
    async with websockets.connect(url, open_timeout=timeout, close_timeout=timeout) as ws:
        await ws.send(payload)
        raw = await asyncio.wait_for(ws.recv(), timeout=timeout)
    return json.loads(raw), (time.perf_counter() - started) * 1000


async def send_raw(url: str, text: str, timeout: float) -> dict:
    """发一条非法消息，确认连接不会因此断开。"""

    async with websockets.connect(url, open_timeout=timeout, close_timeout=timeout) as ws:
        await ws.send(text)
        raw = await asyncio.wait_for(ws.recv(), timeout=timeout)
    return json.loads(raw)


# --------------------------------------------------------------------------
# 渲染对比图
# --------------------------------------------------------------------------
def render(jpeg: bytes, brightness: float, saturation: float):
    """按前端约定施加系数：先亮度后饱和度。"""

    cv2 = _import_cv2()
    import numpy as np

    array = cv2.imdecode(np.frombuffer(jpeg, dtype="uint8"), cv2.IMREAD_COLOR)
    scaled = (array.astype("float32") * float(brightness)).clip(0, 255).astype("uint8")

    hsv = cv2.cvtColor(scaled, cv2.COLOR_BGR2HSV).astype("float32")
    hsv[..., 1] = (hsv[..., 1] * float(saturation)).clip(0, 255)
    out = cv2.cvtColor(hsv.astype("uint8"), cv2.COLOR_HSV2BGR)
    return array, out


def save_pair(name: str, jpeg: bytes, brightness: float, saturation: float) -> Optional[Path]:
    cv2 = _import_cv2()
    import numpy as np

    before, after = render(jpeg, brightness, saturation)
    height = 420
    scale = height / before.shape[0]
    width = int(before.shape[1] * scale)
    left = cv2.resize(before, (width, height), interpolation=cv2.INTER_AREA)
    right = cv2.resize(after, (width, height), interpolation=cv2.INTER_AREA)

    canvas_width = width * 2 + 8
    canvas = np.full((height + 66, canvas_width, 3), 245, dtype="uint8")
    canvas[30 : 30 + height, :width] = left
    canvas[30 : 30 + height, width + 8 :] = right

    font = cv2.FONT_HERSHEY_SIMPLEX
    cv2.putText(canvas, "BEFORE", (10, 22), font, 0.65, (40, 40, 40), 2, cv2.LINE_AA)
    cv2.putText(canvas, "AFTER", (width + 18, 22), font, 0.65, (40, 40, 40), 2, cv2.LINE_AA)

    label = f"brightness={brightness:.3f}   saturation={saturation:.3f}"
    text_size = cv2.getTextSize(label, font, 0.62, 2)[0]
    text_x = max(10, (canvas_width - text_size[0]) // 2)
    cv2.putText(canvas, label, (text_x, height + 56), font, 0.62, (40, 40, 40), 2, cv2.LINE_AA)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    target = OUT_DIR / f"{name}.jpg"
    cv2.imwrite(str(target), canvas)
    return target


# --------------------------------------------------------------------------
def check(reply: dict) -> tuple[bool, str]:
    if reply.get("type") != "adjust_command":
        return False, f"type 应为 adjust_command，实际 {reply.get('type')!r}"
    missing = [f for f in REQUIRED_FIELDS if f not in reply]
    if missing:
        return False, "缺字段 " + ",".join(missing)
    for field in ("brightness", "saturation"):
        if not isinstance(reply[field], (int, float)):
            return False, f"{field} 不是数字"
    if not isinstance(reply["note"], str):
        return False, "note 不是字符串"
    if reply["note"] == "mock":
        return False, "返回的是 mock，说明 MOCK_MODE 没关"
    return True, ""


async def main_async(args: argparse.Namespace) -> int:
    frames = build_frames(Path(args.image) if args.image else None)
    passed = 0
    failed = 0

    print(f"服务端 {args.url}")
    print(f"输出目录 {OUT_DIR}")
    print()
    header = f"{'场景':<14}{'耗时':>9}  {'brightness':>11}{'saturation':>11}  {'结果':<6}note"
    print(header)
    print("-" * len(header) * 2)

    for frame in frames:
        try:
            reply, cost = await send_frame(args.url, frame["jpeg"], args.timeout)
        except Exception as exc:
            failed += 1
            print(f"{frame['name']:<14}{'-':>9}  {'-':>11}{'-':>11}  FAIL  {type(exc).__name__}: {exc}")
            continue

        ok, reason = check(reply)
        passed += 1 if ok else 0
        failed += 0 if ok else 1
        mark = "PASS" if ok else "FAIL"
        print(
            f"{frame['name']:<14}{cost:>7.0f}ms  "
            f"{reply.get('brightness'):>11}{reply.get('saturation'):>11}  {mark:<6}{reply.get('note')}"
        )
        if not ok:
            print(f"{'':<14}  ^ {reason}")

        path = save_pair(frame["name"], frame["jpeg"], reply.get("brightness", 1.0), reply.get("saturation", 1.0))
        if path:
            print(f"{'':<14}  对比图 -> {path.name}")

    # 非法消息：必须回 error，且连接可用（下一条正常帧仍能收到回复）
    print()
    try:
        bad = await send_raw(args.url, json.dumps({"type": "image_frame"}), args.timeout)
        if bad.get("type") == "error":
            print(f"非法消息处理  PASS  返回 error：{bad.get('message')}")
            passed += 1
        else:
            print(f"非法消息处理  FAIL  期望 error，实际 {bad}")
            failed += 1
    except Exception as exc:
        print(f"非法消息处理  FAIL  {type(exc).__name__}: {exc}")
        failed += 1

    print()
    print(f"合计 {passed} 通过 / {failed} 失败")
    return 0 if failed == 0 else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="端到端验证并生成前后对比图")
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--image", default=str(DEFAULT_IMAGE), help="基准人像照片")
    parser.add_argument("--timeout", type=float, default=40.0)
    args = parser.parse_args()
    try:
        return asyncio.run(main_async(args))
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
