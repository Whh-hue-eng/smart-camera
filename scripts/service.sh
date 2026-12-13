#!/bin/bash
# ============================================================
# 相机后端服务管理
#
# 用法（在项目根目录执行）：
#   bash scripts/service.sh start     启动
#   bash scripts/service.sh stop      停止
#   bash scripts/service.sh restart   重启
#   bash scripts/service.sh status    看状态
#   bash scripts/service.sh log       跟踪日志（Ctrl+C 退出）
#   bash scripts/service.sh check     完整体检（环境 + 模型 + 接口）
#
# 为什么要有这个脚本：
#   手动输 uvicorn 那条命令太长，而且记不住进度；
#   服务崩了或者端口被占，不知道是哪个进程；
#   不知道模型有没有真的加载起来。
# ============================================================

set -u
cd "$(dirname "$0")/.." || exit 1
ROOT="$(pwd)"

PORT="${CAMERA_PORT:-6006}"
APP="ai_v2.server:app"
LOG_FILE="/tmp/camera_server.log"
BASE="http://127.0.0.1:$PORT"

G='\033[0;32m'; R='\033[0;31m'; Y='\033[0;33m'; B='\033[0;36m'; N='\033[0m'

# ---------- 工具函数 ----------

listener_pid() {
  # 监听该端口的进程号；没有就返回空
  ss -lptn "sport = :$PORT" 2>/dev/null \
    | grep -oP 'pid=\K[0-9]+' | head -1
}

health_ok() {
  curl -sf --max-time 2 "$BASE/health" >/dev/null 2>&1
}

# ---------- 命令 ----------

show_status() {
  local pid
  pid="$(listener_pid)"

  # 以 /health 为准：ss 在不同环境下抓 PID 的方式不一样，
  # 有时候抓不到但服务其实是好的，不能再因此误判成「未运行」。
  if health_ok; then
    echo -e "${G}● 运行中${N}"
    if [ -n "$pid" ]; then
      echo "  端口：$PORT    进程：$pid"
    else
      echo "  端口：$PORT"
    fi
    curl -s "$BASE/health" | python -c "
import json, sys
d = json.load(sys.stdin)
r = d.get('runtime') or {}
print('  设备：%s' % r.get('device', '未知'))
v = r.get('vram_allocated_gb')
if isinstance(v, (int, float)):
    print('  显存：%.2f GB / 24 GB' % v)
m = d.get('models') or {}
if m:
    print('  模型：' + '  '.join('%s=%s' % (k, 'ok' if v else '--') for k, v in m.items()))
" 2>/dev/null
    return 0
  fi

  if [ -n "$pid" ]; then
    echo -e "${Y}● 端口被占用但不健康${N}"
    echo "  端口：$PORT    进程：$pid"
    echo "  可能在启动中（模型要加载 30~40 秒），也可能启动失败。"
    echo "  看日志：tail -40 $LOG_FILE"
    return 2
  fi

  echo -e "${R}● 未运行${N}"
  echo "  端口 $PORT 没有监听"
  echo "  启动：bash scripts/service.sh start"
  return 1
}

do_start() {
  if health_ok; then
    echo -e "${G}服务已经在跑了${N}，不用重复启动。"
    show_status
    return 0
  fi

  local old
  old="$(listener_pid)"
  if [ -n "$old" ]; then
    echo -e "${Y}端口 $PORT 被进程 $old 占着但没响应，先清理${N}"
    kill -9 "$old" 2>/dev/null
    sleep 2
  fi

  echo -e "${B}正在启动（模型加载约 30~40 秒）…${N}"
  nohup python -m uvicorn "$APP" --host 0.0.0.0 --port "$PORT" > "$LOG_FILE" 2>&1 &
  local launch=$!
  echo "  进程号 $launch，日志 $LOG_FILE"

  for i in $(seq 1 60); do
    sleep 1
    if health_ok; then
      echo -e "${G}启动成功${N}（耗时 ${i} 秒）"
      show_status
      return 0
    fi
    # 进程已经死了就别等了
    if ! kill -0 "$launch" 2>/dev/null && ! health_ok; then
      echo -e "${R}启动失败${N}，进程已退出。日志最后 30 行："
      tail -30 "$LOG_FILE"
      return 1
    fi
    printf "."
  done

  echo ""
  echo -e "${Y}等了 60 秒还没就绪${N}，看日志：tail -40 $LOG_FILE"
  return 1
}

do_stop() {
  local pid
  pid="$(listener_pid)"

  # 不能只靠 ss 抓 PID：容器里经常抓不到，会误判成「没在跑」，
  # 结果旧进程一直活着，restart 等于没重启。所以用 pkill 兜底。
  if [ -n "$pid" ]; then
    echo "停止进程 $pid …"
    kill -9 "$pid" 2>/dev/null
  fi
  pkill -9 -f "uvicorn $APP" 2>/dev/null

  # 等端口真的释放
  local i
  for i in $(seq 1 10); do
    sleep 1
    if ! health_ok && [ -z "$(listener_pid)" ]; then
      echo -e "${G}已停止${N}"
      return 0
    fi
  done

  if health_ok; then
    echo -e "${R}还在响应，可能还有别的进程占着端口${N}"
    ss -lptn "sport = :$PORT" 2>/dev/null | tail -3
    return 1
  fi
  echo -e "${G}已停止${N}"
}

