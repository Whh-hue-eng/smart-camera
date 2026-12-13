"""目标检测：找出图里的「人」和常见杂物。

为什么需要它：
Qwen 只听得懂话，不知道图里有几个人；SAM2 要一个点才动。
所以先让 YOLO 扫一遍，把候选目标框出来，再交给 SAM2 精确分割。

这是「语言理解」和「视觉分割」之间的桥。
"""

import logging
import os
import threading
from pathlib import Path

import numpy as np

LOGGER = logging.getLogger(__name__)

_MODELS_DIR = Path(__file__).resolve().parent.parent / "models"
# 优先用中号（m）：小号（n）对书包、雨伞这类东西容易漏检或认错，
# 中号明显更准而速度几乎不变；没有中号文件时退回小号。
_DEFAULT_WEIGHTS = _MODELS_DIR / ("yolov8m.pt" if (_MODELS_DIR / "yolov8m.pt").exists() else "yolov8n.pt")
WEIGHTS = Path(os.getenv("YOLO_WEIGHTS", str(_DEFAULT_WEIGHTS)))

# YOLO 的 80 类里，我们关心的几个
CLASS_PERSON = 0
CLASS_INTERESTING = {
    0: "person", 39: "bottle", 41: "cup", 56: "chair",
    57: "couch", 58: "potted plant", 60: "dining table",
    62: "tv", 63: "laptop", 64: "mouse", 67: "cell phone",
    73: "book", 75: "vase", 76: "scissors", 77: "teddy bear",
}

_lock = threading.Lock()
_model = None
_load_error = None


def _load():
    global _model, _load_error
    if _model is not None:
        return
    if _load_error is not None:
        raise RuntimeError(_load_error)
    try:
        from ultralytics import YOLO
        # 权重不存在时 ultralytics 会自动下载（6MB）
        _model = YOLO(str(WEIGHTS) if WEIGHTS.exists() else "yolov8n.pt")
        LOGGER.info("YOLO 加载完成")
    except Exception as exc:
        _load_error = f"YOLO 加载失败：{type(exc).__name__}: {exc}"
        LOGGER.exception(_load_error)
        raise RuntimeError(_load_error) from exc


def detect(image_rgb: np.ndarray, conf: float = 0.35) -> list[dict]:
    """返回检测结果列表，按面积从大到小排序。

    每项：{"box": [x1,y1,x2,y2], "cls": 类名, "cls_id": 类别号,
           "conf": 置信度, "area_ratio": 占画面比例, "center": [cx,cy]}
    """
    with _lock:
        _load()
        results = _model(image_rgb, conf=conf, verbose=False)

    h, w = image_rgb.shape[:2]
    out = []
    for r in results:
        for b in r.boxes:
            cls_id = int(b.cls.item())
            x1, y1, x2, y2 = [float(v) for v in b.xyxy[0].tolist()]
            area = max(0.0, (x2 - x1)) * max(0.0, (y2 - y1))
            out.append({
                "box": [round(x1, 1), round(y1, 1), round(x2, 1), round(y2, 1)],
                "cls_id": cls_id,
                "cls": CLASS_INTERESTING.get(cls_id, str(_model.names.get(cls_id, cls_id))),
                "conf": round(float(b.conf.item()), 3),
                "area_ratio": round(area / (w * h), 4),
                "center": [round((x1 + x2) / 2 / w, 4), round((y1 + y2) / 2 / h, 4)],
            })

    out.sort(key=lambda d: d["area_ratio"], reverse=True)
    LOGGER.info("检测到 %d 个目标：%s", len(out), [d["cls"] for d in out])
    return out


def pick_background_persons(image_rgb: np.ndarray, conf: float = 0.35, dets=None):
    """挑出「背景里的人」。

    主体判定（两条加权）：
    - 面积最大
    - 越靠画面中心越可能是主体（自拍/半身像的主体通常在中间）

    返回 (要删的人, 保留的主体, 全部检测结果, 是否ambiguity)
    ambiguity=True 表示几个人大小太接近，系统不该替用户决定。

    为什么要有这个标志：两个人并排站着、大小差不多时，
    「谁是主体」是审美判断，不是几何判断——这时候该让用户选。
    """
    if dets is None:
        dets = detect(image_rgb, conf=conf)
    persons = [d for d in dets if d["cls_id"] == CLASS_PERSON]

    if not persons:
        return [], None, dets, False

    def score(d):
        cx, cy = d["center"]
        centrality = 1.0 - min(1.0, ((cx - 0.5) ** 2 + (cy - 0.5) ** 2) ** 0.5 / 0.707)
        return d["area_ratio"] * 2.0 + centrality

    persons.sort(key=score, reverse=True)
    main = persons[0]
    others = persons[1:]

    # 两个人（或更多人）面积接近时，不替用户做决定
    ambiguous = False
    if others:
        top_area = max(main["area_ratio"], 1e-6)
        for o in others:
            if o["area_ratio"] / top_area > 0.75:
                ambiguous = True
                break

    return others, main, dets, ambiguous


def info():
    return {
        "weights": str(WEIGHTS),
        "loaded": _model is not None,
        "load_error": _load_error,
    }


def pick_by_position(detections: list, position: str):
    """按用户说的方位挑目标。

    这是「用户让 P 哪就 P 哪」的落地：
    不猜谁是主体，只听用户说左/右/中/后。

    position: left / right / center / back / front
    """
    if not detections:
        return None

    pos = (position or "").lower()

    if pos in ("left", "左边", "左侧"):
        return min(detections, key=lambda d: d["center"][0])
    if pos in ("right", "右边", "右侧"):
        return max(detections, key=lambda d: d["center"][0])
    if pos in ("center", "中间", "中央"):
        return min(detections, key=lambda d: abs(d["center"][0] - 0.5))
    if pos in ("back", "后面", "远处", "背景"):
        # 画面里越小 = 越远
        return min(detections, key=lambda d: d["area_ratio"])
    if pos in ("front", "前面", "近处"):
        return max(detections, key=lambda d: d["area_ratio"])

    return None
