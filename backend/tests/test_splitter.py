"""切片测试：编号、非空、内容不丢、真实网页文本的鲁棒性（号码/书名号/上下文/列举）。"""

from app.pipeline.splitter import split_clauses


def test_ids_and_nonempty():
    slices = split_clauses("第一句这里有一些内容用于测试。第二句这里也有一些内容用于合并测试。")
    assert [s.slice_id for s in slices] == [f"S{i+1:03d}" for i in range(len(slices))]
    assert all(s.text.strip() for s in slices)


def test_content_preserved():
    import re

    text = "启用滤镜前，须允许读取通讯录。我们可能与第三方共享设备信息用于广告推荐。"
    slices = split_clauses(text)
    joined = "".join(s.text for s in slices)
    for piece in re.split(r"[，。；]", text):
        if piece:
            assert piece in joined, piece


def test_short_sentences_merged():
    slices = split_clauses("短句一。短句二。短句三。短句四。短句五。")
    assert len(slices) <= 5
    assert all(len(s.text) > 0 for s in slices)


def test_empty_input():
    assert split_clauses("") == []
    assert split_clauses("。。。；；\n") == []


# ---- 真实网页文本的鲁棒性（来自 game.qq.com 案例回归）----


def test_phone_number_not_split():
    # 网页残留把号码写成「4006。700。700」——不能切成两片
    text = "可通过腾讯客服电话客服（4006。700。700）、腾讯客服微信小程序等方式联系我们，我们将尽快跟进处理并在期限内回复。后续内容补充。"
    slices = split_clauses(text)
    assert any("4006。700。700" in s.text for s in slices), "号码必须完整保留在同一切片"


def test_phone_number_not_split_across_lines():
    # 号码被换行拆开（表格布局页面）：句号+换行/纯换行两侧都是数字时不切
    text = "可通过电话客服（4006。\n700。700）、微信小程序等方式联系我们，我们将尽快跟进处理并在期限内回复您的请求。补充说明内容。"
    slices = split_clauses(text)
    hit = [s for s in slices if "4006" in s.text]
    assert hit and "700" in hit[0].text, "跨行号码必须完整保留在同一切片"
    assert "\n" not in hit[0].text, "切片应为单行文本"


def test_no_newline_inside_slice():
    # 书名号内跨行的内容：切片里不留换行
    text = "本协议指本协议正文、《\n腾讯服务协议\n》《\nQQ号码规则\n》及具体游戏规则及其修订版本。上述内容一经正式发布，即为本协议不可分割的组成部分，请您理解并遵守。"
    slices = split_clauses(text)
    assert all("\n" not in s.text for s in slices)
    assert any("《腾讯服务协议》" in s.text for s in slices)


def test_book_title_not_split():
    text = "本协议指本协议正文、《。腾讯服务协议。》《。QQ号码规则。》《。腾讯隐私政策。》及具体游戏规则及其修订版本。上述内容一经正式发布，即为本协议不可分割的组成部分，请您理解。"
    slices = split_clauses(text)
    assert any("《。腾讯服务协议。》" in s.text for s in slices), "书名号内不切断"


def test_heading_becomes_context():
    text = (
        "一、【游戏账号】。2.1。您如果需要使用和享受腾讯游戏，则需要将QQ号码用于申请注册游戏账号，"
        "并按照国家法律法规的相关要求登录实名注册系统并进行实名注册。同时身份信息认证需要符合健康系统的限制要求。"
    )
    slices = split_clauses(text)
    assert slices[0].context and "游戏账号" in slices[0].context
    assert "2.1" in slices[0].context
    # 标题本身不占切片
    assert not any(s.text.startswith("一、") for s in slices)


def test_semicolon_list_kept_together():
    text = "我们会收集设备型号；操作系统版本；设备标识符；登录IP地址；网络类型等内容用于保障账号安全与风控。这些信息对于服务运行是必要的。"
    slices = split_clauses(text)
    joined = [s for s in slices if "设备型号" in s.text]
    assert joined and "登录IP地址" in joined[0].text, "分号列举应保持在一句话里"


def test_wrapped_word_not_broken():
    # 网页排版换行切断词语：各条\n款内容 是一个词，不能断片
    text = "请您务必审慎阅读、充分理解各条\n款内容，特别是免除或者限制责任的条款。\n更新后的协议全文。"
    slices = split_clauses(text)
    joined = "".join(s.text for s in slices)
    assert "各条款内容" in joined, "断词换行应被合并"


def test_adjacent_slices_overlap_one_sentence():
    text = (
        "第一句完整内容用于测试重叠机制。第二句也是完整的内容继续填充。"
        "第三句继续增加文本量以满足最小长度要求。第四句继续保持完整语义。"
        "第五句确保切片数量足够产生相邻关系。第六句收尾补充更多文字内容。"
    )
    slices = split_clauses(text)
    assert len(slices) >= 2
    for i in range(1, len(slices)):
        prev_tail = split_clauses.__globals__["split_sentences"](slices[i - 1].text)[-1]
        assert slices[i].text.startswith(prev_tail), "相邻切片应重叠前片最后一句"


def test_ocr_heading_does_not_swallow_short_body():
    # 自带演示截图实际 OCR 结果；以前合并标题换行后整段被当成标题丢弃。
    text = "三、会员服务\n免费试用期结束后将自动续费，\n按月从你的支付账户扣款。"
    slices = split_clauses(text)
    assert len(slices) == 1
    assert slices[0].text == "免费试用期结束后将自动续费，按月从你的支付账户扣款。"
    assert slices[0].context == "三、会员服务"


def test_chapter_boundary_preserves_both_bodies_without_cross_chapter_overlap():
    text = "一、数据共享\n信息仅在本机处理\n二、会员服务\n会员到期后自动续费。"
    slices = split_clauses(text)
    assert [(s.context, s.text) for s in slices] == [
        ("一、数据共享", "信息仅在本机处理"),
        ("二、会员服务", "会员到期后自动续费。"),
    ]


def test_new_chapter_clears_previous_section_context():
    slices = split_clauses("一、数据共享\n1.2\n我们可能共享设备信息。\n二、会员服务\n会员到期后自动续费。")
    assert slices[0].context == "一、数据共享 > 1.2"
    assert slices[1].context == "二、会员服务"
