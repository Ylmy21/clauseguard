"""试用统计与反馈收集（对应开题「统计独立用户数与检测次数、收集误报」）。

只存计数与反馈内容本身，不存 IP、不存用户提交的协议/截图。
单进程假设（uvicorn 默认）；将来多 worker 需换 Redis/DB。
"""

import json
import threading
import time
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
STATS_PATH = DATA_DIR / "stats.json"
FEEDBACK_PATH = DATA_DIR / "feedback.jsonl"
LOCK = threading.Lock()


def bump_review(blocked: int = 0, findings: int = 0, path: Path | None = None) -> dict:
    p = path or STATS_PATH
    with LOCK:
        cur: dict = {}
        if p.exists():
            try:
                cur = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                cur = {}
        cur["total_reviews"] = cur.get("total_reviews", 0) + 1
        cur["total_blocked"] = cur.get("total_blocked", 0) + blocked
        cur["total_findings"] = cur.get("total_findings", 0) + findings
        cur.setdefault("first_at", time.time())
        cur["last_at"] = time.time()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(cur, ensure_ascii=False), encoding="utf-8")
        return dict(cur)


def snapshot(path: Path | None = None) -> dict:
    p = path or STATS_PATH
    if not p.exists():
        return {"total_reviews": 0, "total_blocked": 0, "total_findings": 0}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {"total_reviews": 0, "total_blocked": 0, "total_findings": 0}


def save_feedback(item: dict, path: Path | None = None) -> None:
    p = path or FEEDBACK_PATH
    with LOCK:
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": time.time(), **item}, ensure_ascii=False) + "\n")
