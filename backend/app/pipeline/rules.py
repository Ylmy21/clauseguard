"""规则层：加载法规库（YAML）并做权限关键词命中，产出待 LLM 判定的候选。"""

from pathlib import Path

import yaml

from ..schemas import Candidate, Slice

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "regulations"


def _load(name: str) -> dict:
    path = DATA_DIR / name
    if not path.exists():
        return {}
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load_categories() -> dict:
    return _load("categories.yaml")


def load_permissions() -> dict:
    return _load("permissions.yaml")


def detect_category(text: str) -> tuple[str | None, int]:
    """从协议文本特征词推断最像的类别。返回 (类别名, 命中数)；命中 <2 返回 (None, 0)。"""
    table = _load("category_detect.yaml")
    best, best_score = None, 0
    for name, kws in table.items():
        score = sum(1 for k in (kws or []) if k in text)
        if score > best_score:
            best, best_score = name, score
    if best_score < 2:
        return None, 0
    return best, best_score


def find_candidates(slices: list[Slice], permissions: dict) -> list[Candidate]:
    """命中权限关键词的切片 → 候选。只做命中，不做必要性判断（那是 LLM 的事）。"""
    cands: list[Candidate] = []
    for sl in slices:
        for perm, meta in (permissions or {}).items():
            if any(k in sl.text for k in (meta or {}).get("keywords", [])):
                cands.append(Candidate(slice=sl, permission=perm))
    return cands
