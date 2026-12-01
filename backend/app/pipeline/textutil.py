"""文本工具：定位关键词所在句（引文构造，保证逐字来自原文）。"""

_SENT_BREAK = "。；;\n"


def sentence_around(text: str, pos: int) -> str:
    """取 text 中位置 pos 所在的句子（以 。；; \n 为边界，含结尾标点）。"""
    s = max(text.rfind(c, 0, pos) for c in _SENT_BREAK) + 1
    ends = [e for e in (text.find(c, pos) for c in _SENT_BREAK) if e != -1]
    e = (min(ends) + 1) if ends else len(text)
    return text[s:e]


def sentence_with(text: str, keyword: str) -> str:
    i = text.find(keyword)
    return sentence_around(text, i if i >= 0 else 0)
