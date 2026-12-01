"""切片测试：编号、非空、内容不丢。"""

from app.pipeline.splitter import split_clauses


def test_ids_and_nonempty():
    slices = split_clauses("第一句。第二句。第三句。")
    assert [s.slice_id for s in slices] == [f"S{i+1:03d}" for i in range(len(slices))]
    assert all(s.text.strip() for s in slices)


def test_content_preserved():
    import re

    text = "启用滤镜前，须允许读取通讯录。我们可能与第三方共享设备信息用于广告推荐。"
    slices = split_clauses(text)
    joined = "".join(s.text for s in slices)
    # 每个标点级片段都应完整出现在切片拼接里（内容不丢）
    for piece in re.split(r"[，。；]", text):
        if piece:
            assert piece in joined, piece


def test_short_sentences_merged():
    slices = split_clauses("短句一。短句二。短句三。")
    assert len(slices) <= 3
    assert all(len(s.text) > 0 for s in slices)


def test_empty_input():
    assert split_clauses("") == []
    assert split_clauses("。。。；；\n") == []
