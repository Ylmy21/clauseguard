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
# 聊天时间特征（「昨天 22:34」「今天17:36」「星期三 09:05」「3分钟前」「2 小时前」）
# ——聊天界面最强特征，协议正文中几乎不存在该格式
# （经验证 game.qq.com / 微信指引 / demo 协议等五份真实政策均 0 命中）
_CHAT_TIME = re.compile(
    r"(?:昨天|今天|前天|星期[一二三四五六日天]|周[一二三四五六日天])\s*\d{1,2}[:：]\d{2}"
    r"|\d{1,3}\s*(?:分钟|小时|个?小时|天)前"
)
# 首字为常见虚词的大概率不是人名（如「姓名：将用于订单」），不脱
_NAME_STOP_FIRST = set("的将应需请您本该为与和或及以是不在有对从被把这那其如若即可亦且并更还能注提示下说另")

# 注：冒号前人名（「宋：欢迎报名」）无法与正文引导语（「取消方式：在应用商店」）
# 用规则区分，实测误杀严重，已撤下。聊天混入的正确防线是：前端裁剪（只提交
# 协议区域）+ 时间戳检测拒绝。句中人名待接 NER（见伦理清单）。


def _mask_names(text: str) -> tuple[str, list[dict]]:
    entities: list[dict] = []

    def repl_label(m: re.Match) -> str:
        name = m.group(1)
        if name[0] in _NAME_STOP_FIRST:
            return m.group(0)
        entities.append({"type": "姓名", "value": name})
        return m.group(0).replace(name, "【已脱敏:姓名】")

    def repl_time(m: re.Match) -> str:
        entities.append({"type": "时间", "value": m.group(0)})
        return "【已脱敏:时间】"

    text = _CHAT_TIME.sub(repl_time, text)
    return _NAME_LABEL.sub(repl_label, text), entities


def count_chat_features(text: str) -> int:
    """聊天时间戳计数（高置信特征，协议正文不出现；阈值见 pipeline）。"""
    return len(_CHAT_TIME.findall(text))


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
