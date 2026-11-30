# 交付清单

## 发送给组员的内容

1. `AestheticCamera_AI_Module_v1.0.zip`
   - 代码
   - 测试脚本
   - 使用说明
   - 性能报告
   - 组员3联调说明

2. 模型文件
   - `Qwen3-VL-2B-Instruct`，约 4.2GB
   - `face_landmarker.task`
   - `pose_landmarker_lite.task`
   - 可以通过 `download_models.py` 下载，或单独复制模型目录

3. `GPU_MIGRATION_GUIDE.md`
   - 给下一个接手 GPU 版本的 AI/开发者

## 不要发送的内容

- `.venv-ai`
- `tests/samples` 中的私人照片
- 这台电脑上的绝对路径配置 `local_settings.py`
- 临时调试脚本和缓存文件

## 接收方第一步

```powershell
python -m venv .venv-ai
.\.venv-ai\Scripts\activate
pip install -r requirements-ai.txt
python download_models.py
```

然后复制 `ai_pipeline/local_settings.example.py` 为 `local_settings.py`，填写模型路径。
