"""独立运行 AdcSR 做验证：不接入、不修改现有服务。

用法：python /root/autodl-tmp/AdcSR/run_ours.py
输入：/root/autodl-tmp/bad_photos/*.jpg
输出：/tmp/adcsr_out/*.png
"""
import copy
import glob
import os
import sys
import time

import torch
from PIL import Image
from torchvision import transforms

sys.path.insert(0, "/root/autodl-tmp/AdcSR")
os.chdir("/root/autodl-tmp/AdcSR")

from diffusers import StableDiffusionPipeline  # noqa: E402
from diffusers.models.autoencoders.vae import Decoder  # noqa: E402
from model import Net  # noqa: E402

SD_DIR = "/root/autodl-tmp/models-sd21-base"
OUT = "/tmp/adcsr_out"
os.makedirs(OUT, exist_ok=True)

device = torch.device("cuda")
t0 = time.time()
# 只下载了 fp16 权重文件；指定 fp32 让 diffusers 读进来后转 float32，
# 与 AdcSR 官方代码的默认精度保持一致，避免和 pkl 权重精度不一致
pipe = StableDiffusionPipeline.from_pretrained(
    SD_DIR, variant="fp16", torch_dtype=torch.float32,
    safety_checker=None, requires_safety_checker=False,
).to(device)
print(f"SD2.1-base 加载 {time.time() - t0:.1f}s", flush=True)

ckpt_halfdecoder = torch.load("./weight/pretrained/halfDecoder.ckpt", weights_only=False, map_location="cpu")
decoder = Decoder(
    in_channels=4, out_channels=3,
    up_block_types=["UpDecoderBlock2D"] * 4,
    block_out_channels=[64, 128, 256, 256],
    layers_per_block=2, norm_num_groups=32, act_fn="silu",
    norm_type="group", mid_block_add_attention=True,
).to(device)
decoder_ckpt = {k.replace("decoder.", ""): v for k, v in ckpt_halfdecoder["state_dict"].items() if "decoder" in k}
decoder.load_state_dict(decoder_ckpt, strict=True)
print("剪枝 VAE 解码器加载完成", flush=True)

model = torch.nn.DataParallel(Net(pipe.unet, copy.deepcopy(decoder)))
model.load_state_dict(torch.load("./weight/net_params_200.pkl", weights_only=False, map_location="cpu"))
model = torch.nn.Sequential(
    model.module, *decoder.up_blocks, decoder.conv_norm_out, decoder.conv_act, decoder.conv_out,
).to(device).eval()
print("AdcSR 权重加载完成", flush=True)

del pipe
torch.cuda.empty_cache()

with torch.no_grad():
    for path in sorted(glob.glob("/root/autodl-tmp/bad_photos/*.jpg")):
        name = os.path.basename(path).replace(".jpg", "")
        im = Image.open(path).convert("RGB")
        im.thumbnail((640, 640))  # 输入最长边 640，输出约 2560，避免解码时爆显存
        LR = transforms.ToTensor()(im).to(device).unsqueeze(0) * 2 - 1
        torch.cuda.reset_peak_memory_stats()
        t = time.time()
        SR = model(LR)
        dt = time.time() - t
        SR = (SR - SR.mean(dim=[2, 3], keepdim=True)) / SR.std(dim=[2, 3], keepdim=True) \
            * LR.std(dim=[2, 3], keepdim=True) + LR.mean(dim=[2, 3], keepdim=True)
        out = transforms.ToPILImage()((SR[0] / 2 + 0.5).clamp(0, 1).cpu())
        out.save(os.path.join(OUT, name + ".png"))
        print(f"{name}: 输入 {im.size} → 输出 {out.size}，{dt:.2f}s，峰值显存 {torch.cuda.max_memory_allocated()/1024**3:.1f} GB", flush=True)
print("ADCSR_DONE", flush=True)
