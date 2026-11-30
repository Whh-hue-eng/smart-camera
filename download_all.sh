#!/bin/bash
# 一键拉齐所有模型。换机器/换平台后跑这个，约 10~20 分钟。
# 用法：bash download_all.sh [目标目录]
set -u
TARGET="${1:-$(pwd)/models}"
cd "$(dirname "$0")"
mkdir -p "$TARGET"

echo "模型目录：$TARGET"
echo "可用空间：$(df -h "$TARGET" | tail -1 | awk '{print $4}')"
echo

fetch() {
  local name="$1" repo="$2" dir="$3"
  if [ -d "$TARGET/$dir" ] && [ -n "$(ls -A "$TARGET/$dir" 2>/dev/null)" ]; then
    echo "[跳过] $name 已存在"
    return 0
  fi
  echo "[下载] $name"
  modelscope download --model "$repo" --local_dir "$TARGET/$dir" >/dev/null 2>&1 \
    && echo "      完成 $(du -sh "$TARGET/$dir" 2>/dev/null | cut -f1)" \
    || echo "      失败：$name（可能模型 ID 变了，手动确认）"
}

# ② 理解：6.2 GB
fetch "Qwen2.5-3B"        "Qwen/Qwen2.5-3B-Instruct"                    "Qwen2.5-3B-Instruct"
# ③ 分割：1.0 GB
fetch "SAM2-hiera-large"  "facebook/sam2-hiera-large"                   "sam2-hiera-large"
# ④ 生成：17 GB
fetch "SDXL-Inpaint"      "AI-ModelScope/stable-diffusion-xl-1.0-inpainting-0.1" "sdxl-inpaint"

# ⑤ 超分：64 MB
if [ ! -f "$TARGET/RealESRGAN_x4plus.pth" ]; then
  echo "[下载] Real-ESRGAN x4plus"
  curl -sL -o "$TARGET/RealESRGAN_x4plus.pth" \
    "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth" \
    && echo "      完成 $(du -h "$TARGET/RealESRGAN_x4plus.pth" | cut -f1)" \
    || echo "      失败：Real-ESRGAN"
else
  echo "[跳过] Real-ESRGAN 已存在"
fi

# ⑥ 人脸修复：约 350 MB（GFPGAN，比 CodeFormer 好集成）
if [ ! -f "$TARGET/GFPGANv1.4.pth" ]; then
  echo "[下载] GFPGAN v1.4"
  curl -sL -o "$TARGET/GFPGANv1.4.pth" \
    "https://github.com/TencentARC/GFPGAN/releases/download/v1.3.4/GFPGANv1.4.pth" \
    && echo "      完成 $(du -h "$TARGET/GFPGANv1.4.pth" | cut -f1)" \
    || echo "      失败：GFPGAN"
else
  echo "[跳过] GFPGAN 已存在"
fi

echo
echo "===== 完成 ====="
du -sh "$TARGET"/* 2>/dev/null | sort -hr
