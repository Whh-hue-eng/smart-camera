# ai_v2 · 指令解析后端

把用户说的一句话，转成前端能执行的结构化指令。

## 和 v1 的区别

| | v1 | v2 |
|---|---|---|
| 模型看什么 | 画面（多模态） | **只听文字** |
| 输出什么 | 场景标签 | **结构化指令 JSON** |
| 谁决定好不好看 | 系统 | **用户** |

## 目录

```
ai_v2/
├── schema.py       指令数据结构（pydantic）+ 程度词步长表
├── prompt.py       解析 prompt（12 个示例，含反向语义规则）
├── runtime.py      模型加载（Qwen2.5-3B，纯文本）
├── intent.py       解析 + 校验 + 三层兜底
├── server.py       FastAPI 服务
├── run_server.sh   一键启动
└── test_intent.py  不开服务的自测
```

## 怎么跑（服务器上）

**前提**：模型已下载到 `models/Qwen2.5-3B-Instruct`

```bash
cd /root/autodl-tmp/smart-camera
bash ai_v2/run_server.sh 8000
```

**看到这些说明成功了**：

```
模型目录：/root/autodl-tmp/smart-camera/models/Qwen2.5-3B-Instruct
服务端口：8000
INFO:     Uvicorn running on http://0.0.0.0:8000
开始预热模型…
模型加载完成，耗时 12.3 秒
```

## 怎么测

**另开一个终端**（原来的在跑服务，不能动）：

```bash
curl -s -X POST http://127.0.0.1:8000/interpret \
  -H "Content-Type: application/json" \
  -d '{"text":"亮一点"}'
```

**期望**：

```json
{"ok":true,"command":{"type":"param","target":"brightness","direction":"up","intensity":"normal","delta":0.3,"range":[0.5,2.0]},"elapsed_ms":420}
```

**批量测 15 句**：

```bash
python -m ai_v2.test_intent
```

## 接口说明

### POST /interpret

请求：`{"text": "用户说的话"}`

响应：

| 字段 | 说明 |
|---|---|
| `ok` | 是否识别成功（unknown 时为 false） |
| `command.type` | `param` / `style` / `edit` / `undo` / `reset` / `unknown` |
| `command.delta` | 仅 param 有：实际步长，如 0.3 或 -0.25 |
| `command.range` | 仅 param 有：该参数的合法区间 |
| `elapsed_ms` | 耗时 |

### GET /health

```json
{"status":"ok","runtime":{"loaded":true,"cuda":true,"vram_allocated_gb":6.2}}
```

## 显存

Qwen2.5-3B float16 加载约 **6 GB**。后续接 Flux（12GB）时合计 18GB，24GB 卡够用。
