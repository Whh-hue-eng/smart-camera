"""指令的数据结构。

模型的输出必须落在这几类里，其余一律视为 unknown。
前端拿到后按 type 分派，不认识就提示「没听懂」。
"""

from typing import Literal, Optional
from pydantic import BaseModel, Field

ParamTarget = Literal["brightness", "saturation", "temperature", "contrast"]
Direction = Literal["up", "down"]
Intensity = Literal["tiny", "normal", "clear", "lots"]
Preset = Literal[
    "natural", "clear", "rich", "soft", "monochrome",
    "highkey", "cinematic", "retro", "cool", "warm", "film",
]
# 六种编辑能力，本质都是「按提示重绘一块区域」：
#   remove  重绘成背景     replace 重绘成新东西
#   add     在空区域画东西  blur    不重绘，直接模糊
#   recolor 重绘成指定颜色  outpaint 向外扩展画布
EditOp = Literal["remove", "replace", "add", "blur", "recolor", "outpaint"]
# 不再限定枚举：语音里说的具体物体（bottle / cup / hanger …）要能原样透传给检测器。
# person / skin / background / auto 这几个词仍保留其语义，由下游分支识别。
EditTarget = str


class ParamCommand(BaseModel):
    """调参数：亮一点、太黄了、对比强一些"""
    type: Literal["param"] = "param"
    target: ParamTarget
    direction: Direction
    intensity: Intensity = "normal"


class StyleCommand(BaseModel):
    """选风格：来点高级感、像港片、黑白"""
    type: Literal["style"] = "style"
    preset: Preset


class EditCommand(BaseModel):
    """改画面：去掉、替换、添加、虚化、改色、扩图

    description 是用户想要的具体东西，由模型从原话里提取：
      「把垃圾桶换成花盆」→ op=replace, description="花盆"
      「桌上加一杯咖啡」  → op=add,     description="一杯咖啡"
    """
    type: Literal["edit"] = "edit"
    op: EditOp
    target: EditTarget = "auto"
    description: Optional[str] = Field(default=None, description="要去掉/换成/添加的具体内容，可空")
    position: Optional[str] = Field(default=None, description="back/left/right/front，可空")


class EnhanceCommand(BaseModel):
    """出片：放大、修脸

    scale 只在 upscale 时有意义。4 是 Real-ESRGAN 的原生倍率，
    超过 4 的部分是插值拉伸，细节不会再增加。
    """
    type: Literal["enhance"] = "enhance"
    op: Literal["upscale", "face"] = "upscale"
    scale: float = 4.0   # 只支持 2 和 4


class UndoCommand(BaseModel):
    type: Literal["undo"] = "undo"


class ResetCommand(BaseModel):
    type: Literal["reset"] = "reset"


class UnknownCommand(BaseModel):
    type: Literal["unknown"] = "unknown"
    reason: Optional[str] = None


# 程度词到实际步长的映射，放在这里是为了让参数集中管理
INTENSITY_STEP = {
    "brightness":  {"tiny": 0.15, "normal": 0.30, "clear": 0.45, "lots": 0.60},
    "saturation":  {"tiny": 0.15, "normal": 0.30, "clear": 0.45, "lots": 0.60},
    "temperature": {"tiny": 0.12, "normal": 0.25, "clear": 0.38, "lots": 0.50},
    "contrast":    {"tiny": 0.10, "normal": 0.20, "clear": 0.30, "lots": 0.40},
}

PARAM_RANGE = {
    "brightness":  (0.5, 2.0),
    "saturation":  (0.0, 2.0),
    "temperature": (-1.0, 1.0),
    "contrast":    (0.5, 1.8),
}
