"""把一句话变成结构化指令。

三层兜底：
1. 模型输出里抽 JSON（可能带 markdown 包裹或前后废话）
2. 用 pydantic 校验字段（类型、取值范围）
3. 任何一步失败都返回 unknown，绝不抛异常给调用方
"""

import json
import logging
import re
from typing import Any, Dict

from pydantic import ValidationError

from . import lexicon, prompt, runtime
from .schema import (
    EditCommand,
    EnhanceCommand,
    ParamCommand,
    ResetCommand,
    StyleCommand,
    UndoCommand,
    UnknownCommand,
)

LOGGER = logging.getLogger(__name__)

_VALID_PRESETS = {
    "natural", "clear", "rich", "soft", "monochrome",
    "highkey", "cinematic", "retro", "cool", "warm", "film",
}


def _extract_json(text: str) -> str | None:
    """从模型输出里抠出 JSON 片段。

    小模型常见的三种毛病：
    - 包了 ```json ``` 代码块
    - 前面写一句「好的，解析如下：」
    - 后面跟一段解释
    统一用「第一个 { 到最后一个 }」截取，再用 json.loads 验证。
    """
    if not text:
        return None
    # 去掉代码块围栏
    cleaned = re.sub(r"```(?:json)?", "", text).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    return cleaned[start : end + 1]


def _to_command(data: Dict[str, Any]):
    """把字典转成具体的指令对象，字段不合法就降级为 unknown。"""
    kind = data.get("type")
    try:
        if kind == "param":
            return ParamCommand(**data)
        if kind == "style":
            if data.get("preset") not in _VALID_PRESETS:
                return UnknownCommand(reason=f"未知风格 {data.get('preset')}")
            return StyleCommand(**data)
        if kind == "edit":
            return EditCommand(**data)
        if kind == "enhance":
            op = data.get("op") or "upscale"
            if op not in ("upscale", "face"):
                return UnknownCommand(reason=f"未知出片类型 {op}")
            try:
                scale = float(data.get("scale") or 4.0)
            except (TypeError, ValueError):
                scale = 4.0
            scale = 4.0 if scale >= 3 else 2.0
            return EnhanceCommand(op=op, scale=scale)
        if kind == "undo":
            return UndoCommand()
        if kind == "reset":
            return ResetCommand()
        return UnknownCommand(reason=f"未知类型 {kind}")
    except ValidationError as exc:
        LOGGER.warning("字段校验失败：%s | 原始：%s", exc, data)
        return UnknownCommand(reason="字段不合法")


def _fill_edit_target(cmd, text: str):
    """编辑类指令的目标是泛称或为空时，用原话里提到的东西补上。

    例：用户说「帮我把衣架 P 掉」，模型却把目标写成了 object，
    这里直接从原话里取到「衣架」→ hanger，交给检测模型去找。
    加东西（add）的目标表示的是位置，不在这里处理。
    模型已经给出具体东西时，以模型为准。
    """
    if not isinstance(cmd, EditCommand) or cmd.op == "add":
        return cmd
    # 目标是泛称、为空，或者被写成中英混排（如「rain伞」）时，都从原话里取
    if not (lexicon.is_generic(cmd.target) or lexicon.has_cjk(cmd.target)):
        return cmd
    found = lexicon.find_in_text(text)
    if not found:
        return cmd
    LOGGER.info("模型给出的目标是泛称或为空，改用原话里的东西：%s", found)
    return EditCommand(op=cmd.op, target=found, description=cmd.description, position=cmd.position)


