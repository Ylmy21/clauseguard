"""条款切片：把协议全文切成带编号、带章节上下文的完整句子切片。

设计要点（对真实协议的鲁棒性）：
- 切分点仅为句末标点（。！？）与换行；**分号列举不切**（"包括A；B；C"保持一句）
- **数字间的句号不切**（"4006。700。700" 不会被截成两片）
- **书名号内不切**（《。腾讯服务协议。》这类网页残留格式保持完整）
- 章节标题（"一、【游戏账号】"、"1.2"）不占切片，作为上下文路径挂在切片上
- 引文核验基于切片原文逐字匹配，故此处只决定"在哪切"，不改写任何字符
"""

import re

from ..schemas import Slice

_HEADING_CHAPTER = re.compile(
    r"^[一二三四五六七八九十百]+、【?[^】]{0,30}】?$"
    r"|^第[一二三四五六七八九十\d]+[章节][^。！？\n]{0,30}$"
)
_HEADING_SECTION = re.compile(r"^\d+(?:\.\d+){1,2}$|^\d+(?:\.\d+){1,2}[、．:：]\S{0,20}$")

_MIN_LEN = 60
_MAX_LEN = 350


def _is_heading(core: str) -> str | None:
    """命中返回 'chapter' 或 'section'，否则 None。"""
    t = core.strip().rstrip("。,，、；;：: ").strip()
    if not t or len(t) > 32:
        return None
    if _HEADING_CHAPTER.match(t):
        return "chapter"
    if _HEADING_SECTION.match(t):
        return "section"
    return None


def _digit_bridge(text: str, i: int) -> bool:
    """text[i] 处的 '。'/'\n' 是否处于数字之间（号码/编号跨行跨标点，不切）。"""
    prev = text[i - 1] if i > 0 else ""
    j = i + 1
    while j < len(text) and text[j] in " \t\r":
        j += 1
    nxt = text[j] if j < len(text) else ""
    return prev.isdigit() and nxt.isdigit()


def _merge_wrapped_lines(text: str) -> str:
    """合并排版换行造成的断词：汉字+换行+汉字 → 删除换行。

    网页/OCR 文本的换行多数只是排版（「充分理解各条\\n款内容」是一个词
    「各条款内容」被折行），中文无空格分词，行中间的换行不应切断语义。
    句末标点、章节标题前后的换行不受影响（仍为切分点）。
    """
    lines = text.split("\n")
    out = []
    for i, line in enumerate(lines):
        out.append(line)
        if i == len(lines) - 1:
            break
        following = lines[i + 1]
        if (
            not _is_heading(line)
            and not _is_heading(following)
            and re.search(r"[一-鿿，、；：）】」》]$", line)
            and re.match(r"[一-鿿（【「《0-9A-Za-z]", following)
        ):
            continue
        out.append("\n")
    return "".join(out)


def split_sentences(text: str) -> list[str]:
    """按句切分（保留切分字符）。规则见模块 docstring。"""
    text = _merge_wrapped_lines(text)
    sentences: list[str] = []
    depth = 0  # 书名号深度
    start = 0
    for i, ch in enumerate(text):
        if ch == "《":
            depth += 1
        elif ch == "》":
            depth = max(0, depth - 1)
        elif depth == 0 and (ch == "\n" or ch in "。！？"):
            if _digit_bridge(text, i):
                continue
            sentences.append(text[start : i + 1])
            start = i + 1
    if start < len(text):
        sentences.append(text[start:])
    # 句内残留的非切分换行（书名号内、数字桥）剔除，保证切片是单行文本
    return [s for s in (x.replace("\n", "").strip() for x in sentences) if s]


def split_clauses(text: str, min_len: int = _MIN_LEN, max_len: int = _MAX_LEN) -> list[Slice]:
    sentences = split_sentences(text)

    chapter, section = "", ""
    pieces: list[tuple[str, str]] = []  # (context, text)
    buf = ""

    def flush():
        nonlocal buf
        if buf.strip("。！？，,、；;：:\n "):  # 纯标点垃圾不产切片
            ctx = " > ".join(x for x in (chapter, section) if x)
            pieces.append((ctx, buf.strip()))
        buf = ""

    for sent in sentences:
        core = sent.rstrip("。！？，,、；;：: ").strip()
        kind = _is_heading(core)
        if kind == "chapter":
            flush()
            chapter, section = core, ""
            continue
        if kind == "section":
            flush()
            section = core
            continue
        buf += sent
        if len(buf) >= min_len:
            flush()
    flush()

    # 超长硬切（保底；正常条款 350 字内）
    out: list[tuple[str, str]] = []
    for ctx, s in pieces:
        while len(s) > max_len:
            out.append((ctx, s[:max_len]))
            s = s[max_len:]
        if s:
            out.append((ctx, s))
    # 相邻切片重叠一句（前一片的最后一句作为下一片的开头），保证上下文连贯；
    # 引文核验基于切片自身文本，重叠不影响逐字匹配
    overlapped: list[tuple[str, str]] = []
    for i, (ctx, s) in enumerate(out):
        if i > 0 and ctx == out[i - 1][0]:
            prev_sents = split_sentences(out[i - 1][1])
            if len(prev_sents) >= 1:
                tail = prev_sents[-1]
                if not s.startswith(tail):
                    s = tail + s
        overlapped.append((ctx, s))
    return [Slice(slice_id=f"S{i + 1:03d}", text=t, context=c) for i, (c, t) in enumerate(overlapped)]
