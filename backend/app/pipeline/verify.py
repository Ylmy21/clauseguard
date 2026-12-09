"""引文核验：每条结论的 quote 必须逐字来自其切片，否则拦截（防幻觉兜底）。

归一化仅忽略空白字符——标点和文字差异都视为不匹配。
"""

import re


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s)


def verify_finding(quote: str, slice_text: str) -> bool:
    normalized = _norm(quote)
    return bool(normalized) and normalized in _norm(slice_text)
