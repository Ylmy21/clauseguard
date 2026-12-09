"""风险条款层：SDK 共享 / 自动续费 / 免责 / AI 训练等条款的确定性识别。

不经 LLM：关键词/正则命中 → 报告，quote 取命中分句（构造上逐字来自切片）。
对少量明确否定表达做保守过滤；不确定、条件和双重否定仍提示用户核查。
多切片命中时按 strong_keywords 加权排序，去重后每类最多报告 MAX_PER_TYPE 条。
"""

import re
from pathlib import Path

import yaml

from ..schemas import Finding, Slice
DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "regulations"
MAX_PER_TYPE = 3

# 这里只过滤局部且明确的否定，不尝试完成通用中文语义理解。出现下列不确定或
# 双重否定表达时宁可保留提示，让用户结合原文判断。
_UNCERTAIN_NEGATION = re.compile(
    r"不排除|(?:无法|不能)排除|(?:无法|不能)保证|不得不|未必不|不一定不|不会不"
)
_CONDITIONAL = re.compile(r"如果|若|除非|未经|经[^，,；;。！？\n]{0,8}同意")
_NEGATION_SCOPE = re.compile(
    r"(?:不会|不再|并未|未曾|没有|从不|绝不|禁止|拒绝|停止|取消|无须|无需|不得|未|不)"
    r"(?:(?:再|继续|主动|擅自|默认|将|会|可能|被|向|与|把|对|任何|相关|该等|上述|个人|用户|"
    r"上传|照片|信息|数据|内容|用于|进行|提供|开展|发生|启用|外部|第三方))*$"
)
# “未取消/没有停止/不拒绝”否定的是用户保护或停用动作，语义结果是风险仍可能
# 存在，不能复用普通否定规则把风险消隐。这里只枚举常见的停用/拒绝动作。
_NEGATED_CESSATION = re.compile(
    r"(?:不会|不再|并未|未曾|没有|从未|绝不|不能|无法|不得|未|不)"
    r"(?:再|主动|明确|正式)?(?:取消|停止|关闭|拒绝|禁止|终止|撤销|退出|禁用)"
    r"|(?:拒绝|禁止|停止)(?:用户|主动)?(?:取消|停止|关闭|终止|撤销|退出|禁用)"
)
# 分号通常分隔并列条款；逗号常承载“经同意后”等必要条件，因此保留在引文中。
_CLAUSE_RE = re.compile(r"[^；;。！？\n]+[；;。！？\n]?")

_cache: dict | None = None


def load() -> dict:
    global _cache
    if _cache is None:
        p = DATA_DIR / "risk_clauses.yaml"
        _cache = (yaml.safe_load(open(p, encoding="utf-8")) or {}) if p.exists() else {}
    return _cache


def _hit_positions(meta: dict, text: str) -> list[tuple[int, int]]:
    """返回文本中全部命中的 (起点, 终点)，不因首个命中被否定而漏掉后续命中。"""
    found: list[tuple[int, int]] = []
    for kw in meta.get("keywords", []):
        found.extend((m.start(), m.end()) for m in re.finditer(re.escape(kw), text))
    for pat in meta.get("regex", []):
        found.extend((m.start(), m.end()) for m in re.finditer(pat, text))
    return sorted(set(found))


def _clauses(text: str) -> list[tuple[int, int, str]]:
    """分出保留标点的局部分句，并返回其在原切片中的范围。"""
    return [(m.start(), m.end(), m.group(0).strip()) for m in _CLAUSE_RE.finditer(text) if m.group(0).strip()]


def _clearly_negated(ctype: str, clause: str, hit_start: int, hit_end: int) -> bool:
    """判断命中是否处于局部、明确的否定范围。

    免责条款本身常以“不承担责任”表达；未成年人保护条款即使写“不主动收集”也
    仍值得提示特殊保护要求，因此这两类不做否定过滤。
    """
    if (
        ctype in {"免责与责任限制", "未成年人"}
        or _UNCERTAIN_NEGATION.search(clause)
        or _CONDITIONAL.search(clause)
    ):
        return False

    prefix = clause[max(0, hit_start - 24) : hit_start]
    suffix = clause[hit_end : min(len(clause), hit_end + 16)]
    # 命中词前的否定覆盖常见形式：“不会自动续费”“不会用于模型训练”以及
    # “不会与第三方 SDK 共享”。限制窗口可避免前文无关的否定扩散到后续条款。
    # 逗号会分隔条件和结果（“如果不取消，服务将自动续费”），否定范围不得跨越它。
    local_prefix = re.split(r"[，,；;。！？\n]", prefix)[-1].strip()
    if _NEGATED_CESSATION.search(local_prefix):
        return False
    if _NEGATION_SCOPE.search(local_prefix):
        return True
    # 兼容风险实体先出现、否定谓词随后出现的写法，但只接受与该类风险直接相关
    # 的动作；“自动续费不会影响基础功能”中的“不会影响”不表示没有续费。
    suffix_actions = {
        "自动续费": r"发生|启用|开通|续订|扣费",
        "第三方共享": r"接收|共享|获取|使用|处理|保存|传输|提供",
        "AI训练": r"进行|使用|采用|处理|发生",
    }
    action = suffix_actions.get(ctype)
    if action and re.match(
        rf"\s*(?:相关)?(?:服务|机构|公司)?(?:不会|不再|并未|没有|禁止|拒绝|停止|不)(?:再)?(?:{action})",
        suffix,
    ):
        return True
    return False


def find(slices: list[Slice]) -> list[Finding]:
    findings: list[Finding] = []
    for ctype, meta in load().items():
        matched: list[tuple[int, int, Slice, str]] = []  # (score, order, slice, quote)
        order = 0
        for sl in slices:
            for start, end, quote in _clauses(sl.text):
                for hit_start, hit_end in _hit_positions(meta, quote):
                    if _clearly_negated(ctype, quote, hit_start, hit_end):
                        continue
                    strong = any(sk in quote for sk in meta.get("strong_keywords", []))
                    matched.append((1 if strong else 0, order, sl, quote))
                    order += 1
                    break  # 同一风险类型在同一分句只报告一次

        # splitter 会把相邻切片重叠一句；按“风险类型 + 引文”去重，保留首次来源。
        unique: list[tuple[int, int, Slice, str]] = []
        seen_quotes: set[str] = set()
        for item in sorted(matched, key=lambda t: (-t[0], t[1])):
            normalized = re.sub(r"\s+", "", item[3])
            if normalized in seen_quotes:
                continue
            seen_quotes.add(normalized)
            unique.append(item)

        for _, _, sl, quote in unique[:MAX_PER_TYPE]:
            findings.append(
                Finding(
                    kind="risk_clause",
                    clause_type=ctype,
                    slice_id=sl.slice_id,
                    quote=quote,
                    explanation=meta.get("risk", ""),
                    consequence=meta.get("risk", ""),
                    advice=meta.get("advice", ""),
                    law_refs=meta.get("law_refs", []),
                )
            )
    return findings
