#!/bin/bash
# ============================================================
# 模型一键下载脚本
#
# 用途：AutoDL 的数据盘不能做镜像，服务器一旦重置，模型全没。
#       这个脚本把所有模型的下载命令固化下来，重置后跑一遍即可恢复。
#
# 用法：
#   bash scripts/download_models.sh              # 全部下载
#   bash scripts/download_models.sh qwen sdxl    # 只下指定几个
#   bash scripts/download_models.sh --check      # 只检查现有文件是否完整
#   bash scripts/download_models.sh --list       # 列出所有模型和大小
#
# 关键设计：
#   1. 全部走 hf-mirror.com，不用代理，速度最快
#   2. GroundingDINO 用 curl 逐文件下——huggingface_hub 在这个环境
#      会因 httpcore/h2 版本冲突报 TypeError（详见 docs 里的坑位记录）
#   3. 所有下载都支持断点续传，中断了重跑即可
#   4. 下完自动校验文件大小，打印汇总表
# ============================================================

set -u
cd "$(dirname "$0")/.." || exit 1

ROOT="$(pwd)"
MODELS="$ROOT/models"
export HF_ENDPOINT="${HF_ENDPOINT:-https://hf-mirror.com}"
# 下载阶段不需要代理，开了反而绕远路
unset http_proxy https_proxy HTTPS_PROXY HTTP_PROXY

mkdir -p "$MODELS"

# ---- 颜色 ----
G='\033[0;32m'; Y='\033[0;33m'; R='\033[0;31m'; B='\033[0;36m'; N='\033[0m'

ok()   { echo -e "${G}[OK]${N} $*"; }
warn() { echo -e "${Y}[--]${N} $*"; }
fail() { echo -e "${R}[!!]${N} $*"; }
step() { echo -e "\n${B}===> $*${N}"; }

# ============================================================
# 模型清单：名称 / 目标目录 / 预期大小(MB) / 下载方式
# ============================================================
declare -A SIZE=(
  [qwen]=6200
  [sdxl]=17000
  [sam2]=1000
  [whisper]=1900
  [grounding]=660
  [esrgan]=64
  [gfpgan]=333
  [yolo]=6
  [lama]=200
)

declare -A DESC=(
  [qwen]="Qwen2.5-3B-Instruct  指令理解（阿里）"
  [sdxl]="SDXL Inpainting      大面积重绘（Stability AI）"
  [sam2]="SAM2 hiera-large     精确分割（Meta）"
  [whisper]="Whisper medium      语音识别（OpenAI）"
  [grounding]="GroundingDINO tiny  开放词表检测（IDEA）"
  [esrgan]="Real-ESRGAN x4plus   超分辨率（腾讯 ARC）"
  [gfpgan]="GFPGAN v1.4          人脸修复（腾讯 ARC）"
  [yolo]="YOLOv8n             实时检测（Ultralytics）"
  [lama]="LaMa                小面积填补（三星）"
)

ALL="qwen sdxl sam2 whisper grounding esrgan gfpgan yolo lama"

# ============================================================
# 下载函数
# ============================================================

# HF 模型，用 huggingface_hub 的 snapshot_download
dl_hf() {
  local repo="$1" dir="$2"
  python - "$repo" "$dir" <<'PY'
import sys, os
from huggingface_hub import snapshot_download
repo, target = sys.argv[1], sys.argv[2]
os.makedirs(target, exist_ok=True)
try:
    snapshot_download(
        repo_id=repo,
        local_dir=target,
        allow_patterns=None,
        ignore_patterns=["*.msgpack", "*.h5", "*.ot", "*.onnx_data"],
    )
    print("done")
except Exception as exc:
    print(f"FAILED: {type(exc).__name__}: {exc}")
    sys.exit(1)
PY
}

# 直链文件，用 curl（支持断点续传）
dl_url() {
  local url="$1" out="$2"
  mkdir -p "$(dirname "$out")"
  curl -L -C - --retry 5 --retry-delay 3 --retry-all-errors \
       -o "$out" "$url" 2>&1 | tail -3
}

# GroundingDINO：逐文件 curl，绕开 huggingface_hub 的 httpcore 问题
dl_grounding() {
  local dir="$MODELS/grounding-dino-tiny"
  mkdir -p "$dir"
  local base="https://hf-mirror.com/IDEA-Research/grounding-dino-tiny/resolve/main"

  for f in config.json preprocessor_config.json tokenizer.json \
           tokenizer_config.json special_tokens_map.json vocab.txt; do
    if [ -s "$dir/$f" ]; then
      warn "已存在 $f，跳过"
    else
      echo "  下 $f"
      curl -sL --retry 5 -o "$dir/$f" "$base/$f"
    fi
  done

  # 主权重 658MB，单独一条以便看到进度
  if [ -s "$dir/model.safetensors" ]; then
    local sz
    sz=$(du -m "$dir/model.safetensors" | cut -f1)
    if [ "$sz" -gt 600 ]; then
      ok "model.safetensors 已完整（${sz}MB）"
      return 0
    fi
    warn "model.safetensors 不完整（${sz}MB），继续下载"
  fi

  curl -L -C - --retry 8 --retry-delay 5 --retry-all-errors \
       -o "$dir/model.safetensors" "$base/model.safetensors"
}

# ============================================================
# 逐个模型
# ============================================================

do_qwen() {
  step "Qwen2.5-3B-Instruct（指令理解）"
  dl_hf "Qwen/Qwen2.5-3B-Instruct" "$MODELS/Qwen2.5-3B-Instruct"
}

