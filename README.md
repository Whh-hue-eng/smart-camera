# 智慧相机 · 语音驱动实时修图

手机浏览器打开，说一句话就能调参数、换滤镜、删物体、虚化背景、超分修脸。

---

## 目录结构

```
D:\camera\
│
├── ai_v2/                        后端主程序（当前版本）
│   ├── server.py                 FastAPI 入口，所有接口
│   ├── runtime.py                整个系统的大管家
│   ├── intent.py / prompt.py     语音指令解析（Qwen）
│   ├── detect.py                 YOLO 检测
│   ├── grounding.py              GroundingDINO 检测
│   ├── segment.py                SAM2 分割
│   ├── inpaint.py                LaMa / SDXL 填补
│   ├── enhance.py                Real-ESRGAN / GFPGAN 出片
│   ├── asr.py                    Whisper 语音识别（后端兜底）
│   └── enable_*.py               三类特效（胶片 / 美颜 / 光学）
│
├── smart camera/                 前端（纯静态）
│   ├── index.html
│   ├── app.js                    全部交互逻辑
│   ├── style.css
│   └── demo.jpg
│
├── scripts/                      运维脚本
│   ├── service.sh                服务管理（start/stop/restart/status/check/log）
│   ├── download_models.sh        下载模型
│   ├── download_all.sh           全量下载
│   ├── test_gen.py               测试局部生成
│   └── test_enhance.py           测试超分和修脸
│
├── docs/                         所有文档
│   ├── 技术报告_答辩版.md        主报告（含已知缺陷）
│   ├── 前端交接说明.md           前端元素 id 与接口对应
│   ├── 项目目录说明.md           目录职责
│   ├── 六个模型对比.md
│   ├── 技术方案/
│   ├── reports/                  历史报告源文件（原 output/）
│   └── archive/                  过期文档
│
├── memory/                       工作日志（按日期）
│   ├── 2026-11-23.md
│   ├── ...
│   └── 2026-12-03.md
│
├── models/                       模型权重（本地为空，服务器上才下载）
│
├── assets/archive/_demo/         演示用图片素材
│
├── tools/BigCreate/              本地开发工具（截图、验证脚本）
│
└── AestheticCamera_AI_Module_v1.0/   上一代实现（仅作参考，有代码引用，不要删）
```

---

## 快速开始

### 服务器上

```bash
cd /root/autodl-tmp/smart-camera
bash scripts/service.sh start      # 启动（等 30~40 秒）
bash scripts/service.sh status     # 看状态
bash scripts/service.sh check      # 完整体检
```

### 本地开发

```bash
# 前端预览（不依赖后端）
python -m http.server 8081 --directory "smart camera"
```

打开 `http://127.0.0.1:8081`，手机和电脑同网段的话用电脑 IP 访问。

---

## 技术栈

| 环节 | 模型 | 显存 |
|---|---|---|
| 语音转文字 | 浏览器 Web Speech API / Whisper-medium | 1.5G |
| 指令理解 | Qwen2.5-3B-Instruct | 6.2G |
| 物体检测 | YOLOv8n / GroundingDINO-tiny | 0.7G |
| 精确分割 | SAM2-hiera-large | 1.7G |
| 背景填补 | LaMa（小面积）/ SDXL Inpainting（大面积） | 0.3G / 7G |
| 超分 | Real-ESRGAN x4plus | 0.1G |
| 人脸修复 | GFPGAN v1.4 | 0.3G |

**总显存约 13G**（RTX 4090 / 4090D 24G 够用）

---

## 已知限制

| 功能 | 状态 |
|---|---|
| 调参数 / 滤镜 | 可用，纯前端计算 |
| 点选删物 | 可用 |
| 圈选删物 | 可用（松手后需点「应用」） |
| 语音删物 | 可用，2~6 秒 |
| 背景虚化 | 可用，成功率最高 |
| 超分 | 可用，远距离图效果明显，清晰图看不出 |
| 修脸 | 可用，会顺带美化 |
| **生成（加物体）** | **不可用**，SDXL Inpainting 1.0 画不出有结构的东西 |

详细分析见 `docs/技术报告_答辩版.md` 第十一章。

---

## 部署环境

- **AutoDL** · RTX 4090 24G
- 端口 6006，通过 AutoDL 的 HTTPS 端口映射对外
- 数据盘 `/root/autodl-tmp`，**不做镜像，重置会丢**
- 恢复流程见 `docs/服务器恢复步骤.md`
