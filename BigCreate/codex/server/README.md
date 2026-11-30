# Camera WebSocket Backend

This is the lightweight channel backend for the Uni-App camera client. It uses Python's standard library plus the `websockets` package.

**AI inference is now wired in.** `server/handlers/processor.py` calls `ai_pipeline.infer_image()`; see `../INTEGRATION.md` for the full merge notes, startup timing and verification steps.

## 1. Local startup

The AI module needs torch + CUDA, so **use `server/run_ai.bat`** (double-click). It points at the GPU interpreter and sets `CAMERA_AI_HOME`. The old `run.bat` uses the system `py`/`python`, which has no torch — only use it when `MOCK_MODE=True`.

Manual equivalent, from the project root `codex`:

```powershell
$env:CAMERA_PYTHON = "D:\AI_Projects\cam-ai-gpu\python.exe"
$env:CAMERA_AI_HOME = "D:\camera\AestheticCamera_AI_Module_v1.0"
& $env:CAMERA_PYTHON -m server.main
```

Expected output (after ~28 s of warm-up):

```text
INFO camera_server: AI 预热完成 elapsed_ms=4571
INFO camera_server: WebSocket server on 0.0.0.0:8000
```

The port is not listening until the last line appears. Connecting earlier will be refused.

To go back to the deterministic stub without a GPU, set `MOCK_MODE = True` in `server/config.py`.

The existing root `start_server.py` and `start_server.bat` are unrelated static-file servers and are intentionally unchanged.

## 2. Phone testing

1. Start `server/run.bat` on the backend computer.
2. Run `ipconfig` and note the computer's Wi-Fi IPv4 address, such as `192.168.1.100`.
3. Connect the phone and computer to the same Wi-Fi, or use a phone hotspot if the campus network isolates devices.
4. During development, change only the frontend `WS_URL` from `ws://127.0.0.1:8000` to `ws://192.168.1.100:8000`. Keep the backend `HOST` as `0.0.0.0`.
5. Run the Uni-App project to the real phone and allow camera permission.

The backend listens on all interfaces so a phone can reach it. A normal HTTP server is not a WebSocket server.

## 3. Team extension points

- **组员2 AI**: done — `handlers/processor.py` implements `process(jpeg_bytes, timestamp) -> dict` and calls `ai_pipeline`. Keep transport code untouched.
- **组员3 服务端路由**: add a handler and register its message type in `router.py`; do not put unrelated routing logic in `image_frame.py`.
- **组员4 滤镜**: read `getApp().globalData.adjustResult` on the frontend; do not modify this backend channel.

`MOCK_MODE = False` by default, so every valid frame is sent to the real model.

## 4. Clients and verification

`server/test_client.py` sends one image and validates the reply. `server/verify_e2e.py` sends four frames (normal / dimmed / too dark / no face), checks every branch, and writes before-after images to `codex/verify_out/`.

```powershell
D:\AI_Projects\cam-ai-gpu\python.exe -m server.test_client --image samples\face.jpg --timeout 30
D:\AI_Projects\cam-ai-gpu\python.exe -m server.verify_e2e
```

The client checks `type`, `brightness`, `saturation`, and `note` in the reply. It also rejects payloads over 1 MB so oversized frames are caught before the server closes the connection.

## 5. Communication protocol

Frontend to backend:

```json
{
  "type": "image_frame",
  "data": "base64图片字符串",
  "timestamp": 1710000000000
}
```

- `type`: fixed as `image_frame`.
- `data`: pure Base64 image content.
- `timestamp`: millisecond timestamp from the client.

Backend to frontend:

```json
{
  "type": "adjust_command",
  "brightness": 1.35,
  "saturation": 1.0,
  "note": "已适当提亮画面"
}
```

- `type`: fixed as `adjust_command`.
- `brightness`: brightness coefficient; `1.0` is unchanged.
- `saturation`: saturation coefficient.
- `note`: text guidance for the frontend.

The `data` field is a pure Base64 string without a `data:image/...;base64,` prefix. Invalid messages receive `{ "type": "error", "message": "..." }` and do not close the connection. While one frame is processing, newer frames are dropped and logged at warning level.
