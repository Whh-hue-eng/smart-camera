NEUTRAL_NOTES = {
    "当前构图较为协调",
    "保持当前画面",
    "画面整体协调",
}


def apply_guardrails(result, opencv_features):
    brightness = float(result["brightness"])
    saturation = float(result["saturation"])
    note = str(result["note"])

    mean = float(opencv_features.get("brightness", 128.0))
    shadow_ratio = float(opencv_features.get("shadow_ratio", 0.0))
    highlight_ratio = float(opencv_features.get("highlight_ratio", 0.0))
    saturation_mean = float(opencv_features.get("saturation", 0.42))

    corrected = False
    if mean < 65.0 and shadow_ratio > 0.20:
        target = min(1.30, max(1.08, 1.0 + (65.0 - mean) / 100.0))
        if brightness < target:
            brightness = target
            corrected = True
        if note in NEUTRAL_NOTES:
            note = "画面偏暗，适当提亮"
    elif mean > 190.0 and highlight_ratio > 0.08:
        target = max(0.85, min(0.92, 1.0 - (mean - 190.0) / 100.0))
        if brightness > target:
            brightness = target
            corrected = True
        if note in NEUTRAL_NOTES:
            note = "画面偏亮，适当降低亮度"

    body = opencv_features.get("body") or {}
    body_brightness = body.get("brightness")
    body_shadow_ratio = float(body.get("shadow_ratio", 0.0))
    if body_brightness is not None and body_brightness < 65.0 and body_shadow_ratio > 0.20:
        target = min(1.30, max(1.12, 1.0 + (65.0 - body_brightness) / 70.0))
        if brightness < target:
            brightness = target
            corrected = True
        if note in NEUTRAL_NOTES:
            note = "主体偏暗，适当提亮"

    if saturation_mean < 0.10 and saturation >= 0.98:
        saturation = 1.03
        if note in NEUTRAL_NOTES:
            note = "色彩偏淡，适当增加饱和度"
        corrected = True

    return {
        "brightness": float(round(max(0.5, min(2.0, brightness)), 3)),
        "saturation": float(round(max(0.0, min(2.0, saturation)), 3)),
        "note": note[:20],
    }, corrected

