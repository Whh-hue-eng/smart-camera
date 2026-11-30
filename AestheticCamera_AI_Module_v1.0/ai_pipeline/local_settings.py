from pathlib import Path

# 本机配置（不进版本库）。模型与 MediaPipe task 都在项目内的 models 目录下。
# 路径必须是纯英文，MediaPipe 在 Windows 上读不了中文路径。
ASCII_MODEL_DIR = Path(r"D:\camera\AestheticCamera_AI_Module_v1.0\models")

# GPU 配置：auto 表示有 CUDA 就用，没有则自动退回 CPU。
MODEL_DEVICE = "auto"
MODEL_TORCH_DTYPE = "bfloat16"

# v1 输出三个字段（scene/fact/note），比只输出两个系数略长，留一点余量。
MODEL_MAX_SIDE = 384
MODEL_MAX_NEW_TOKENS = 80