do_sdxl() {
  step "SDXL Inpainting（大面积重绘，最大一个 17GB）"
  dl_hf "diffusers/stable-diffusion-xl-1.0-inpainting-0.1" "$MODELS/sdxl-inpaint"
}

do_sam2() {
  step "SAM2 hiera-large（精确分割）"
  dl_hf "facebook/sam2-hiera-large" "$MODELS/sam2-hiera-large"
}

do_whisper() {
  step "Whisper medium（语音识别）"
  dl_hf "Systran/faster-whisper-medium" "$MODELS/whisper-medium"
}

do_grounding() {
  step "GroundingDINO tiny（按文字找物体）"
  dl_grounding
}

do_esrgan() {
  step "Real-ESRGAN x4plus（超分辨率，64MB）"
  dl_url "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/RealESRGAN_x4plus.pth" \
         "$MODELS/RealESRGAN_x4plus.pth"
}

do_gfpgan() {
  step "GFPGAN v1.4（人脸修复，333MB）"
  dl_url "https://github.com/TencentARC/GFPGAN/releases/download/v1.3.4/GFPGANv1.4.pth" \
         "$MODELS/GFPGANv1.4.pth"
}

do_yolo() {
  step "YOLOv8n（实时检测，6MB）"
  dl_url "https://github.com/ultralytics/assets/releases/download/v8.2.0/yolov8n.pt" \
         "$MODELS/yolov8n.pt"
  step "YOLOv8m（中号检测，52MB；系统默认优先使用，比小号更准）"
  dl_url "https://github.com/ultralytics/assets/releases/download/v8.3.0/yolov8m.pt" \
         "$MODELS/yolov8m.pt"
}

do_lama() {
  step "LaMa（小面积填补，pip 包首次调用时自动下载）"
  if python -c "import simple_lama_inpainting" 2>/dev/null; then
    ok "simple-lama-inpainting 已安装（模型首次调用时自动下载到 ~/.cache）"
  else
    warn "未安装，执行 pip install simple-lama-inpainting"
    pip install -q simple-lama-inpainting -i https://pypi.tuna.tsinghua.edu.cn/simple
    ok "安装完成（模型首次调用时自动下载）"
  fi
}

# ============================================================
# 校验
# ============================================================
check_all() {
  step "校验模型完整性"
  printf "%-14s %-12s %-12s %s\n" "模型" "预期" "实际" "状态"
  printf "%-14s %-12s %-12s %s\n" "----" "----" "----" "----"

  local total_expect=0 total_actual=0

  for k in $ALL; do
    local exp=${SIZE[$k]} act=0 path=""
    case $k in
      qwen)     path="$MODELS/Qwen2.5-3B-Instruct" ;;
      sdxl)     path="$MODELS/sdxl-inpaint" ;;
      sam2)     path="$MODELS/sam2-hiera-large" ;;
      whisper)  path="$MODELS/whisper-medium" ;;
      grounding) path="$MODELS/grounding-dino-tiny" ;;
      esrgan)   path="$MODELS/RealESRGAN_x4plus.pth" ;;
      gfpgan)   path="$MODELS/GFPGANv1.4.pth" ;;
      yolo)     path="$MODELS/yolov8n.pt" ;;
      lama)     act=1; path="" ;;   # pip 包，单独判断
    esac

    if [ -n "$path" ] && [ -e "$path" ]; then
      act=$(du -sm "$path" 2>/dev/null | cut -f1)
      act=${act:-0}
    fi

    total_expect=$((total_expect + exp))
    total_actual=$((total_actual + act))

    local ratio
    if [ "$exp" -gt 0 ]; then
      ratio=$((act * 100 / exp))
    else
      ratio=0
    fi

    if [ "$ratio" -ge 85 ]; then
      printf "%-14s %-12s %-12s ${G}%s${N}\n" "$k" "${exp}MB" "${act}MB" "完整(${ratio}%)"
    elif [ "$ratio" -ge 30 ]; then
      printf "%-14s %-12s %-12s ${Y}%s${N}\n" "$k" "${exp}MB" "${act}MB" "不完整(${ratio}%)"
    else
      printf "%-14s %-12s %-12s ${R}%s${N}\n" "$k" "${exp}MB" "${act}MB" "缺失"
    fi
  done

  echo ""
  echo "合计：预期 ${total_expect}MB，实际 ${total_actual}MB"
}

# ============================================================
# 入口
# ============================================================
case "${1:-}" in
  --list)
    echo "可用模型："
    for k in $ALL; do
      printf "  %-12s %s  (%sMB)\n" "$k" "${DESC[$k]}" "${SIZE[$k]}"
    done
    echo ""
    echo "用法：bash scripts/download_models.sh [模型名...]"
    echo "      bash scripts/download_models.sh --check"
    exit 0
    ;;
  --check)
    check_all
    exit 0
    ;;
esac

if [ $# -eq 0 ]; then
  TARGETS="$ALL"
else
  TARGETS="$*"
fi

echo "=========================================="
echo " 智能摄影辅助系统 · 模型下载"
echo " 目标目录：$MODELS"
echo " 下载源：$HF_ENDPOINT"
echo "=========================================="

for k in $TARGETS; do
  if [ -z "${SIZE[$k]:-}" ]; then
    fail "未知模型：$k（用 --list 看可选项）"
    continue
  fi
  "do_$k" || fail "$k 下载失败，可重跑（支持断点续传）"
done

check_all

echo ""
echo "=========================================="
echo " 全部完成。启动服务："
echo "   cd $ROOT && python -m uvicorn ai_v2.server:app --host 0.0.0.0 --port 6006"
echo "=========================================="
