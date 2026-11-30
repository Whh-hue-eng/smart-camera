import cv2
import numpy as np


def _ratio(mask):
    return float(np.mean(mask)) if mask.size else 0.0


def _box_pixels(box, width, height):
    if isinstance(box, dict):
        x, y, w, h = box["x"], box["y"], box["w"], box["h"]
    else:
        x, y, w, h = box
    x1 = int(max(0, min(width - 1, round(x * width))))
    y1 = int(max(0, min(height - 1, round(y * height))))
    x2 = int(max(x1 + 1, min(width, round((x + w) * width))))
    y2 = int(max(y1 + 1, min(height, round((y + h) * height))))
    return x1, y1, x2, y2


def region_stats(image_bgr, box):
    if not box:
        return None
    height, width = image_bgr.shape[:2]
    x1, y1, x2, y2 = _box_pixels(box, width, height)
    region = image_bgr[y1:y2, x1:x2]
    if region.size == 0:
        return None
    return _stats_from_bgr(region)


def _stats_from_bgr(image_bgr):
    lab = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2LAB)
    hsv = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2HSV)
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
    l_channel = lab[:, :, 0].astype(np.float32) * (100.0 / 255.0)
    saturation = hsv[:, :, 1].astype(np.float32) / 255.0
    value = hsv[:, :, 2]
    return {
        "brightness": round(float(np.mean(gray)), 2),
        "l_mean": round(float(np.mean(l_channel)), 2),
        "saturation": round(float(np.mean(saturation)), 4),
        "contrast": round(float(np.std(gray)), 2),
        "highlight_ratio": round(_ratio(value >= 245), 4),
        "shadow_ratio": round(_ratio(value <= 20), 4),
    }


def extract_opencv_features(image_bgr):
    height, width = image_bgr.shape[:2]
    lab = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2LAB)
    hsv = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2HSV)
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
    l_channel = lab[:, :, 0].astype(np.float32) * (100.0 / 255.0)
    saturation = hsv[:, :, 1].astype(np.float32) / 255.0
    value = hsv[:, :, 2]

    edge = cv2.Canny(gray, 50, 150)
    features = {
        "width": int(width),
        "height": int(height),
        "brightness": round(float(np.mean(gray)), 2),
        "l_mean": round(float(np.mean(l_channel)), 2),
        "saturation": round(float(np.mean(saturation)), 4),
        "contrast": round(float(np.std(gray)), 2),
        "highlight_ratio": round(_ratio(value >= 245), 4),
        "shadow_ratio": round(_ratio(value <= 20), 4),
        "edge_density": round(float(np.mean(edge > 0)), 4),
    }
    return features

