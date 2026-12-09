"""风险条款层：确定性识别、明确否定过滤、去重与引文核验。"""

from app.pipeline.risk_clauses import find
from app.pipeline.splitter import split_clauses
from app.pipeline.verify import verify_finding

TEXT = (
    "会员服务开通后将自动续费，到期自动扣费。"
    "你上传的照片可能用于模型训练以改进美化效果。"
    "我们可能与合作方共享去标识化后的统计数据。"
    "本服务运行正常，无需特殊说明。"
)


def test_risk_clauses_detected():
    slices = split_clauses(TEXT)
    findings = find(slices)
    types = {f.clause_type for f in findings}
    assert "自动续费" in types
    assert "AI训练" in types
    assert "第三方共享" in types


def test_clean_text_no_risk_clause():
    slices = split_clauses("本服务运行正常，无需特殊说明。我们尊重你的选择。")
    assert find(slices) == []


def test_quotes_verifiable():
    slices = split_clauses(TEXT)
    smap = {s.slice_id: s.text for s in slices}
    for f in find(slices):
        assert verify_finding(f.quote, smap[f.slice_id]), f.clause_type


def test_kind_and_fields():
    f = find(split_clauses("会员服务将自动续费。"))[0]
    assert f.kind == "risk_clause"
    assert f.classification is None
    assert f.advice  # 有应对建议


def _types(text: str) -> list[str]:
    return [f.clause_type for f in find(split_clauses(text))]


def test_clear_negations_are_not_reported_as_risks():
    text = "本服务不会自动续费。用户上传的照片不会用于模型训练。我们不会与第三方SDK共享信息。"
    assert _types(text) == []


def test_positive_hit_after_negated_hit_in_same_sentence_is_kept():
    findings = find(split_clauses("旧会员不会自动续费，但新会员试用结束后将自动续费。"))
    renewal = [f for f in findings if f.clause_type == "自动续费"]
    assert len(renewal) == 1
    assert "新会员试用结束后将自动续费" in renewal[0].quote


def test_conditional_consent_keeps_the_positive_training_use():
    findings = find(split_clauses("未经同意，照片不会用于模型训练；经单独同意后，照片可能用于模型训练。"))
    training = [f for f in findings if f.clause_type == "AI训练"]
    assert training
    assert any("经单独同意后" in f.quote for f in training)


def test_uncertain_and_double_negative_language_remains_visible():
    text = "我们不排除自动续订的可能，也不能保证照片不会用于模型训练；部分处理不得不向合作方提供信息。"
    assert {"自动续费", "AI训练", "第三方共享"} <= set(_types(text))


def test_negative_condition_does_not_hide_positive_renewal_result():
    findings = find(split_clauses("如果用户未在到期前取消，会员服务将自动续费。"))
    assert [f.clause_type for f in findings] == ["自动续费"]


def test_condition_about_not_renewing_remains_visible_for_user_review():
    assert "自动续费" in _types("如果不自动续费，会员权益将在到期后终止。")


def test_post_hit_unrelated_negation_does_not_hide_risk():
    text = "自动续费不会影响基础功能。模型训练不会影响服务使用。"
    assert {"自动续费", "AI训练"} <= set(_types(text))


def test_post_hit_direct_sharing_negation_is_filtered():
    assert "第三方共享" not in _types("第三方SDK不会接收、使用或共享用户信息。")


def test_negated_cancellation_or_refusal_does_not_hide_continuing_risk():
    cases = [
        ("未取消自动续费。", "自动续费"),
        ("没有取消自动续费。", "自动续费"),
        ("并未停止将照片用于模型训练。", "AI训练"),
        ("不拒绝与第三方SDK共享。", "第三方共享"),
    ]
    for text, expected in cases:
        assert expected in _types(text), text


def test_other_negated_shutdown_forms_remain_visible():
    cases = [
        ("不会停止到期自动扣费。", "自动续费"),
        ("停止取消连续包月。", "自动续费"),
        ("无法关闭自动续订。", "自动续费"),
        ("没有禁止向合作方提供信息。", "第三方共享"),
        ("不得拒绝向第三方SDK提供信息。", "第三方共享"),
        ("未曾关闭将上传内容用于训练的功能。", "AI训练"),
    ]
    for text, expected in cases:
        assert expected in _types(text), text


def test_direct_shutdown_or_refusal_is_still_filtered():
    text = "已取消自动续费。已停止将照片用于模型训练。禁止与第三方SDK共享信息。"
    assert _types(text) == []


def test_overlapped_slices_do_not_duplicate_the_same_quote():
    slices = split_clauses(
        "会员说明较长，用于填充当前条款并保持完整上下文。"
        "免费试用期结束后将自动续费。"
        "取消方式可以在系统订阅管理页面中查看并完成操作。"
    )
    renewal = [f for f in find(slices) if f.clause_type == "自动续费"]
    assert len(renewal) == 1


def test_distinct_positive_clauses_are_not_deduplicated():
    findings = find(split_clauses("月度会员将自动续费；年度会员将自动续订。"))
    renewal = [f for f in findings if f.clause_type == "自动续费"]
    assert len(renewal) == 2


def test_minor_protection_clause_still_gets_special_attention():
    assert "未成年人" in _types("本服务不会主动收集未成年人信息，并要求监护人单独同意。")


def test_liability_limitation_negative_wording_is_not_filtered():
    assert "免责与责任限制" in _types("对于间接损失，本平台不承担任何责任。")


def test_quote_uses_the_clause_containing_the_actual_positive_hit():
    findings = find(split_clauses("我们不会自动续费；如另行开通连续包月，则会按月扣款。"))
    renewal = [f for f in findings if f.clause_type == "自动续费"]
    assert len(renewal) == 1
    assert renewal[0].quote == "如另行开通连续包月，则会按月扣款。"
