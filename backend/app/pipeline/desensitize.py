"""脱敏：在任何内容进入切片/LLM/报告之前执行。仅内存，不落盘。

覆盖：手机号、身份证号、电子邮箱、银行卡号、姓名（保守启发式）。

姓名识别是**标签上下文模式**（"姓名：张三"、"联系人：李四" 这类紧跟标签的
2-4 个汉字，且首字不是常见虚词），不是完整 NER——普通行文里的人称仍可能漏。
接 NER 之前，截图模式前端有「请遮挡姓名」提示。已知局限见伦理清单。
"""

import re

# 数字/字母类先处理，姓名放最后（避免吃掉数字片段）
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

# 标签后 2-4 个汉字，且后面紧跟标点/空白/结尾（防止吞掉后续动作描述）
_NAME_LABEL = re.compile(
    r"(?:姓名|名字|联系人|签署人|申请人|收款人|收货人|患者|监护人|经办人)"
    r"[:：\s]+([一-龥]{2,4})(?=[，。；、！？\s]|$)"
)
# 首字为常见虚词的大概率不是人名（如「姓名：将用于订单」），不脱
_NAME_STOP_FIRST = set("的将应需请您本该为与和或及以是不在有对从被把这那其如若即可亦且并更还能")


def _mask_names(text: str) -> tuple[str, list[dict]]:
    entities: list[dict] = []

    def repl(m: re.Match) -> str:
        name = m.group(1)
        if name[0] in _NAME_STOP_FIRST:
            return m.group(0)
        entities.append({"type": "姓名", "value": name})
        return m.group(0).replace(name, "【已脱敏:姓名】")

    return _NAME_LABEL.sub(repl, text), entities


def desensitize(text: str) -> tuple[str, list[dict]]:
    """返回 (脱敏后文本, 被脱敏实体列表)。实体列表只用于外发残留检查。"""
    masked_entities: list[dict] = []
    for typ, pat in PATTERNS:
        for m in pat.finditer(text):
            masked_entities.append({"type": typ, "value": m.group(0)})
        text = pat.sub(f"【已脱敏:{typ}】", text)
    text, names = _mask_names(text)
    masked_entities += names
    return text, masked_entities


def contains_any(text: str, entities: list[dict]) -> list[str]:
    """外发残留检查：返回 text 中仍然出现的原始敏感值。"""
    return [e["value"] for e in entities if e["value"] in text]
