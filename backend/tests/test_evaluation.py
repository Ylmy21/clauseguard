"""评测脚本：失败覆盖、标注完整性、引文独立核验与批量留痕。"""

import importlib.util
import json
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load(name: str, relative: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader
    spec.loader.exec_module(module)
    return module


score_mod = _load("evaluation_score", "evaluation/score.py")
batch_mod = _load("evaluation_run_batch", "evaluation/run_batch.py")


def test_score_counts_missing_and_error_as_false_negatives():
    labels = [
        {"app": "missing", "overreach": ["通讯录"], "annotation_complete": True},
        {"app": "failed", "overreach": ["短信"], "annotation_complete": True},
    ]
    results = [{"app": "failed", "status": "error", "error": {"message": "timeout"}}]

    report = score_mod.score_rows(labels, results)

    assert report["requests"] == {
        "total": 2,
        "succeeded": 0,
        "failed": 1,
        "missing": 1,
        "success_rate": 0,
    }
    assert report["permissions"]["tp"] == 0
    assert report["permissions"]["fn"] == 2
    assert report["permissions"]["recall"] == 0


def test_score_rejects_todo_skeletons_and_duplicate_apps():
    with pytest.raises(ValueError, match="尚未完成标注"):
        score_mod.score_rows(
            [{"app": "draft", "overreach": [], "todo": "待填"}],
            [],
        )
    with pytest.raises(ValueError, match="重复 app"):
        score_mod.score_rows(
            [
                {"app": "same", "overreach": []},
                {"app": "same", "overreach": []},
            ],
            [],
        )
    with pytest.raises(ValueError, match="重复 app"):
        score_mod.score_rows(
            [{"app": "same", "overreach": []}],
            [{"app": "same", "status": "ok"}, {"app": "same", "status": "ok"}],
        )


def test_score_does_not_assume_unlabeled_permissions_are_false_positives():
    labels = [{"app": "partial", "overreach": ["通讯录"]}]
    results = [
        {
            "app": "partial",
            "status": "ok",
            "engine": "mock",
            "findings": [
                {"kind": "permission", "permission": "通讯录", "classification": "suspected_overreach"},
                {"kind": "permission", "permission": "位置", "classification": "suspected_overreach"},
            ],
            "slices": [],
        }
    ]

    report = score_mod.score_rows(labels, results)

    assert report["permissions"]["tp"] == 1
    assert report["permissions"]["confirmed_fp"] == 0
    assert report["permissions"]["unknown_flagged"] == 1
    assert report["permissions"]["precision"] is None
    assert report["engines"]["mock_apps"] == ["partial"]


def test_score_precision_uses_only_explicit_complete_annotations():
    labels = [
        {
            "app": "complete",
            "overreach": ["通讯录"],
            "annotation_complete": True,
        }
    ]
    results = [
        {
            "app": "complete",
            "status": "ok",
            "engine": "zhipu/glm",
            "findings": [
                {"kind": "permission", "permission": "通讯录", "classification": "suspected_overreach"},
                {"kind": "permission", "permission": "位置", "classification": "suspected_overreach"},
            ],
            "slices": [],
        }
    ]

    report = score_mod.score_rows(labels, results)

    assert report["permissions"]["confirmed_fp"] == 1
    assert report["permissions"]["unknown_flagged"] == 0
    assert report["permissions"]["precision"] == 0.5
    assert report["permissions"]["false_discovery_proportion"] == 0.5
    assert report["permissions"]["false_positive_rate"] is None


def test_quote_check_requires_nonempty_quote_and_existing_slice():
    labels = [{"app": "quotes", "overreach": [], "annotation_complete": True}]
    results = [
        {
            "app": "quotes",
            "status": "ok",
            "engine": "mock",
            "slices": [{"slice_id": "S001", "text": "读取通讯录。"}],
            "findings": [
                {"quote": "读取通讯录", "slice_id": "S001"},
                {"quote": "", "slice_id": "S001"},
                {"quote": "不存在", "slice_id": "S999"},
            ],
        }
    ]

    report = score_mod.score_rows(labels, results)

    assert report["quotes"] == {"verified": 1, "total": 3, "accuracy": 1 / 3}


def test_run_batch_keeps_success_and_http_failure_records():
    rows = [
        {"app": "ok", "category": "拍摄美化", "text": "读取通讯录"},
        {"app": "bad", "category": "拍摄美化", "text": "读取位置"},
    ]

    def post(url, json, timeout):
        if json["app_name"] == "ok":
            return httpx.Response(
                200,
                json={
                    "engine": "Mock 规则模板（未接入大模型）",
                    "findings": [],
                    "slices": [],
                    "blocked_count": 0,
                    "elapsed_ms": 7,
                },
            )
        return httpx.Response(422, json={"detail": {"message": "模型失败"}})

    records = batch_mod.run_rows(rows, "http://test", post=post)

    assert [r["status"] for r in records] == ["ok", "error"]
    assert records[0]["engine"].startswith("Mock")
    assert records[0]["is_mock"] is True
    assert records[0]["server_elapsed_ms"] == 7
    assert records[0]["client_elapsed_ms"] >= 0
    assert records[1]["error"]["http_status"] == 422
    assert "模型失败" in records[1]["error"]["message"]


def test_run_batch_keeps_transport_failure_and_rejects_duplicates():
    rows = [{"app": "timeout", "category": "拍摄美化", "text": "x"}]

    def broken(*args, **kwargs):
        raise httpx.ConnectError("offline")

    record = batch_mod.run_rows(rows, "http://test", post=broken)[0]
    assert record["status"] == "error"
    assert record["error"]["kind"] == "transport"

    with pytest.raises(ValueError, match="重复 app"):
        batch_mod.run_rows(rows + rows, "http://test", post=broken)


@pytest.mark.parametrize(
    "payload, expected",
    [
        ([], "必须是 object"),
        ({}, "缺少 findings 数组"),
        ({"findings": {}, "slices": []}, "缺少 findings 数组"),
        ({"findings": [], "slices": ["bad"]}, "slices 每项必须是 object"),
        ({"findings": [{}], "slices": []}, "findings 每项缺少必要文本字段"),
        ({"findings": [], "slices": [{"slice_id": "S1"}]}, "slices 每项缺少必要文本字段"),
        ({"findings": [{"slice_id": "S1", "quote": "原文", "kind": "permission"}], "slices": []}, "permission/classification"),
        ({"findings": [{"slice_id": "S1", "quote": "原文", "kind": "risk_clause"}], "slices": []}, "clause_type"),
        ({"findings": [{"slice_id": "S1", "quote": "原文", "kind": "unknown"}], "slices": []}, "kind 无效"),
    ],
)
def test_run_batch_keeps_malformed_success_response_as_error(payload, expected):
    rows = [{"app": "invalid", "category": "拍摄美化", "text": "x"}]

    def post(*args, **kwargs):
        return httpx.Response(200, json=payload)

    record = batch_mod.run_rows(rows, "http://test", post=post)[0]

    assert record["status"] == "error"
    assert record["error"]["kind"] == "invalid_response"
    assert expected in record["error"]["message"]


def test_json_report_is_serializable():
    report = score_mod.score_rows(
        [{"app": "x", "overreach": [], "annotation_complete": True}],
        [{"app": "x", "status": "error", "error": {"message": "x"}}],
    )
    json.dumps(report, ensure_ascii=False)


def test_batch_to_score_preserves_unknown_engine():
    rows = [{"app": "unknown", "overreach": [], "annotation_complete": True}]
    def post(*args, **kwargs):
        return httpx.Response(200, json={"findings": [], "slices": [], "engine": None})
    records = batch_mod.run_rows(rows, "http://test", post=post)
    report = score_mod.score_rows(rows, records)
    assert report["engines"]["counts"] == {}
    assert report["engines"]["unknown_apps"] == ["unknown"]
    assert any("缺少 engine" in warning for warning in report["warnings"])


@pytest.mark.parametrize("blocked", [{"bad": 1}, True, -1, "1"])
def test_invalid_blocked_count_is_not_a_success(blocked):
    rows = [{"app": "invalid", "overreach": []}]
    payload = {"findings": [], "slices": [], "blocked_count": blocked}
    def post(*args, **kwargs):
        return httpx.Response(200, json=payload)
    record = batch_mod.run_rows(rows, "http://test", post=post)[0]
    assert record["status"] == "error"
    assert record["error"]["kind"] == "invalid_response"
    with pytest.raises(ValueError, match="blocked_count"):
        score_mod.score_rows(rows, [{"app": "invalid", "status": "ok", **payload}])
