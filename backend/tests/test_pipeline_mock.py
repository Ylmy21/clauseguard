"""端到端（Mock 模式）：全流程跑通 + 权限与风险条款 + 引文可核验 + 脱敏不泄漏。

Mock 模式不依赖模型，CI / 无网环境可跑。真模型判定质量由 evaluation/ 评测。
"""

import pytest

from app.core.config import Settings
from app.errors import PipelineError
from app.pipeline import run_review
from app.pipeline.verify import verify_finding
from app.schemas import ReviewRequest

TEXT = (
    "启用滤镜前，须允许读取通讯录。为改善服务，我们可能与第三方 SDK 共享你的设备信息用于广告推荐。"
    "你上传的照片可能用于模型训练。会员到期后将自动续费。"
    "如需联系客服，可拨打 13812345678，或联系联系人：张伟。我们不会将上述信息用于其他用途。"
)


def _settings() -> Settings:
    return Settings(llm_provider="mock")


def test_end_to_end_mock():
    req = ReviewRequest(mode="text", text=TEXT, app_category="拍摄美化", app_name="示例美颜")
    rep = run_review(req, _settings())
    perms = {f.permission for f in rep.findings if f.kind == "permission"}
    risks = {f.clause_type for f in rep.findings if f.kind == "risk_clause"}
    # 拍摄美化类无须个人信息 → 通讯录应判疑似越权；相机为必要
    assert "通讯录" in perms
    # 风险条款：第三方共享 / AI训练 / 自动续费
    assert {"第三方共享", "AI训练", "自动续费"} <= risks
    # 每条结论的引文都能在其切片中逐字核验
    smap = {s.slice_id: s.text for s in rep.slices}
    for f in rep.findings:
        assert verify_finding(f.quote, smap[f.slice_id]), f"引文不可核验: {f.quote}"
    assert rep.blocked_count == 0
    # 引擎标识与脱敏计数如实展示（视频拍摄时的诚实标注）
    assert "Mock" in rep.engine
    assert rep.masked_count >= 2  # 手机号 + 姓名


def test_necessary_camera_not_flagged():
    text = "使用滤镜前需允许使用相机进行拍摄。"
    req = ReviewRequest(mode="text", text=text, app_category="拍摄美化", app_name="示例美颜")
    rep = run_review(req, _settings())
    f = next(f for f in rep.findings if f.permission == "相机")
    assert f.classification == "necessary"


def test_unknown_category_defaults_optional():
    req = ReviewRequest(mode="text", text="启用滤镜前，须允许读取通讯录。", app_category="太空舱导航", app_name="X")
    rep = run_review(req, _settings())
    f = next(f for f in rep.findings if f.permission == "通讯录")
    assert f.classification == "optional"


def test_phone_desensitized_before_anything():
    req = ReviewRequest(mode="text", text=TEXT, app_category="拍摄美化", app_name="示例美颜")
    rep = run_review(req, _settings())
    # 手机号和标签后的姓名不得出现在报告任何位置（外发残留门禁之下再断言一次）
    assert "13812345678" not in rep.model_dump_json()
    assert "张伟" not in rep.model_dump_json()
    assert "【已脱敏:手机号】" in "".join(s.text for s in rep.slices)
    assert "【已脱敏:姓名】" in "".join(s.text for s in rep.slices)


def _patch_llm(monkeypatch, fake):
    import app.pipeline as pipeline_mod

    monkeypatch.setattr(pipeline_mod.llm, "get_llm", lambda s: fake)
    return fake


class _FakeFinding:
    """第一次给出坏引文，重检后给出好引文。"""

    def __init__(self):
        self.calls = 0

    def judge(self, candidates, category_info, perms):
        from app.pipeline.textutil import sentence_with
        from app.schemas import Finding

        self.calls += 1
        c = candidates[0]
        quote = "这句引文原文里根本没有" if self.calls == 1 else sentence_with(c.slice.text, "通讯录")
        return (
            [
                Finding(
                    kind="permission",
                    permission=c.permission,
                    classification="suspected_overreach",
                    slice_id=c.slice.slice_id,
                    quote=quote,
                    explanation="x",
                )
            ],
            0,
        )


def test_verify_retry_recovers(monkeypatch):
    fake = _FakeFinding()
    _patch_llm(monkeypatch, fake)
    req = ReviewRequest(mode="text", text="启用滤镜前，须允许读取通讯录。", app_category="拍摄美化")
    rep = run_review(req, _settings())
    assert fake.calls == 2  # 初判 + 重检
    assert rep.blocked_count == 0  # 重检救回来了


class _AlwaysBroken:
    def judge(self, candidates, category_info, perms):
        return [], 1  # 全部批次失败


def test_all_batches_failed_raises(monkeypatch):
    _patch_llm(monkeypatch, _AlwaysBroken())
    req = ReviewRequest(mode="text", text="启用滤镜前，须允许读取通讯录。", app_category="拍摄美化")
    with pytest.raises(PipelineError):
        run_review(req, _settings())


def test_input_too_long_rejected():
    with pytest.raises(PipelineError):
        run_review(
            ReviewRequest(mode="text", text="字" * 200_001, app_category="拍摄美化"),
            _settings(),
        )


def test_missing_input():
    with pytest.raises(PipelineError):
        run_review(ReviewRequest(mode="text", text="  ", app_category="拍摄美化"), _settings())


def test_overlapping_slices_do_not_inflate_permission_count():
    from pathlib import Path

    text = (Path(__file__).resolve().parents[2] / "docs/demo/demo_policy.txt").read_text()
    rep = run_review(ReviewRequest(mode="text", text=text, app_category="拍摄美化"), _settings())
    keys = [(f.permission, f.classification, "".join(f.quote.split()))
            for f in rep.findings if f.kind == "permission"]
    assert len(keys) == len(set(keys)), "相邻切片重叠不能让同一判断重复计数"


def test_report_keeps_different_judgments_and_source_evidence():
    from app.pipeline.report import build
    from app.schemas import Finding, Slice

    quote = "相机权限用于拍摄。"
    findings = [Finding(permission="相机", classification=cls, slice_id=sid,
                        quote=quote, explanation="测试判定")
                for sid, cls in [("S001", "necessary"), ("S002", "necessary"),
                                 ("S002", "optional")]]
    rep = build(findings, [Slice(slice_id=sid, text=quote) for sid in ("S001", "S002")],
                ReviewRequest(mode="text", text=quote, app_category="拍摄美化"),
                1, 0, {})
    assert [(f.slice_id, f.classification) for f in rep.findings] == [
        ("S001", "necessary"), ("S002", "optional")]
    assert "权限相关 2 条" in rep.summary
    assert "必要 1" in rep.summary and "可选 1" in rep.summary


def test_malformed_model_array_cannot_become_an_empty_success(monkeypatch):
    from app.pipeline.llm import OpenAILLM

    class MalformedModel(OpenAILLM):
        def _call_raw(self, batch, category_info):
            return "[broken JSON"

    model = MalformedModel("http://localhost:1", "synthetic", "unused")
    _patch_llm(monkeypatch, model)
    with pytest.raises(PipelineError):
        run_review(ReviewRequest(mode="text", text="须允许读取通讯录。",
                                 app_category="拍摄美化"), _settings())