do_log() {
  if [ ! -f "$LOG_FILE" ]; then
    echo "还没有日志文件，服务没启动过？"
    return 1
  fi
  echo "跟踪 $LOG_FILE（Ctrl+C 退出）"
  tail -f "$LOG_FILE"
}

do_check() {
  echo "=========================================="
  echo " 体检"
  echo "=========================================="

  echo ""
  echo "【1】服务状态"
  show_status || true

  echo ""
  echo "【2】GPU"
  if command -v nvidia-smi >/dev/null 2>&1; then
    nvidia-smi --query-gpu=name,memory.used,memory.total,utilization.gpu \
               --format=csv,noheader 2>/dev/null | sed 's/^/  /'
  else
    echo "  nvidia-smi 不可用"
  fi

  echo ""
  echo "【3】关键依赖"
  python - <<'PY'
mods = [
    ("torch", "torch"), ("ultralytics", "ultralytics"),
    ("transformers", "transformers"), ("diffusers", "diffusers"),
    ("faster_whisper", "faster_whisper"),
    ("simple_lama_inpainting", "simple_lama_inpainting"),
    ("gfpgan", "gfpgan"), ("realesrgan", "realesrgan"),
    ("fastapi", "fastapi"), ("cv2", "opencv"),
]
import importlib
for name, label in mods:
    try:
        m = importlib.import_module(name)
        v = getattr(m, "__version__", "")
        print(f"  {label:<24} {v if v else 'ok'}")
    except Exception as exc:
        print(f"  {label:<24} 缺失 ({type(exc).__name__})")
PY

  echo ""
  echo "【4】模型文件"
  python - <<'PY'
from pathlib import Path
root = Path("models")
items = [
    ("Qwen2.5-3B", root / "Qwen2.5-3B-Instruct", 3000),
    ("SDXL Inpaint", root / "sdxl-inpaint", 8000),
    ("SAM2", root / "sam2-hiera-large", 500),
    ("Whisper", root / "whisper-medium", 900),
    ("GroundingDINO", root / "grounding-dino-tiny", 500),
    ("SAM 3（按描述找物体）", root / "sam3", 3000),
    ("Real-ESRGAN", root / "RealESRGAN_x4plus.pth", 50),
    ("GFPGAN", root / "GFPGANv1.4.pth", 250),
    ("YOLOv8n", root / "yolov8n.pt", 4),
    ("YOLOv8m（默认优先使用）", root / "yolov8m.pt", 40),
]
for name, path, min_mb in items:
    if not path.exists():
        print(f"  {name:<16} 缺失")
        continue
    if path.is_dir():
        size = sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
    else:
        size = path.stat().st_size
    mb = size / 1024 / 1024
    flag = "ok" if mb >= min_mb else "不完整"
    print(f"  {name:<16} {mb:8.0f} MB  {flag}")
PY

  echo ""
  echo "【5】接口连通"
  for ep in health models; do
    code=$(curl -s -o /dev/null -w "%{http_code}" --max-time 3 "$BASE/$ep" 2>/dev/null || echo "000")
    if [ "$code" = "200" ]; then
      echo -e "  /$ep  ${G}$code${N}"
    else
      echo -e "  /$ep  ${R}$code${N}"
    fi
  done

  echo ""
  echo "【6】模型加载情况（服务需在运行）"
  if health_ok; then
    curl -s "$BASE/models" | python -c "
import json, sys
try:
    d = json.load(sys.stdin)
except Exception:
    print('  拿不到 /models 内容'); raise SystemExit
for k, v in d.items():
    if isinstance(v, dict):
        if k == 'enhance':
            # 出片是两个子模型（超分、修脸），两个都加载了才算就绪
            loaded = all(bool((v.get(n) or {}).get('loaded')) for n in ('esrgan', 'gfpgan'))
        elif k == 'inpaint':
            # 填补引擎是一个分工入口：去掉用 LaMa、生成用 FLUX，看 LaMa 是否就绪
            loaded = v.get('lama_loaded')
        else:
            loaded = v.get('loaded', v.get('available'))
        err = v.get('load_error')
        state = 'ok' if loaded else ('未加载（首次调用时加载）' if not err else '错误')
        print(f'  {k:<14} {state}')
        if err:
            print(f'    └ {err}')
" 2>/dev/null || echo "  解析失败"
  else
    echo "  服务未运行，跳过"
  fi

  echo ""
  echo "=========================================="
}

usage() {
  cat <<EOF
相机后端服务管理

  bash scripts/service.sh start     启动（自动等健康检查通过）
  bash scripts/service.sh stop      停止
  bash scripts/service.sh restart   重启
  bash scripts/service.sh status    看状态
  bash scripts/service.sh log       跟踪日志
  bash scripts/service.sh check     完整体检

当前端口：$PORT（可用 CAMERA_PORT=6008 覆盖）
日志文件：$LOG_FILE
EOF
}

case "${1:-}" in
  start)   do_start ;;
  stop)    do_stop ;;
  restart) do_stop && { sleep 1; do_start; } ;;
  status)  show_status ;;
  log)     do_log ;;
  check)   do_check ;;
  *)       usage ;;
esac
