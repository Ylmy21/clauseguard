"""脱敏：在任何内容进入切片/LLM/报告之前执行。仅内存，不落盘。

覆盖：手机号、身份证号、电子邮箱、银行卡号。
姓名识别需 NER（待办，见 docs/伦理风险应对清单.md），当前版本已知局限。
"""

import re

PATTERNS: list[tuple[str, re.Pattern]] = [
    ("手机号", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    (
        "身份证号",
        re.compile(
            r"(?<!\d)\d{6}(?:19|20)\d{2}(?:0[1-9]|1[0-2])"
            r"(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)"
        ),
    ),
    ("电子邮箱", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("银行卡号", re.compile(r"(?<!\d)\d{16,19}(?!\d)")),
]


def desensitize(text: str) -> tuple[str, list[dict]]:
    """返回 (脱敏后文本, 被脱敏实体列表)。实体列表只用于外发残留检查。"""
    masked_entities: list[dict] = []
    for typ, pat in PATTERNS:
        for m in pat.finditer(text):
            masked_entities.append({"type": typ, "value": m.group(0)})
        text = pat.sub(f"【已脱敏:{typ}】", text)
    return text, masked_entities


def contains_any(text: str, entities: list[dict]) -> list[str]:
    """外发残留检查：返回 text 中仍然出现的原始敏感值。"""
    return [e["value"] for e in entities if e["value"] in text]
