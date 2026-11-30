import threading

from .config import FACE_MODEL_PATH, POSE_MODEL_PATH
from .image_utils import bgr_to_rgb, resize_long_side

try:
    import mediapipe as mp
except ImportError:
    mp = None

_LOCK = threading.Lock()
_FACE_LANDMARKER = None
_POSE_LANDMARKER = None
_INIT_ERROR = None


def _new_face_landmarker():
    options = mp.tasks.vision.FaceLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(FACE_MODEL_PATH)),
        running_mode=mp.tasks.vision.RunningMode.IMAGE,
        num_faces=3,
        min_face_detection_confidence=0.45,
        min_face_presence_confidence=0.45,
        min_tracking_confidence=0.45,
        output_face_blendshapes=False,
        output_facial_transformation_matrixes=False,
    )
    return mp.tasks.vision.FaceLandmarker.create_from_options(options)


def _new_pose_landmarker():
    options = mp.tasks.vision.PoseLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(POSE_MODEL_PATH)),
        running_mode=mp.tasks.vision.RunningMode.IMAGE,
        num_poses=2,
        min_pose_detection_confidence=0.45,
        min_pose_presence_confidence=0.45,
        min_tracking_confidence=0.45,
        output_segmentation_masks=False,
    )
    return mp.tasks.vision.PoseLandmarker.create_from_options(options)


def _ensure_models():
    global _FACE_LANDMARKER, _POSE_LANDMARKER, _INIT_ERROR
    if _INIT_ERROR is not None:
        return False
    if mp is None:
        _INIT_ERROR = "mediapipe 未安装"
        return False
    with _LOCK:
        if _FACE_LANDMARKER is not None and _POSE_LANDMARKER is not None:
            return True
        try:
            if not FACE_MODEL_PATH.exists():
                raise FileNotFoundError(f"缺少人脸模型：{FACE_MODEL_PATH}")
            if not POSE_MODEL_PATH.exists():
                raise FileNotFoundError(f"缺少人体模型：{POSE_MODEL_PATH}")
            _FACE_LANDMARKER = _new_face_landmarker()
            _POSE_LANDMARKER = _new_pose_landmarker()
            return True
        except Exception as exc:
            _INIT_ERROR = str(exc)
            return False


_NOSE_TIP = 1
_LEFT_CHEEK = 234
_RIGHT_CHEEK = 454


def _frontal_score(landmarks):
    """
    估计"正面程度"：鼻尖相对两颊中点的水平偏移越小，越接近正脸。

    返回 0.0~1.0，1.0 表示完全正对镜头。偏移超过脸宽的 25% 视为侧脸。
    """
    if len(landmarks) <= max(_NOSE_TIP, _LEFT_CHEEK, _RIGHT_CHEEK):
        return None
    nose = landmarks[_NOSE_TIP]
    left = landmarks[_LEFT_CHEEK]
    right = landmarks[_RIGHT_CHEEK]
    width = abs(float(right.x) - float(left.x))
    if width < 1e-6:
        return None
    center = (float(left.x) + float(right.x)) / 2.0
    offset = abs(float(nose.x) - center) / width
    return round(max(0.0, min(1.0, 1.0 - offset / 0.25)), 3)


def _face_box(landmarks):
    xs = [float(p.x) for p in landmarks]
    ys = [float(p.y) for p in landmarks]
    x1, x2 = max(0.0, min(xs)), min(1.0, max(xs))
    y1, y2 = max(0.0, min(ys)), min(1.0, max(ys))
    w, h = max(0.0, x2 - x1), max(0.0, y2 - y1)
    return {
        "x": round(x1, 4),
        "y": round(y1, 4),
        "w": round(w, 4),
        "h": round(h, 4),
        "center_x": round(x1 + w / 2, 4),
        "center_y": round(y1 + h / 2, 4),
        "area_ratio": round(w * h, 4),
        "frontal": _frontal_score(landmarks),
    }


def _pose_summary(landmarks):
    visible = [
        p for p in landmarks
        if float(getattr(p, "visibility", 1.0) or 0.0) >= 0.30
        and float(getattr(p, "presence", 1.0) or 0.0) >= 0.30
    ]
    if len(visible) < 5:
        return None
    xs = [float(p.x) for p in visible]
    ys = [float(p.y) for p in visible]
    x1, x2 = max(0.0, min(xs)), min(1.0, max(xs))
    y1, y2 = max(0.0, min(ys)), min(1.0, max(ys))
    return {
        "visible_keypoints": int(len(visible)),
        "box": {
            "x": round(x1, 4),
            "y": round(y1, 4),
            "w": round(max(0.0, x2 - x1), 4),
            "h": round(max(0.0, y2 - y1), 4),
        },
        "truncated": {
            "top": y1 <= 0.02,
            "bottom": y2 >= 0.98,
            "left": x1 <= 0.02,
            "right": x2 >= 0.98,
        },
    }


def extract_mediapipe_features(image_bgr):
    if not _ensure_models():
        return {
            "available": False,
            "error": _INIT_ERROR or "MediaPipe 不可用",
            "face": {"detected": False, "count": 0, "boxes": []},
            "pose": {"detected": False, "subjects": []},
        }

    image_bgr = resize_long_side(image_bgr, 640)
    rgb = bgr_to_rgb(image_bgr)
    image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)

    with _LOCK:
        face_result = _FACE_LANDMARKER.detect(image)
        pose_result = _POSE_LANDMARKER.detect(image)

    face_boxes = []
    for landmarks in (face_result.face_landmarks or []):
        box = _face_box(landmarks)
        if box["w"] > 0 and box["h"] > 0:
            face_boxes.append(box)
    face_boxes.sort(key=lambda item: item["area_ratio"], reverse=True)

    subjects = []
    for landmarks in (pose_result.pose_landmarks or []):
        summary = _pose_summary(landmarks)
        if summary:
            subjects.append(summary)

    return {
        "available": True,
        "error": None,
        "face": {
            "detected": bool(face_boxes),
            "count": len(face_boxes),
            "primary_box": face_boxes[0] if face_boxes else None,
            "boxes": face_boxes[:3],
        },
        "pose": {
            "detected": bool(subjects),
            "subjects": subjects[:2],
        },
    }

