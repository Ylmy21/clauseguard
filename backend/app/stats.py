"""试用统计与反馈收集（对应开题「统计独立用户数与检测次数、收集误报」）。

隐私设计：不存 IP、不存用户提交内容。独立用户 = 前端匿名随机 ID 的按日哈希
去重（只存 SHA256 前 16 位，保留最近 30 天）。
单进程假设（uvicorn 默认）；将来多 worker 需换 Redis/DB。
"""

import hashlib
import json
import os
import threading
import time
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
STATS_PATH = DATA_DIR / "stats.json"
FEEDBACK_PATH = DATA_DIR / "feedback.jsonl"
LOCK = threading.Lock()
KEEP_DAYS = 30


def _today() -> str:
    return time.strftime("%Y-%m-%d")


def _prune_daily(daily: dict) -> None:
    if len(daily) <= KEEP_DAYS:
        return
    for day in sorted(daily)[: len(daily) - KEEP_DAYS]:
        daily.pop(day, None)


def bump_review(
    blocked: int = 0,
    findings: int = 0,
    client_id: str | None = None,
    category: str = "",
    masked: int = 0,
    path: Path | None = None,
) -> dict:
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
        cur["total_masked"] = cur.get("total_masked", 0) + masked
        if category:
            cats = cur.setdefault("categories", {})
            cats[category] = cats.get(category, 0) + 1
        cur.setdefault("first_at", time.time())
        cur["last_at"] = time.time()
        # 按日去重的独立用户（匿名 ID 哈希）
        daily = cur.setdefault("daily", {})
        day = daily.setdefault(_today(), {"reviews": 0, "uv_hashes": []})
        day["reviews"] += 1
        if client_id:
            h = hashlib.sha256(client_id.encode("utf-8")).hexdigest()[:16]
            if h not in day["uv_hashes"]:
                day["uv_hashes"].append(h)
        _prune_daily(daily)
        p.parent.mkdir(parents=True, exist_ok=True)
        # 原子写：先写临时文件再替换，服务中途被杀不会损坏统计历史
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(cur, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, p)
        return dict(cur)


def total_uv(snap: dict | None = None) -> int:
    """累计独立用户数（全周期按日去重之和——保守口径，跨日同人会重复计）。"""
    s = snap if snap is not None else snapshot()
    return sum(len(d.get("uv_hashes", [])) for d in (s.get("daily") or {}).values())


def snapshot(path: Path | None = None) -> dict:
    p = path or STATS_PATH
    if not p.exists():
        return {"total_reviews": 0, "total_blocked": 0, "total_findings": 0, "daily": {}}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {"total_reviews": 0, "total_blocked": 0, "total_findings": 0, "daily": {}}


def load_feedback(path: Path | None = None, limit: int = 50) -> list[dict]:
    p = path or FEEDBACK_PATH
    if not p.exists():
        return []
    rows = []
    for line in reversed(p.read_text(encoding="utf-8").splitlines()):
        if line.strip():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                pass
        if len(rows) >= limit:
            break
    return rows


def capture_summary(path: Path | None = None) -> dict:
    """调优留存概况：按天行数与体积（内容不读，只数行）。"""
    cap_dir = path or (DATA_DIR / "captures")
    days = {}
    total_bytes = 0
    for f in sorted(cap_dir.glob("*.jsonl")) if cap_dir.exists() else []:
        n = sum(1 for _ in f.open(encoding="utf-8"))
        days[f.stem] = n
        total_bytes += f.stat().st_size
    return {"days": days, "total_rows": sum(days.values()), "total_kb": round(total_bytes / 1024)}


def load_captures(limit: int = 30, cap_dir: Path | None = None) -> list[dict]:
    """最近 N 次审查的明细（脱敏后内容，供管理面板展示）。

    返回摘要 + findings 全量（不含切片全文，控制体积）。
    """
    d = cap_dir or (DATA_DIR / "captures")
    rows: list[dict] = []
    if not d.exists():
        return rows
    for f in sorted(d.glob("*.jsonl"), reverse=True):
        lines = f.read_text(encoding="utf-8").splitlines()
        for line in reversed(lines):
            if len(rows) >= limit:
                return rows
            if not line.strip():
                continue
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            rows.append({
                "ts": r.get("ts"),
                "app_category": r.get("app_category"),
                "mode": r.get("mode"),
                "engine": r.get("engine"),
                "elapsed_ms": r.get("elapsed_ms"),
                "blocked_count": r.get("blocked_count"),
                "masked_count": r.get("masked_count"),
                "slice_count": len(r.get("slices") or []),
                "findings": r.get("findings") or [],
            })
    return rows


def save_feedback(item: dict, path: Path | None = None) -> None:
    p = path or FEEDBACK_PATH
    with LOCK:
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": time.time(), **item}, ensure_ascii=False) + "\n")