def _rule_based_edit(text: str):
    """模型没听懂时的中文规则兜底。

    实测 Qwen2.5-3B 对生成类说法很不稳定：「在白墙上画一幅画」能懂，
    「在墙上画一幅画」「帮我在墙上挂一幅画」「画一只猫」就返回未知类型。
    这类句式非常固定，用规则认一次比反复调提示词更可靠。
    """
    t = re.sub(r"\s+", "", text or "")
    t = re.sub(r"^(请|帮我|麻烦|给我|我想|我要|能不能|可以|我想让你)", "", t)
    if not t:
        return None

    # 把 X 换成 / 变成 Y：换成具体东西是 replace，变成某种颜色是 recolor
    m = re.search(r"(?:把|将)(?P<src>.+?)(?:换成|替换成|变成|改成|变为)(?P<dst>.+)$", t)
    if m:
        dst = m.group("dst").strip("。！!，,")
        # 「把照片改成黑白 / 日系」是换滤镜，不是生成，交给前端的滤镜规则
        if re.search(r"黑白|单色|日系|复古|胶片|电影|清透|冷白|港风|高级感|暖", dst):
            return None
        target = lexicon.find_in_text(m.group("src")) or "object"
        op = "recolor" if re.search(r"(色|颜色)$", dst) else "replace"
        return EditCommand(op=op, target=target, description=dst)

    # 加 / 画 / 挂 / 放 一个东西：动词 + 量词 + 名词
    # 先排除参数类说法，避免「加点亮度」「加一点暖色」被当成加东西
    if re.search(r"亮度|饱和|对比|色温|色彩|暖|冷|亮|暗|滤镜|清晰|分辨率|超分|修脸|曝光", t):
        return None
    m = re.search(
        r"(?:加|添加|画|挂|放|摆|种|装|贴)(?:上|出)?[一俩]?[个幅只杯副张块朵盆座台条把颗]?\s*([一-龥A-Za-z0-9]{1,12})",
        t,
    )
    if m:
        desc = m.group(1).strip("。！!，,")
        if desc and desc not in ("上", "一下", "点"):
            return EditCommand(op="add", target="object", description=desc)
    return None


def _fallback(text: str, reason: str):
    """模型没给出可用结果时，先走中文规则，规则也不认才报 unknown。"""
    cmd = _rule_based_edit(text)
    if cmd is not None:
        cmd = _fill_edit_target(cmd, text)
        LOGGER.info("模型未理解，中文规则命中 | %s", cmd.model_dump())
        return cmd
    return UnknownCommand(reason=reason)


def interpret(text: str):
    """主入口：一句话 → 指令对象。

    参数
    ----
    text : 用户说的话，中文口语

    返回
    ----
    ParamCommand / StyleCommand / EditCommand / UndoCommand / ResetCommand / UnknownCommand
    """
    text = (text or "").strip()
    if not text:
        return UnknownCommand(reason="空输入")

    messages = prompt.build_messages(text)
    try:
        raw = runtime.generate(messages)
    except Exception as exc:
        LOGGER.exception("模型推理失败")
        return UnknownCommand(reason=f"推理失败：{type(exc).__name__}")

    LOGGER.info("指令解析 | 输入=%r | 原始输出=%r", text, raw)

    js = _extract_json(raw)
    if js is None:
        return _fallback(text, "输出里没有 JSON")

    try:
        data = json.loads(js)
    except json.JSONDecodeError:
        LOGGER.warning("JSON 解析失败：%r", js)
        return _fallback(text, "JSON 格式错误")

    if not isinstance(data, dict):
        return _fallback(text, "输出不是对象")

    cmd = _to_command(data)
    if isinstance(cmd, UnknownCommand):
        return _fallback(text, cmd.reason)
    cmd = _fill_edit_target(cmd, text)
    LOGGER.info("指令结果 | %s", cmd.model_dump())
    return cmd


def to_frontend(cmd) -> Dict[str, Any]:
    """转成前端好用的格式，顺带把程度词换成实际步长。

    前端不需要知道 tiny/normal 是什么意思，直接给数值。
    """
    from .schema import INTENSITY_STEP, PARAM_RANGE

    data = cmd.model_dump()

    if data.get("type") == "param":
        step = INTENSITY_STEP[data["target"]][data["intensity"]]
        sign = 1 if data["direction"] == "up" else -1
        low, high = PARAM_RANGE[data["target"]]
        data["delta"] = round(sign * step, 3)
        data["range"] = [low, high]

    return data
