# AI 模块目录说明

## 版本

AestheticCamera AI Module v1.0

## 目录结构

```text
AestheticCamera_AI_Module_v1.0/
├── ai_pipeline/               AI 模块核心代码
├── models/                    模型说明和校验清单，不包含权重
├── samples/                   测试图片放置说明，不包含私人照片
├── tests/                     正式测试脚本和测试结果
├── run_infer.py               单张图片命令行入口
├── run_infer.bat              拖入图片运行的批处理入口
├── integration_example.py     组员3的 Base64 调用示例
├── download_models.py         模型下载脚本
├── requirements-ai.txt        Python 依赖
├── README_AI.md               使用说明
├── PERFORMANCE_REPORT.md      性能和样例测试报告
└── TEAMMATE3_HANDOFF.md       组员3联调说明
```

## ai_pipeline 核心文件

- `infer.py`：唯一主流程 `infer_image(image_bytes)`。
- `config.py`：模型路径、设备、输入尺寸和 token 配置。
- `image_utils.py`：JPEG 解码、缩放和颜色转换。
- `opencv_features.py`：亮度、饱和度、对比度、高光、暗部等客观指标。
- `mediapipe_features.py`：人脸和人体检测摘要。
- `prompt.py`：发送给 Qwen3-VL-2B 的最终 Prompt。
- `qwen_runtime.py`：Qwen3-VL-2B 的懒加载和推理。
- `output_parser.py`：JSON 解析、字段校验和范围限制。
- `guardrails.py`：明显偏暗、过曝、主体暗部等客观兜底。
- `local_settings.example.py`：模型路径配置模板。
- `__init__.py`：导出 `infer_image`。

## 公开接口

```python
from ai_pipeline.infer import infer_image

result = infer_image(jpeg_bytes)
```

输入是 JPEG 原始 `bytes`，不是 Base64，也不是图片路径。

输出只有：

```python
{
    "brightness": 1.0,
    "saturation": 1.0,
    "note": "保持当前画面"
}
```

## 不包含的内容

- `.venv-ai` 虚拟环境
- 4.2GB Qwen 模型权重
- MediaPipe 模型权重
- 私人测试照片
