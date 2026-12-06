"""统计与反馈：只存计数与反馈内容，不落盘用户提交。"""

from pathlib import Path

import time

from app import stats


def test_bump_and_snapshot(tmp_path: Path):
    p = tmp_path / "stats.json"
    stats.bump_review(blocked=2, findings=5, path=p)
    stats.bump_review(blocked=1, findings=3, path=p)
    s = stats.snapshot(path=p)
    assert s["total_reviews"] == 2
    assert s["total_blocked"] == 3
    assert s["total_findings"] == 8
    assert "first_at" in s and "last_at" in s


def test_daily_uv_dedup(tmp_path: Path):
    p = tmp_path / "stats.json"
    stats.bump_review(client_id="abc", path=p)
    stats.bump_review(client_id="abc", path=p)  # 同一匿名 ID 只计一次
    stats.bump_review(client_id="xyz", path=p)
    today = time.strftime("%Y-%m-%d")
    day = stats.snapshot(path=p)["daily"][today]
    assert day["reviews"] == 3
    assert len(day["uv_hashes"]) == 2  # 只存哈希，不存原始 ID
    assert all(len(h) == 16 for h in day["uv_hashes"])


def test_snapshot_missing_file(tmp_path: Path):
    s = stats.snapshot(path=tmp_path / "none.json")
    assert s["total_reviews"] == 0


def test_feedback_appends(tmp_path: Path):
    p = tmp_path / "feedback.jsonl"
    stats.save_feedback({"kind": "misreport", "slice_id": "S001"}, path=p)
    stats.save_feedback({"kind": "comment", "comment": "看不懂"}, path=p)
    lines = p.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2
    assert '"kind": "misreport"' in lines[0]
    assert '"ts"' in lines[0]
