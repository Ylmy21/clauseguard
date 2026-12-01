"""风险条款层：自动续费 / AI 训练等确定性识别，引文逐字可核验。"""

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
