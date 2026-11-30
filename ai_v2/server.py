"""指令解析服务。

最小可用：两个接口
- GET  /health     看模型加载状态和显存
- POST /interpret  一句话 → 指令

启动：
    uvicorn ai_v2.server:app --host 0.0.0.0 --port 8000
"""

import logging
import threading
import time

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from . import intent, runtime

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s | %(message)s",
)
LOGGER = logging.getLogger(__name__)

app = FastAPI(title="摄影指令解析服务", version="2.0.0")

# 本地开发时前端在 8443、后端在 8000，需要放行跨域
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class InterpretRequest(BaseModel):
    text: str = Field(..., description="用户说的原话，中文口语")


class InterpretResponse(BaseModel):
    ok: bool
    command: dict
    elapsed_ms: int


@app.get("/health")
def health():
    return {"status": "ok", "runtime": runtime.info()}


@app.post("/warmup")
def warmup():
    ok = runtime.warmup()
    return {"ok": ok, "runtime": runtime.info()}


@app.post("/interpret", response_model=InterpretResponse)
def do_interpret(req: InterpretRequest):
    t0 = time.time()
    cmd = intent.interpret(req.text)
    payload = intent.to_frontend(cmd)
    elapsed = int((time.time() - t0) * 1000)
    LOGGER.info("请求完成 | %r → %s | %d ms", req.text, payload.get("type"), elapsed)
    return InterpretResponse(ok=payload.get("type") != "unknown", command=payload, elapsed_ms=elapsed)


@app.on_event("startup")
def _startup_warmup():
    """后台预热，避免第一条真实请求等 10 秒加载。"""
    def _run():
        time.sleep(0.5)
        LOGGER.info("开始预热模型…")
        runtime.warmup()
    threading.Thread(target=_run, daemon=True).start()
