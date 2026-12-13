"""从用户原话里直接找出「要处理的东西」。

理解指令的模型偶尔会把目标写成泛称（object）或者漏写，
但用户的原话里其实已经说了是什么东西。
这里用一张常用词表把它直接取出来交给检测模型，不再依赖模型。

只在两种情况下使用：模型给出的是泛称，或者什么都没给。
模型给出了具体东西时，以模型为准。
"""

import re

# 同一个东西的多种说法都列出来，可以随时补充。
# 检测模型只认英文，所以右边是交给它的英文词。
_TEXT_TARGETS = [
    # 穿戴
    ("衣架", "hanger"), ("晾衣架", "clothes rack"), ("衣服", "clothes"), ("外套", "jacket"),
    ("上衣", "shirt"), ("裤子", "pants"), ("裙子", "dress"), ("领带", "tie"),
    ("帽子", "hat"), ("鞋子", "shoes"), ("袜子", "socks"), ("围巾", "scarf"), ("手套", "gloves"),
    # 日用
    ("矿泉水瓶", "bottle"), ("瓶子", "bottle"), ("水杯", "cup"), ("杯子", "cup"),
    ("茶杯", "cup"), ("马克杯", "cup"), ("咖啡杯", "cup"),
    ("垃圾桶", "trash can"), ("垃圾", "trash"), ("纸巾", "tissue"), ("抽纸", "tissue"),
    ("书本", "book"), ("书架", "bookshelf"), ("书包", "backpack"),
    ("椅子", "chair"), ("凳子", "chair"), ("沙发", "couch"), ("桌子", "table"),
    ("枕头", "pillow"), ("雨伞", "umbrella"), ("眼镜", "glasses"), ("墨镜", "sunglasses"),
    ("手表", "watch"), ("背包", "backpack"), ("手提包", "handbag"), ("行李箱", "suitcase"),
    # 电子
    ("键盘", "keyboard"), ("手机", "cell phone"), ("鼠标", "mouse"), ("遥控器", "remote"),
    ("电脑", "laptop"), ("耳机", "earphones"), ("充电器", "charger"), ("数据线", "cable"),
    ("插线板", "power strip"), ("插座", "socket"),
    # 绿植与装饰
    ("盆栽", "potted plant"), ("花盆", "potted plant"), ("绿植", "potted plant"),
    ("花瓶", "vase"), ("花束", "bouquet"), ("鲜花", "flowers"), ("花", "flower"),
    ("气球", "balloon"), ("风筝", "kite"), ("相框", "picture frame"),
    ("挂历", "calendar"), ("海报", "poster"), ("窗帘", "curtain"),
    # 家具与房屋
    ("台灯", "lamp"), ("风扇", "fan"), ("空调", "air conditioner"), ("冰箱", "refrigerator"),
    ("微波炉", "microwave"), ("水壶", "kettle"), ("盘子", "plate"),
    ("窗户", "window"), ("门", "door"),
    # 室外
    ("自行车", "bicycle"), ("电动车", "electric scooter"), ("汽车", "car"),
    ("电线杆", "utility pole"), ("广告牌", "billboard"), ("监控", "surveillance camera"),
    ("栏杆", "railing"),
    # 动物
    ("熊猫", "panda"), ("热狗", "hot dog"), ("猫", "cat"), ("狗", "dog"),
    # 单字说法（放在最后，长词优先）
    ("书", "book"), ("瓶", "bottle"),
]

# 这些都表示「没说清是什么东西」，不能拿去找
GENERIC_TARGETS = {
    "", "auto", "object", "thing", "item", "stuff", "none", "null", "unknown",
    "东西", "物体", "物品",
}

# 改画面的动作词。要处理的东西通常紧挨在它前面。
# 「P 掉」中间常被语音识别插入空格，这里允许一个空格。
_ACTION_RE = re.compile(
    r"去掉|删掉|拿掉|拿走|拿开|拿下来|移除|[Pp]\s?掉|抹掉|清掉|擦掉|消失"
    r"|换成|替换成|改成|变成|改色|涂成|染成|虚化|模糊"
)

# 同一个东西的多种英文说法。慢的检测模型第一遍没找到时，把这些说法一起再找一次。
_SYNONYMS = {
    "umbrella": "umbrella. parasol. rain umbrella.",
    "trash can": "trash can. garbage bin. bin. trash bin.",
    "clothes": "clothes. shirt. jacket. clothing.",
    "shoes": "shoes. shoe. sneaker.",
    "hat": "hat. cap.",
    "hanger": "hanger. clothes hanger.",
    "bottle": "bottle. water bottle. plastic bottle.",
    "cup": "cup. mug. drinking glass.",
    "handbag": "handbag. bag. purse.",
    "backpack": "backpack. school bag.",
    "cell phone": "cell phone. mobile phone. smartphone.",
    "laptop": "laptop. notebook computer.",
    "mouse": "computer mouse.",
    "lamp": "lamp. desk lamp.",
    "chair": "chair. seat. stool.",
    "vase": "vase. flower vase.",
    "potted plant": "potted plant. houseplant.",
    "earphones": "earphones. earbuds. headphones.",
    "suitcase": "suitcase. luggage.",
    "pillow": "pillow. cushion.",
}


def search_phrases(target: str) -> str:
    """把英文目标词扩成几种常见说法，供检测模型一起搜索；没有同义词时原样返回。"""
    key = (target or "").strip().lower()
    return _SYNONYMS.get(key, key)


def is_generic(target: str | None) -> bool:
    return (target or "").strip().lower() in GENERIC_TARGETS


def has_cjk(target: str | None) -> bool:
    """目标里含有汉字（如模型输出的「rain伞」）：检测模型只认英文，需要改从原话里取。"""
    return any("\u4e00" <= ch <= "\u9fff" for ch in (target or ""))


def find_in_text(text: str) -> str | None:
    """返回原话里「要被处理的那个东西」的英文词；没提到任何已知东西时返回 None。

    取法：找离动作词（去掉、换成…）最近的那个东西，也就是紧挨在动作前面的名词。
      「把瓶子从桌上拿走」  → 瓶子（不是桌子）
      「把书架上的书拿走」  → 书（不是书架）
      「把门口的鞋子拿走」  → 鞋子（不是门）
      「把垃圾桶换成花盆」  → 垃圾桶（花盆在动作后面，是要换成的结果）
    """
    t = (text or "").strip()
    if not t:
        return None
    matches = []   # (起始位置, 说法长度, 英文词)
    for zh, en in _TEXT_TARGETS:
        start = 0
        while True:
            pos = t.find(zh, start)
            if pos < 0:
                break
            matches.append((pos, len(zh), en))
            start = pos + 1
    if not matches:
        return None

    action = _ACTION_RE.search(t)
    if action:
        before = [m for m in matches if m[0] + m[1] <= action.start()]
        if before:
            # 结束位置最靠后 = 离动作最近；位置相同时取说法更长的（衣架优先于衣）
            before.sort(key=lambda m: (m[0] + m[1], m[1]))
            return before[-1][2]

    # 没有动作词，或东西都在动作词后面：取说法最长、最靠前的
    matches.sort(key=lambda m: (-m[1], m[0]))
    return matches[0][2]
