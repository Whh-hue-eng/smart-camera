#!/bin/bash
# 启动指令解析服务
# 用法：bash ai_v2/run_server.sh [端口]
set -e
cd "$(dirname "$0")/.."
PORT="${1:-8000}"
export INTENT_MODEL_DIR="${INTENT_MODEL_DIR:-/root/autodl-tmp/smart-camera/models/Qwen2.5-3B-Instruct}"
echo "模型目录：$INTENT_MODEL_DIR"
echo "服务端口：$PORT"
python -m uvicorn ai_v2.server:app --host 0.0.0.0 --port "$PORT"
