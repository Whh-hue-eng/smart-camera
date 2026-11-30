# 智慧相机 AI 模块

## 职责

只提供：

```python
from ai_pipeline.infer import infer_image
result = infer_image(jpeg_bytes)
```

输入是 JPEG 原始字节，不是 Base64。输出只包含：

```python
{
    "brightness": 1.0,
    "saturation": 1.0,
    "note": "保持当前画面"
}
```

不启动 HTTP/WebSocket 服务，不监听端口，不读取摄像头。

## 环境

当前交付为 **GPU 版本**，运行在独立环境 `D:\AI_Projects\cam-ai-gpu`：

- Python 3.10.22
- PyTorch 2.14.1+cu132（原生支持 RTX 50 系 sm_120）
- Transformers 5.20.2
- MediaPipe 1.2.3
- OpenCV 5.1.0
- Qwen3-VL-2B-Instruct（bfloat16）

激活环境：

```powershell
conda activate cam-ai-gpu
```

激活时会自动把 pip / modelscope 缓存指向 `D:\camera\.cache`，不会占用 C 盘。

## 模型目录

```text
models/
├── face_landmarker.task
├── pose_landmarker_lite.task
└── Qwen3-VL-2B-Instruct/
```

## 测试

```powershell
conda activate cam-ai-gpu
cd D:\camera\AestheticCamera_AI_Module_v1.0

python tests\test_contract.py
python tests\test_v1_pipeline.py
python tests\test_guardrails.py
python tests\test_body_guardrail.py
python tests\warm_benchmark.py samples\顺光.jpg --runs 5
```

## v1 支持范围（重要）

v1 只覆盖**正面人像 + 光线充足**。其他情况不输出调整参数，只返回一句引导语：

| 情况 | 返回 |
|---|---|
| 没检测到人脸 | 请正对镜头，让脸部完整入镜 |
| 人脸占画面 < 3% | 请靠近一些，让面部更突出 |
| 正面程度 < 0.55 | 请正对镜头，避免侧脸 |
| 人脸亮度 < 60 | 光线不足，请面向光源 |
| 逆光（背景明显亮于人脸） | 背光了，请转身面向光源 |
| 人脸亮度 > 200 | 脸部过曝，请避开强光直射 |

被门控挡掉的图**不会调用模型**，耗时约 35 ms。

## 当前实现

```
JPEG
 → MediaPipe 定位 + 场景门控（不在范围内直接返回引导语）
 → OpenCV 在人脸框内测亮度/饱和度/高光/暗部
 → Qwen3-VL 判断场景类型 + 描述看到的事实（不输出数字）
 → 控制律：目标值 ÷ 当前值 → 调整系数
 → 组装 note → 输出三字段
```

**分工原则**：数字由确定性代码算，语言由模型写。实测 2B 模型能准确描述画面（"背景有大量抢眼的地铁站标识"），但给不出可靠的建议和数值，所以：

- `scene` 由模型判断，用来选择目标区间
- `fact` 由模型描述，代码据此生成可执行建议
- `brightness` / `saturation` 完全由控制律计算，模型不参与

## 调用方式（重要）

模型加载需要 3~4 秒，这是**进程级一次性开销**，所以调用方必须常驻进程，不能每帧起进程：

```python
from ai_pipeline.infer import infer_image, warmup

warmup()          # 启动时调一次：加载模型 + 预热，把一次性开销提前付掉
result = infer_image(jpeg_bytes)   # 之后每帧约 1.1 秒
```

`warmup()` 返回 `True/False`，失败不影响后续调用（`infer_image` 仍会自行尝试加载并安全回退）。
`infer_image` 的签名和返回字段完全没变。

## 实测结果（RTX 5060 Laptop 8GB）

v1 新流程在 7 张真实样例上：

| 结果 | 耗时 | 说明 |
|---|---:|---|
| 通过门控（进入分析） | 1154 ~ 1226 ms | 2 张正面人像 |
| 被门控挡回（不调模型） | 34 ~ 45 ms | 5 张剪影/背影/侧脸 |

- 模型加载：2.9 ~ 4.1 秒（进程级一次性）
- 显存峰值：约 4.1 GB / 7.96 GB
- 预处理（OpenCV + MediaPipe）：约 20 ms

对比 CPU 版本的 31~90 秒/帧，提速两个数量级。

## 配置项

默认值已按 GPU 配置写在 `ai_pipeline/local_settings.py`，也可用环境变量覆盖（环境变量优先级最高）：

| 配置 | 默认 | 说明 |
|---|---|---|
| `AI_MODEL_DEVICE` | `auto` | auto 表示有 CUDA 就用，没有自动退回 CPU |
| `AI_MODEL_TORCH_DTYPE` | `bfloat16` | CPU 环境应改为 `float32` |
| `AI_MODEL_MAX_SIDE` | `384` | 送入模型的图片长边 |
| `AI_MODEL_MAX_NEW_TOKENS` | `80` | 单帧最大生成 token |
| `AI_MODEL_OOM_FALLBACK_SIDE` | `256` | 显存不足时自动降到的边长 |

v1 的目标区间与控制幅度写在 `ai_pipeline/config.py` 的「v1 场景限定」区块，
包括 `TARGET_FACE_BRIGHTNESS`、`TARGET_SATURATION`、`SCENE_TARGETS` 等，
标定新数据时只需要改这一处。

## 目标区间标定

`TARGET_*` 不是拍脑袋定的经验值，而是用一批"你们认可的好照片"统计出来的。

标定方法：对每张好照片跑场景门控，通过的照片统计人脸区域的亮度与饱和度分布，
取**中位数作为目标值**、**P5–P95 作为容差带**（即 90% 的参考照片落在带内，不需要调整）。

当前标定结果（23 张照片，通过门控 19 张）：

| 指标 | 目标（中位） | 容差带（P5–P95） |
|---|---:|---:|
| 人脸平均亮度 | 120.9 | 90.6 ~ 151.2 |
| 饱和度 | 0.395 | 0.291 ~ 0.507 |
| 高光溢出上限 | — | 5.5% |

**换一批照片重新标定**：

```powershell
python tools\calibrate_targets.py "D:\path\to\好照片文件夹"
```

脚本只读图片、不改配置，会打印建议值并写入 `tests/calibration.json`。
确认无误后手工更新 `ai_pipeline/config.py` 的 `TARGET_*` 区块。

> 注意：标定结果的"风格"由照片决定。如果参考集全是明亮户外人像，系统就会偏向明亮风格；
> 要通用标准，参考集里必须有户外、室内、顺光、阴天各种情况。

## 兜底规则

v1 由 `controller.py` 负责，不再依赖模型给数值：

- 人脸亮度落在 112~150 区间内不做调整，避免无意义微调
- 低于区间：`目标值 ÷ 当前值` 提亮，上限 1.35
- 高于区间：同上，下限 0.85
- 高光占比超 4% 时压制提亮幅度；超 8% 直接不提亮
- 饱和度同理，目标区间 0.22~0.38

`guardrails.py` 保留为 v0 的规则实现与回归测试对象，v1 主链路不再调用。

人物判定补充：

- 人脸或人体任一检测到就继续分析
- 人脸和人体都未检测到时才返回中性结果
- 人体主体区域过暗也会触发亮度兜底
