# 智慧相机 AI 模块 GPU 迁移说明

## 1. 文档目的

本文档用于把当前 CPU 版本的 AI 模块迁移到一台带 NVIDIA RTX 5060 Laptop GPU（8GB 显存）的电脑，并完成 GPU 性能验证。

当前 CPU 版本功能链路已经跑通，但有脸图片推理约需 30～90 秒，无法满足“几秒内更新一次”的产品目标。GPU 迁移的主要目的不是重写算法，而是验证 Qwen3-VL-2B 在 GPU 上能否把单次分析降到 1～5 秒级别。

## 2. 当前模块状态

公开接口：

```python
def infer_image(image_bytes: bytes) -> dict
```

输入：

- JPEG 原始 bytes
- 不是 Base64
- 不是图片路径

输出只允许：

```json
{
  "brightness": 1.0,
  "saturation": 1.0,
  "note": "保持当前画面"
}
```

当前处理链路：

```text
JPEG bytes
→ OpenCV 解码与缩放
→ OpenCV 客观指标
→ MediaPipe Face/Pose 检测
→ 构造 Prompt
→ Qwen3-VL-2B-Instruct 推理
→ JSON 解析与范围校验
→ 客观指标兜底
→ 返回三字段 dict
```

当前代码已经支持设备切换：

- `AI_MODEL_DEVICE=cpu`：当前默认
- `AI_MODEL_DEVICE=cuda`：迁移目标
- `AI_MODEL_TORCH_DTYPE=float32`：当前 CPU 配置
- `AI_MODEL_TORCH_DTYPE=bfloat16`：GPU 推荐配置

核心文件：

```text
ai_pipeline/infer.py
ai_pipeline/config.py
ai_pipeline/qwen_runtime.py
ai_pipeline/prompt.py
ai_pipeline/guardrails.py
ai_pipeline/output_parser.py
```

## 3. 目标硬件

已知目标电脑配置：

- AMD Ryzen 9 8945HX
- 32GB RAM
- NVIDIA GeForce RTX 5060 Laptop GPU，8GB 显存
- Windows 64 位

关键限制：

- 8GB 显存对 Qwen3-VL-2B BF16 来说比较紧，但不一定不够。
- RTX 5060 属于较新的 GPU 架构，必须使用支持它的 CUDA/PyTorch 版本。
- MediaPipe 仍然主要使用 CPU，不需要 GPU 迁移。

## 4. 迁移前不要修改的内容

迁移 GPU 版本时，以下接口和业务边界不能改变：

- 函数名仍然是 `infer_image`
- 输入仍然是 JPEG bytes
- 输出只有 brightness、saturation、note
- 不启动 HTTP/WebSocket 服务
- 不监听端口
- 不读取摄像头
- 不接受 Base64
- 不增加正式返回字段
- 不改变 note 不超过20个汉字的要求

GPU 迁移只改变：
- 运行设备
- PyTorch/CUDA 环境
- 模型精度
- 推理性能
- 必要的显存优化

## 5. 第一步：验证 GPU 和 PyTorch

在新电脑上先检查：

```powershell
python -c "import torch; print(torch.__version__); print(torch.version.cuda); print(torch.cuda.is_available()); print(torch.cuda.get_device_name(0)); print(torch.cuda.get_device_capability(0))"
```

期望结果：

- `torch.cuda.is_available()` 为 `True`
- `torch.cuda.get_device_name(0)` 显示 RTX 5060
- 设备算力信息能被正常打印

再做一次真实 GPU 计算：

```powershell
python -c "import torch; x=torch.randn(2048,2048,device='cuda',dtype=torch.bfloat16); y=x@x; torch.cuda.synchronize(); print('GPU ok')"
```

如果报错，先不要继续迁移。RTX 50 系列需要安装支持 Blackwell 架构的新版本 CUDA PyTorch。具体安装命令以 PyTorch 官网当前提供的 CUDA 12.8 或更新版本为准。

同时检查：

```powershell
nvidia-smi
```

确认驱动、显存和当前 CUDA 版本。

## 6. 第二步：创建独立虚拟环境

不要在旧 CPU 虚拟环境上直接升级，建议新建：

```powershell
cd C:\path\to\AestheticCamera_AI_Module_v1.0
python -m venv .venv-ai-gpu
.\.venv-ai-gpu\Scripts\activate
python -m pip install --upgrade pip
```

安装 CUDA 版 PyTorch 和 torchvision。必须选择与当前 Python 版本、CUDA 和 RTX 5060 兼容的版本。

然后安装：

```powershell
pip install -r requirements-ai.txt
```

注意：`requirements-ai.txt` 中的 torch/torchvision 版本可能需要根据 GPU 电脑的实际情况调整。不要混用 CPU 版和 CUDA 版的 torch。

## 7. 第三步：迁移代码和模型

复制：

```text
ai_pipeline/
run_infer.py
run_infer.bat
requirements-ai.txt
README_AI.md
PERFORMANCE_REPORT.md
download_models.py
```

模型需要：

```text
Qwen3-VL-2B-Instruct/
face_landmarker.task
pose_landmarker_lite.task
```

建议放在英文路径，例如：

```text
D:\ai_models\
```

然后复制：

```text
ai_pipeline/local_settings.example.py
```

改名为：

```text
ai_pipeline/local_settings.py
```

