import json


def build_prompt(opencv_features, mediapipe_features, mode="portrait", compact=True):
    """
    compact=True（默认）：只问 scene + fact，输出约 30 token，单帧约 1.4 秒。
    compact=False：额外问 light_direction / light_color / intent，输出约 60 token。
        只有「太暗」这类需要判断创作意图的帧才用，配合 768 分辨率约 2.5~2.9 秒。

    两个版本的输出都能被 parse_scene_output 解析（缺字段回落默认值），
    所以调用方不需要区分处理。
    """
    face = opencv_features.get("face") or {}
    box = (mediapipe_features.get("face") or {}).get("primary_box") or {}

    payload = {
        "face_region": {
            "brightness": face.get("brightness"),
            "saturation": face.get("saturation"),
            "contrast": face.get("contrast"),
            "highlight_ratio": face.get("highlight_ratio"),
            "shadow_ratio": face.get("shadow_ratio"),
        },
        "full_frame": {
            "brightness": opencv_features.get("brightness"),
            "contrast": opencv_features.get("contrast"),
            "edge_density": opencv_features.get("edge_density"),
        },
        "face_position": {
            "center_x": box.get("center_x"),
            "center_y": box.get("center_y"),
            "area_ratio": box.get("area_ratio"),
        },
    }

    if compact:
        return f"""
你是人像摄影指导，服务对象是完全不懂摄影的普通用户。用户正在拍一张正面人像。

以下是从画面测得的客观数据：
{json.dumps(payload, ensure_ascii=False)}

请完成两件事。

一、说出画面背景里最抢眼的 2 个物体，用顿号分隔，例如「床铺、衣架」「书架、台灯」。
只写物体本身的名字，2 到 4 个字，不要形容、不要写颜色、不要描述光线。
**不要写人物本身、人、脸、头发、衣服**——那些不是背景杂物。
如果背景很干净，就填「无」。

二、只描述你看到的事实，不要给建议，不超过 18 字。说清楚这两三件事：
人物在画面里靠左还是靠右、头顶留白多还是少、背景有没有抢眼的东西。

输出一个 JSON 对象，只包含两个字段：
{{"objects": "", "fact": ""}}

不要编造画面里没有的东西。
""".strip()

    return f"""
你是人像摄影指导，服务对象是完全不懂摄影的普通用户。用户正在拍一张正面人像。

以下是从画面测得的客观数据：
{json.dumps(payload, ensure_ascii=False)}

请判断四件事，全部从给出的选项里选，不要自己造词。

一、拍摄场景 scene，五选一：
outdoor_frontlit（户外顺光）、outdoor_overcast（户外阴天）、indoor_window（室内窗光）、indoor_artificial（室内灯光）、other（其他）

二、光线方向 light_direction，五选一：
front（正面直打，脸很平、没有明暗过渡）
side（侧面来光，脸一侧亮一侧暗）
top（头顶来光，额头亮、眼窝或鼻下有阴影）
back（背后来光，脸偏暗但背景亮）
flat（看不出明显方向，光线很均匀）

三、整体色调 light_color，三选一：
warm（偏黄偏橙）、neutral（接近中性）、cool（偏青偏蓝）

四、拍摄意图 intent，五选一：
normal（普通记录，想拍清楚）
intentional_dark（刻意的暗调人像：整体偏暗但有氛围，不是曝光失误）
artistic（创意或艺术化拍摄：彩妆、特殊造型、戏剧性布光）
monochrome（黑白照片：画面里没有任何彩色）
high_key（高调风格：整体很亮很通透，常见于日系人像、雪景、白墙背景）

最后写一句 fact，只描述你看到的事实，不要给建议，不超过 18 字。
说清楚这几件事里的两三件：人物靠左还是靠右、头顶留白多少、背景有没有抢眼的东西、人物是否正对镜头。

输出一个 JSON 对象，只包含这五个字段：
{{"scene": "", "light_direction": "", "light_color": "", "intent": "", "fact": ""}}

每个字段都必须根据这张照片的真实画面判断，四张不同的照片应该得到不同的结果。
不要默认填 front / neutral / normal，也不要套用通用描述。不要编造画面里没有的东西。
""".strip()
