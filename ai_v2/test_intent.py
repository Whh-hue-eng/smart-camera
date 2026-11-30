"""不开服务的本地自测：直接跑几条，看解析对不对。

用法：python -m ai_v2.test_intent
"""

from .intent import interpret, to_frontend

CASES = [
    "亮一点",
    "太亮了",
    "太暗了",
    "稍微暖一点",
    "太黄了",
    "对比强一点",
    "来点高级感",
    "像港片那种感觉",
    "黑白",
    "日系小清新",
    "把后面那个人去掉",
    "背景太乱，虚化一下",
    "脸上有痘去掉",
    "撤销",
    "今天天气不错",
]


def main():
    ok = 0
    for text in CASES:
        cmd = interpret(text)
        payload = to_frontend(cmd)
        kind = payload.get("type")
        detail = ""
        if kind == "param":
            detail = f"{payload['target']} {payload['direction']} {payload['intensity']} delta={payload['delta']}"
        elif kind == "style":
            detail = payload["preset"]
        elif kind == "edit":
            detail = f"{payload['op']} {payload['target']}"
        print(f"  {text:<16} → {kind:<8} {detail}")
        if kind != "unknown":
            ok += 1
    print(f"\n{ok}/{len(CASES)} 条被识别")


if __name__ == "__main__":
    main()
