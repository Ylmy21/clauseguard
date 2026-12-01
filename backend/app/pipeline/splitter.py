"""条款切片：把协议全文切成带编号的短切片（S001…）。切片编号是引文核验的基础。"""

import re

from ..schemas import Slice


def split_clauses(text: str, min_len: int = 30, max_len: int = 200) -> list[Slice]:
    raw = [s.strip() for s in re.split(r"[。；;\n]+", text) if s.strip()]
    # 短句合并
    merged: list[str] = []
    buf = ""
    for s in raw:
        buf = f"{buf}{s}。"
        if len(buf) >= min_len:
            merged.append(buf)
            buf = ""
    if buf:
        if merged and len(buf) < min_len:
            merged[-1] += buf
        else:
            merged.append(buf)
    # 超长切片二次切分
    out: list[str] = []
    for s in merged:
        while len(s) > max_len:
            out.append(s[:max_len])
            s = s[max_len:]
        if s:
            out.append(s)
    return [Slice(slice_id=f"S{i + 1:03d}", text=t) for i, t in enumerate(out)]
