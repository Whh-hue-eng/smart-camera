"""
v1 流程测试：场景门控、控制律、文案生成。

这三个模块是 v1 新增的核心逻辑，全部是纯函数，不需要模型和图片即可验证。
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ai_pipeline.config import TARGET_HIGHLIGHT_MAX
from ai_pipeline.controller import compose_note, compute_adjustment, finalize
from ai_pipeline.scene_gate import (
    GUIDE_BACKLIT,
    GUIDE_NO_FACE,
    GUIDE_SIDE_FACE,
    GUIDE_TOO_DARK,
    evaluate_gate,
)


def _mp(detected=True, frontal=0.95, area=0.10, available=True):
    if not detected:
        return {
            "available": available,
            "face": {"detected": False, "count": 0, "boxes": []},
            "pose": {"detected": False, "subjects": []},
        }
    return {
        "available": available,
        "face": {
            "detected": True,
            "count": 1,
            "primary_box": {
                "x": 0.3, "y": 0.2, "w": 0.3, "h": 0.3,
                "area_ratio": area, "frontal": frontal,
            },
            "boxes": [],
        },
        "pose": {"detected": True, "subjects": []},
    }


def test_gate():
    ok, note, reason = evaluate_gate(_mp(detected=False), {"brightness": 120})
    assert not ok and note == GUIDE_NO_FACE, (ok, note)

    ok, note, reason = evaluate_gate(
        _mp(frontal=0.3), {"brightness": 120, "face": {"brightness": 125}}
    )
    assert not ok and note == GUIDE_SIDE_FACE, (ok, note)

    ok, note, reason = evaluate_gate(
        _mp(), {"brightness": 40, "face": {"brightness": 35}}
    )
    assert not ok and note == GUIDE_TOO_DARK, (ok, note)

    ok, note, reason = evaluate_gate(
        _mp(), {"brightness": 180, "face": {"brightness": 40}}
    )
    assert not ok and note == GUIDE_BACKLIT, (ok, note)

    ok, note, reason = evaluate_gate(
        _mp(), {"brightness": 120, "face": {"brightness": 125}}
    )
    assert ok and note is None, (ok, note)
    print("gate tests passed")


def test_controller():
    # 落在目标区间内 → 不动（饱和度用标定后的区间 0.304~0.47）
    adj, _ = compute_adjustment(
        {"face": {"brightness": 125, "saturation": 0.38}, "brightness": 125}
    )
    assert adj["brightness"] == 1.0 and adj["saturation"] == 1.0, adj

    # 主体偏暗 → 提亮
    adj, _ = compute_adjustment(
        {"face": {"brightness": 60, "saturation": 0.38}, "brightness": 70, "highlight_ratio": 0.0}
    )
    assert adj["brightness"] > 1.1, adj

    # 过曝 → 压暗
    adj, _ = compute_adjustment(
        {"face": {"brightness": 200, "saturation": 0.38}, "brightness": 200}
    )
    assert adj["brightness"] < 0.9, adj

    # 饱和度偏低 → 提饱和
    adj, _ = compute_adjustment(
        {"face": {"brightness": 125, "saturation": 0.20}, "brightness": 125}
    )
    assert adj["saturation"] > 1.05, adj

    # 高光严重溢出时不允许提亮（阈值取自配置，避免随标定漂移）
    adj, _ = compute_adjustment(
        {"face": {"brightness": 60, "saturation": 0.38}, "brightness": 60,
         "highlight_ratio": TARGET_HIGHLIGHT_MAX * 2.5}
    )
    assert adj["brightness"] == 1.0, adj

    # 高光略有溢出时压制提亮幅度
    adj, _ = compute_adjustment(
        {"face": {"brightness": 60, "saturation": 0.38}, "brightness": 60,
         "highlight_ratio": TARGET_HIGHLIGHT_MAX * 1.2}
    )
    assert 1.0 <= adj["brightness"] < 1.35, adj
    print("controller tests passed")


def test_note():
    bright = {"brightness": 1.2, "saturation": 1.0}
    normal_box = {"center_x": 0.5, "y": 0.15, "area_ratio": 0.12}

    # 构图正常时，采用模型观察到的背景问题
    assert compose_note("背景有大量抢眼的地铁标识", "", bright, normal_box) == "背景较乱，换个角度拍"
    # 没有构图问题也没有背景问题，就说明本次做了什么调整
    assert compose_note("", "适合拍摄", bright, normal_box) == "已适当提亮画面"
    # 什么都没发生时给中性文案
    assert compose_note("", "适合拍摄", {"brightness": 1.0, "saturation": 1.0}, normal_box) == "构图协调，保持即可"
    # 具体的模型建议在没命中规则时应当被采用
    assert compose_note("", "往窗边移一步光更匀", {"brightness": 1.0, "saturation": 1.0}, normal_box) == "往窗边移一步光更匀"

    # 几何问题优先，且由实测坐标判断
    assert compose_note("", "", bright, {"center_x": 0.05, "y": 0.15, "area_ratio": 0.12}) == "人物太靠左，请居中一些"
    assert compose_note("", "", bright, {"center_x": 0.95, "y": 0.15, "area_ratio": 0.12}) == "人物太靠右，请居中一些"
    assert compose_note("", "", bright, {"center_x": 0.5, "y": 0.01, "area_ratio": 0.12}) == "头顶被裁切，请拉远一点"
    assert compose_note("", "", bright, {"center_x": 0.5, "y": 0.3, "area_ratio": 0.04}) == "面部偏小，请靠近些"
    # 轻微偏移不提示
    assert compose_note("", "", bright, {"center_x": 0.62, "y": 0.16, "area_ratio": 0.12}) == "已适当提亮画面"

    result = finalize(1.0, 1.0, "这是一句非常非常长的建议超过了二十个字符的限制应该被截断")
    assert len(result["note"]) <= 20, result
    print("note tests passed")


if __name__ == "__main__":
    test_gate()
    test_controller()
    test_note()
    print("v1 pipeline tests passed")