写入：

```python
from pathlib import Path

ASCII_MODEL_DIR = Path(r"D:\ai_models")
```

原因：MediaPipe 在 Windows 上无法读取中文模型路径。

## 8. 第四步：设置 GPU 配置

在启动 Python 前设置：

```powershell
$env:AI_MODEL_DEVICE="cuda"
$env:AI_MODEL_TORCH_DTYPE="bfloat16"
$env:AI_MODEL_MAX_SIDE="384"
$env:AI_MODEL_MAX_NEW_TOKENS="64"
```

先运行无模型或小图测试，再运行真实人像：

```powershell
python tests\test_contract.py
python run_infer.py samples\强逆光.jpg
```

如果出现显存不足，按顺序尝试：

1. `AI_MODEL_MAX_SIDE=256`
2. `AI_MODEL_MAX_NEW_TOKENS=32`
3. 使用 4-bit 量化
4. 使用 `device_map="auto"` 或部分 CPU offload
5. 降低图片输入尺寸

不要一上来通过降低输出质量来掩盖问题，先确认显存和模型加载是否正常。

## 9. 第五步：性能测试

至少使用以下样例：

- 强逆光
- 顺光
- 室内正常
- 侧脸
- 多人
- 无人脸
- 过暗

每张图片记录：

- 冷启动加载时间
- 热启动首次推理时间
- 热启动第2～5次推理时间
- 中位耗时
- 最大耗时
- GPU 显存占用
- 输入分辨率
- 输出是否合法
- note 是否符合预期

建议使用现有：

```text
tests/benchmark.py
tests/warm_benchmark.py
```

`warm_benchmark.py` 应在同一个进程内先加载模型，再连续推理多次，以区分“模型加载”和“单帧推理”。

## 10. 性能目标

根据当前产品目标，建议按以下档位判断：

- 单帧 1～5 秒：可以支持“每几秒更新一次”的广义实时
- 单帧 2 秒以内：较好
- 单帧 1 秒以内：优秀
- 单帧超过 5 秒：需要继续优化或降低调用频率
- 4～5 帧/秒（200ms 左右）：大概率不是 Qwen3-VL-2B + Transformers 能稳定达到的目标

即使 GPU 很快，也不建议每一帧都调用 Qwen。应采用快慢双通道：

- OpenCV + MediaPipe：高频快速反馈
- Qwen3-VL-2B：低频深度分析
- 前端保持上一次有效结果
- 服务端丢弃过期帧

## 11. 必须做的回归测试

GPU 迁移后，需要重新验证：

- 输出仍然只有三个字段
- 没有人脸和人体时返回 1.0 / 1.0
- JSON 解析失败时安全回退
- brightness、saturation 不越界
- note 不超过20个汉字
- 没有 NaN、Infinity、null
- 强逆光和主体偏暗场景仍然能触发兜底
- 多人、侧脸、无人脸场景不崩溃

## 12. 常见问题

### 问题：torch.cuda.is_available() 为 False

可能原因：

- 安装了 CPU 版 PyTorch
- CUDA 版本不支持 RTX 5060
- 驱动版本过旧
- Python 版本与 PyTorch wheel 不匹配

### 问题：CUDA out of memory

优先尝试：

- 降低 `AI_MODEL_MAX_SIDE`
- 降低 `AI_MODEL_MAX_NEW_TOKENS`
- 确认 batch size 为1
- 确认使用了 `torch.inference_mode()`
- 检查是否有其他进程占用显存

### 问题：模型能加载但推理很慢

检查：

- 模型是否真的在 CUDA 上
- 是否使用了 bfloat16
- 是否误用了 CPU 版 torch
- 是否每次调用都重新加载模型
- 是否把完整高分辨率图片送入模型

### 问题：MediaPipe 读不到模型

检查：

- `local_settings.py` 的 `ASCII_MODEL_DIR`
- 模型路径是否包含中文
- 两个 `.task` 文件是否存在

## 13. 交付给下一个 AI 的检查表

- [ ] GPU 电脑的 `torch.cuda.is_available()` 为 True
- [ ] RTX 5060 能完成 bfloat16 矩阵计算
- [ ] 新建 GPU 虚拟环境
- [ ] CUDA 版 torch/torchvision 版本匹配
- [ ] 模型目录为英文路径
- [ ] `local_settings.py` 已配置
- [ ] `AI_MODEL_DEVICE=cuda`
- [ ] `AI_MODEL_TORCH_DTYPE=bfloat16`
- [ ] 7 类样例全部跑通
- [ ] 接口三字段约束仍然通过
- [ ] 记录冷启动、热启动、显存和 P95 耗时
- [ ] 更新 PERFORMANCE_REPORT.md
- [ ] 明确是否达到每几秒更新一次的产品目标
- [ ] 如果仍慢，提出量化和快慢双通道方案

## 14. 交接结论

当前 CPU 版本是一个功能完整的原型，但速度不满足实时拍摄指导。GPU 迁移的优先目标是先验证 Qwen3-VL-2B 的冷启动、热启动和显存表现，而不是立刻重写算法。

如果 RTX 5060 上能做到约 1～5 秒/次，就按“快慢双通道”落地；如果仍然超过 5 秒，再考虑量化、更小模型或者把 Qwen 调用限制在按快门/低频分析场景。
