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


# ---- 聊天界面混入防护（真实事故案例：截图含微信聊天窗口）----


CHAT_LEAK = (
    "请您务必审慎阅读、充分理解各条款内容。著作选读2026秋-2班(205)。\n"
    "宋：欢迎同学们踊跃报名。\n"
    "幸福一家人。昨天17:36。\n"
    "2026级计算机系..昨天15:51。\n"
    "洪琳希：[链接】社稷担当·学期报告。\n"
    "昨天22:34。\n"
    "电话客服（4006 700 700）、腾讯客服公众号等方式联系我们。"
)


def test_chat_timestamp_masked():
    masked, entities = desensitize(CHAT_LEAK)
    assert "昨天17:36" not in masked
    assert "昨天22:34" not in masked
    assert any(e["type"] == "时间" for e in entities)


def test_chat_ui_detected_and_scored():
    # 聊天混入文本得分高；真实协议文本不得误判
    from app.pipeline.desensitize import count_chat_features

    assert count_chat_features(CHAT_LEAK) >= 2
    policy = "如需联系客服：电话 13812345678。联系人：张伟。取消方式：在应用商店的订阅管理中关闭。"
    assert count_chat_features(policy) == 0


def test_pipeline_rejects_chat_screenshot(monkeypatch=None):
    # 混入聊天窗口的提交整体拒绝（pipeline 层）
    import pytest

    from app.core.config import Settings
    from app.errors import PipelineError
    from app.pipeline import run_review
    from app.schemas import ReviewRequest

    with pytest.raises(PipelineError) as ei:
        run_review(
            ReviewRequest(mode="text", text=CHAT_LEAK, app_category="网络游戏"),
            Settings(llm_provider="mock"),
        )
    assert "聊天窗口" in str(ei.value)
