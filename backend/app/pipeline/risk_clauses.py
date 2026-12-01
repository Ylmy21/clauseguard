"""风险条款层：SDK 共享 / 自动续费 / 免责 / AI 训练等条款的确定性识别。

不经 LLM：关键词/正则命中 → 报告，quote 取命中句（构造上逐字来自切片）。
多切片命中时按 strong_keywords 加权排序，每类最多报告 MAX_PER_TYPE 条。
"""

import re
from pathlib import Path

import yaml

from ..schemas import Finding, Slice
from .textutil import sentence_around

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "regulations"
MAX_PER_TYPE = 3

_cache: dict | None = None


def load() -> dict:
    global _cache
    if _cache is None:
        p = DATA_DIR / "risk_clauses.yaml"
        _cache = (yaml.safe_load(open(p, encoding="utf-8")) or {}) if p.exists() else {}
    return _cache


def _hits(meta: dict, text: str):
    """返回该切片所有命中的 (位置, 是否强信号)。"""
    found = []
    for kw in meta.get("keywords", []):
        i = text.find(kw)
        if i >= 0:
            found.append(i)
    for pat in meta.get("regex", []):
        m = re.search(pat, text)
        if m:
            found.append(m.start())
    strong = any(sk in text for sk in meta.get("strong_keywords", []))
    return found, strong


def find(slices: list[Slice]) -> list[Finding]:
    findings: list[Finding] = []
    for ctype, meta in load().items():
        matched: list[tuple[int, Slice, str]] = []  # (score, slice, quote)
        for sl in slices:
            positions, strong = _hits(meta, sl.text)
            if not positions:
                continue
            quote = sentence_around(sl.text, positions[0])
            matched.append((1 if strong else 0, sl, quote))
        matched.sort(key=lambda t: -t[0])
        for _, sl, quote in matched[:MAX_PER_TYPE]:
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
