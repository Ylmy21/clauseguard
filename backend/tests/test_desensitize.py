"""脱敏与外发残留检查（对应开题：截图/文本中的个人信息不得随请求外发）。"""

from app.pipeline.desensitize import contains_any, desensitize

PHONE = "13812345678"
ID_CARD = "110101200001011234"  # 结构合法的测试身份证号
EMAIL = "zhangsan@example.com"


def test_phone_masked():
    masked, entities = desensitize(f"联系电话 {PHONE} 请联系客服。")
    assert PHONE not in masked
    assert {"type": "手机号", "value": PHONE} in entities


def test_id_card_masked():
    masked, entities = desensitize(f"身份证号：{ID_CARD}。")
    assert ID_CARD not in masked
    assert {"type": "身份证号", "value": ID_CARD} in entities


def test_email_masked():
    masked, entities = desensitize(f"绑定邮箱 {EMAIL} 后可接收通知。")
    assert EMAIL not in masked
    assert {"type": "电子邮箱", "value": EMAIL} in entities


def test_normal_text_untouched():
    text = "启用滤镜前，须允许读取通讯录。我们不会将上述信息用于其他用途。"
    masked, entities = desensitize(text)
    assert masked == text
    assert entities == []


def test_leak_detector_catches_residue():
    # 模拟外发内容残留 → 门禁应能检出
    _, entities = desensitize(f"{PHONE}")
    assert contains_any(f"外发载荷中混入了 {PHONE}", entities) == [PHONE]
    assert contains_any("干净内容", entities) == []


# ---- 姓名脱敏（保守启发式：标签 + 2-4 个汉字 + 边界）----


def test_labeled_name_masked():
    masked, entities = desensitize("如需联系请找联系人：张伟，谢谢。")
    assert "张伟" not in masked
    assert "【已脱敏:姓名】" in masked
    assert {"type": "姓名", "value": "张伟"} in entities


def test_label_without_real_name_untouched():
    # 标签后是虚词开头（如「将用于」）→ 不是人名，不脱
    text = "您的姓名将用于订单开具。"
    masked, entities = desensitize(text)
    assert masked == text
    assert entities == []


def test_plain_prose_name_not_touched():
    # 行文中的人名（无标签）当前版本识别不了——已知局限，本测试固化该行为
    text = "本政策由法务部王芳起草。"
    masked, entities = desensitize(text)
    assert masked == text
    assert entities == []
