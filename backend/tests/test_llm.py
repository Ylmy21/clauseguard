"""LLM 适配层：解析失败必须显式报错（不允许静默空报告）、无候选不调模型。"""

from types import SimpleNamespace

import pytest

from app.errors import PipelineError
from app.pipeline.llm import OpenAILLM, _extract_json_array
from app.schemas import Candidate, Slice


def _fake_llm(content: str) -> OpenAILLM:
    llm = OpenAILLM("http://localhost:1", "test-model", "k")

    class Completions:
        def create(self, **kw):
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])

    llm.client = SimpleNamespace(chat=SimpleNamespace(completions=Completions()))
    return llm


CAND = [Candidate(slice=Slice(slice_id="S001", text="须允许读取通讯录。"), permission="通讯录")]
INFO = {"label": "拍摄美化", "known": True, "necessary_permissions": []}


def test_garbage_output_raises():
    llm = _fake_llm("抱歉，我无法完成这个任务。")
    with pytest.raises(PipelineError):
        llm.judge(CAND, INFO, {})


def test_valid_json_parsed():
    llm = _fake_llm(
        '[{"slice_id":"S001","permission":"通讯录","classification":"suspected_overreach",'
        '"quote":"须允许读取通讯录","explanation":"超范围","consequence":""}]'
    )
    findings = llm.judge(CAND, INFO, {})
    assert len(findings) == 1
    assert findings[0].classification == "suspected_overreach"


def test_empty_array_ok():
    assert _fake_llm("[]").judge(CAND, INFO, {}) == []


def test_markdown_fence_stripped():
    llm = _fake_llm("```json\n[]\n```")
    assert llm.judge(CAND, INFO, {}) == []


def test_no_candidates_skips_api():
    llm = _fake_llm("这行不应被请求到")  # 若发起请求会因内容非 JSON 抛错
    assert llm.judge([], INFO, {}) == []


def test_extract_json_array_variants():
    assert _extract_json_array('[{"a":1}]') == [{"a": 1}]
    assert _extract_json_array('前缀文字 [{"a":1}] 后缀') == [{"a": 1}]
    assert _extract_json_array("完全不是 JSON") == []
    assert _extract_json_array('{"a":1}') == []  # 非数组
