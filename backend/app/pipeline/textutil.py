"""文本工具：定位关键词所在句（引文构造，保证逐字来自原文）。

句边界与 splitter 同步：句末标点/换行；数字间的句号不算边界（号码不截断）。
"""

_BREAK = "。！？\n"


def _break_at(text: str, i: int) -> bool:
    ch = text[i]
    if ch not in _BREAK:
        return False
    if ch in "。！？" and 0 < i < len(text) - 1:
        prev, nxt = text[i - 1], text[i + 1]
        if prev.isdigit() and nxt.isdigit():
            return False
    return True


def sentence_around(text: str, pos: int) -> str:
    """取 text 中位置 pos 所在的句子（含结尾标点）。"""
    s = 0
    for i in range(min(pos, len(text) - 1), -1, -1):
        if _break_at(text, i) and i < pos:
            s = i + 1
            break
    e = len(text)
    for i in range(max(pos, 0), len(text)):
        if _break_at(text, i) and i >= pos:
            e = i + 1
            break
    return text[s:e]


def sentence_with(text: str, keyword: str) -> str:
    i = text.find(keyword)
    return sentence_around(text, i if i >= 0 else 0)
