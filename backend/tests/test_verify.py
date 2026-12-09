"""引文核验对抗样本（对应开题：无依据引文必须全部拦截）。"""

from app.pipeline.verify import verify_finding

SLICE = "启用滤镜前，须允许读取通讯录。我们不会将上述信息用于其他用途。"


def test_verbatim_quote_passes():
    assert verify_finding("须允许读取通讯录", SLICE)


def test_whole_slice_passes():
    assert verify_finding(SLICE, SLICE)


def test_fabricated_quote_blocked():
    # 原文里不存在的承诺性表述 → 必须拦截
    assert not verify_finding("我们承诺绝不读取通讯录", SLICE)
    assert not verify_finding("本政策最后更新于 2020 年 1 月", SLICE)


def test_word_substitution_blocked():
    # 换一个词也不行
    assert not verify_finding("须允许读取通话记录", SLICE)


def test_whitespace_tolerant():
    assert verify_finding("须 允许读取通讯录", SLICE)
    assert verify_finding("须允许读取通讯录 。", SLICE)


def test_empty_evidence_never_verifies():
    for quote in ("", " ", "\n\t"):
        assert not verify_finding(quote, SLICE)
        assert not verify_finding(quote, "")
    assert not verify_finding("须允许读取通讯录", "")
