import base64
from ai_pipeline.infer import infer_image


def analyze_image_base64(image_base64: str) -> dict:
    """
    组员3服务端示例：
    1. 接收小程序传来的 Base64
    2. 解码成 JPEG bytes
    3. 调用 AI 模块
    """
    image_bytes = base64.b64decode(image_base64)
    return infer_image(image_bytes)


if __name__ == "__main__":
    with open("test.jpg", "rb") as f:
        raw = f.read()
    print(analyze_image_base64(base64.b64encode(raw).decode("ascii")))
