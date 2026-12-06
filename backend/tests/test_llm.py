"""LLM 适配层：分批判定、失败重试与跳过、解析变体。"""

from app.pipeline.llm import OpenAILLM, _extract_json_array
from app.schemas import Candidate, Slice

CAND = [Candidate(slice=Slice(slice_id="S001", text="须允许读取通讯录。"), permission="通讯录")]
INFO = {"label": "拍摄美化", "known": True, "necessary_permissions": []}


class ScriptedLLM(OpenAILLM):
    """按脚本依次返回模型输出（不触网），记录调用次数。"""

    def __init__(self, outputs: list[str]):
        super().__init__("http://localhost:1", "test-model", "k")
        self.outputs = outputs
        self.calls = 0

    def _call_raw(self, batch, category_info) -> str:
        out = self.outputs[min(self.calls, len(self.outputs) - 1)]
        self.calls += 1
        return out


GOOD = (
    '[{"slice_id":"S001","permission":"通讯录","classification":"suspected_overreach",'
    '"quote":"须允许读取通讯录","explanation":"超范围","consequence":""}]'
)


def test_valid_json_parsed():
    llm = ScriptedLLM([GOOD])
    findings, failed = llm.judge(CAND, INFO, {})
    assert failed == 0 and len(findings) == 1
    assert findings[0].classification == "suspected_overreach"


def test_garbage_retried_then_skipped():
    llm = ScriptedLLM(["抱歉，我无法完成这个任务。"])
    findings, failed = llm.judge(CAND, INFO, {})
    assert failed == 1 and findings == []
    assert llm.calls == 2  # 失败后重试了一次


def test_retry_recovers():
    llm = ScriptedLLM(["这不是JSON", GOOD])
    findings, failed = llm.judge(CAND, INFO, {})
    assert failed == 0 and len(findings) == 1
    assert llm.calls == 2


def test_empty_array_ok():
    assert ScriptedLLM(["[]"]).judge(CAND, INFO, {}) == ([], 0)


def test_markdown_fence_stripped():
    assert ScriptedLLM(["```json\n[]\n```"]).judge(CAND, INFO, {}) == ([], 0)


def test_no_candidates_skips_api():
    llm = ScriptedLLM(["不应被调用"])
    assert llm.judge([], INFO, {}) == ([], 0)
    assert llm.calls == 0


def test_extract_json_array_variants():
    assert _extract_json_array('[{"a":1}]') == [{"a": 1}]
    assert _extract_json_array('前缀文字 [{"a":1}] 后缀') == [{"a": 1}]
    assert _extract_json_array("完全不是 JSON") == []
    assert _extract_json_array('{"a":1}') == []  # 非数组


def test_sdk_error_becomes_pipeline_error():
    """限流/鉴权/套餐等 SDK 异常必须转译成可读的 422，而不是 500 裸堆栈。"""
    import pytest

    from app.errors import PipelineError

    class BrokenLLM(ScriptedLLM):
        def _call_raw(self, batch, category_info) -> str:
            raise RuntimeError("429 Too Many Requests: 套餐不可用")

    with pytest.raises(PipelineError) as exc_info:
        BrokenLLM(["x"]).judge(CAND, INFO, {})
    assert "模型服务调用失败" in str(exc_info.value)
    assert exc_info.value.hint  # 用户能看到排查建议
