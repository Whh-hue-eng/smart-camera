# 组员3联调说明

## 1. 你拿到的是什么

这是一个纯 Python AI 模块，不是 HTTP/WebSocket 服务。

唯一公开入口：

```python
from ai_pipeline.infer import infer_image

result = infer_image(jpeg_bytes)
```

输入必须是 JPEG 原始 `bytes`，不是 Base64，不是图片路径。

输出必须只有三个字段：

```python
{
    "brightness": 1.0,
    "saturation": 1.0,
    "note": "保持当前画面"
}
```

字段约束：

- brightness：float，0.5～2.0，1.0 表示不调整
- saturation：float，0.0～2.0，1.0 表示不调整
- note：中文 str，不超过20个汉字

## 2. 环境

建议 Python 3.13 或 3.12：

```powershell
python -m venv .venv-ai
.\.venv-ai\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements-ai.txt
```

如果 CPU 安装 PyTorch 很慢，可以使用：

```powershell
pip install torch==2.15.0 torchvision==0.29.2 --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements-ai.txt
```

## 3. 模型文件

需要三个模型：

- Qwen3-VL-2B-Instruct，约 4.2GB
- face_landmarker.task，约 3.7MB
- pose_landmarker_lite.task，约 5.8MB

可以运行：

```powershell
python download_models.py
```

模型默认下载到 `D:\ai_models`。

然后复制：

```text
ai_pipeline/local_settings.example.py
```

改名为：

```text
ai_pipeline/local_settings.py
```

把 `ASCII_MODEL_DIR` 改成实际模型目录，例如：

```python
from pathlib import Path
ASCII_MODEL_DIR = Path(r"D:\ai_models")
```

MediaPipe 的 Windows 底层库无法读取中文路径，所以模型目录必须是英文路径。

## 4. 你的服务端怎么调用

小程序传来 Base64 时：

```python
import base64
from ai_pipeline.infer import infer_image

def handle_image(image_base64: str) -> dict:
    image_bytes = base64.b64decode(image_base64)
    return infer_image(image_bytes)
```

注意：AI 模块内部不负责：

- WebSocket
- HTTP
- 端口监听
- 摄像头
- Base64 解码

这些由组员3的服务端负责。

## 5. 异常与回退

- 图片解码失败：返回中性值，note 提示重试
- 人脸和人体都未检测到：brightness=1.0，saturation=1.0
- MediaPipe 单路失败：继续根据原图和可用特征分析
- 模型输出格式错误：回退到中性值并记录日志
- 模型文件缺失或加载失败：当前实现返回安全中性值

## 6. 性能

当前 CPU 测试环境：

- 模型首次加载：约 10～11 秒
- 有人脸图片：约 30～90 秒
- 无人脸且无人体：约 0.1～2 秒

因此不能按 4～5 帧/秒逐帧调用。建议：

- 服务端抽帧
- 只在用户按快门或场景明显变化时调用
- 或换带 GPU 的电脑

## 7. 本地验证

```powershell
python run_infer.py path\to\test.jpg
```

或：

```powershell
python tests\test_contract.py
```

## 8. 不要修改的接口边界

- 不要向 AI 模块传 Base64
- 不要让 AI 模块启动服务或监听端口
- 不要增加 note、brightness、saturation 之外的正式业务字段
- 如果确实需要扩展字段，先和组员2、组员4确认协议
