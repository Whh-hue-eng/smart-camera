#!/bin/bash
# 一键把服务暴露到公网（Cloudflare Tunnel，免费、免备案、自带 HTTPS）
# 用法：bash ai_v2/run_public.sh [端口]
set -u
cd "$(dirname "$0")/.."
PORT="${1:-8000}"

echo "=========================================="
echo " 智能摄影辅助系统 · 公网启动"
echo "=========================================="

# 1) 后台起服务
echo "[1/3] 启动后端 + 前端…"
python -m uvicorn ai_v2.server:app --host 0.0.0.0 --port "$PORT" > /tmp/camera_server.log 2>&1 &
SERVER_PID=$!
echo "      PID $SERVER_PID，日志 /tmp/camera_server.log"

# 等服务起来（最多 60 秒）
for i in $(seq 1 60); do
  if curl -s "http://127.0.0.1:$PORT/health" > /dev/null 2>&1; then
    echo "      服务就绪（${i}s）"
    break
  fi
  sleep 1
done

# 2) 检查 cloudflared
echo "[2/3] 检查 cloudflared…"
if ! command -v cloudflared > /dev/null 2>&1; then
  if [ ! -f ./cloudflared ]; then
    echo "      首次使用，正在下载 cloudflared（约 40MB）…"
    curl -sL -o cloudflared \\
      "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64" \\
      && chmod +x cloudflared
  fi
  CF=./cloudflared
else
  CF=cloudflared
fi
echo "      使用 $CF"

# 3) 起隧道
echo "[3/3] 建立公网隧道…"
echo ""
echo "  稍等十几秒，下面会打印一个 https://xxx.trycloudflare.com 地址"
echo "  用手机打开它即可（自带 HTTPS，摄像头和麦克风都能用）"
echo "  按 Ctrl+C 关闭公网访问（服务本身不会停）"
echo ""
"$CF" tunnel --url "http://127.0.0.1:$PORT"

# 隧道退出后清理
kill $SERVER_PID 2>/dev/null
