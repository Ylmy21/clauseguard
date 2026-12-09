"""批量审查：每个输入都写一条成功或失败记录，供覆盖率与召回审计。"""

import argparse
import json
import time
from pathlib import Path

import httpx


def load_jsonl(path: str):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def _validate_unique(rows: list[dict]) -> None:
    seen = set()
    for i, row in enumerate(rows, 1):
        app = str(row.get("app", "")).strip()
        if not app:
            raise ValueError(f"输入第 {i} 行缺少 app")
        if app in seen:
            raise ValueError(f"输入存在重复 app：{app}")
        seen.add(app)


def _error_message(response) -> str:
    try:
        payload = response.json()
        detail = payload.get("detail", payload) if isinstance(payload, dict) else payload
        if isinstance(detail, dict):
            return str(detail.get("message") or detail.get("hint") or detail)
        return str(detail)
    except Exception:
        return str(getattr(response, "text", ""))[:500] or "无响应详情"


def _validate_report(report) -> None:
    if not isinstance(report, dict):
        raise ValueError("响应 JSON 必须是 object")
    blocked = report.get("blocked_count", 0)
    if type(blocked) is not int or blocked < 0:
        raise ValueError("响应 blocked_count 必须是非负整数")
    required_fields = {"findings": ("slice_id", "quote"), "slices": ("slice_id", "text")}
    for field, required in required_fields.items():
        value = report.get(field)
        if not isinstance(value, list):
            raise ValueError(f"响应缺少 {field} 数组")
        for item in value:
            if not isinstance(item, dict):
                raise ValueError(f"响应 {field} 每项必须是 object")
            if any(not isinstance(item.get(name), str) for name in required):
                raise ValueError(f"响应 {field} 每项缺少必要文本字段")
    for finding in report["findings"]:
        kind = finding.get("kind", "permission")
        if kind == "permission":
            permission = finding.get("permission")
            if not isinstance(permission, str) or not permission.strip() or finding.get("classification") not in {
                "necessary", "optional", "suspected_overreach"
            }:
                raise ValueError("响应权限结论缺少有效 permission/classification")
        elif kind == "risk_clause":
            clause_type = finding.get("clause_type")
            if not isinstance(clause_type, str) or not clause_type.strip():
                raise ValueError("响应风险结论缺少 clause_type")
        else:
            raise ValueError("响应结论 kind 无效")


def run_rows(rows: list[dict], base_url: str, post=httpx.post) -> list[dict]:
    _validate_unique(rows)
    records = []
    for row in rows:
        app = str(row["app"])
        started = time.perf_counter()
        try:
            response = post(
                base_url.rstrip("/") + "/api/review",
                json={
                    "mode": "text",
                    "text": row.get("text", ""),
                    "app_category": row.get("category", ""),
                    "app_name": app,
                },
                timeout=300,
            )
        except httpx.HTTPError as exc:
            records.append({
                "app": app, "status": "error",
                "client_elapsed_ms": int((time.perf_counter() - started) * 1000),
                "engine": None, "is_mock": None,
                "error": {"kind": "transport", "message": f"{type(exc).__name__}: {exc}"},
            })
            continue

        client_ms = int((time.perf_counter() - started) * 1000)
        if response.status_code != 200:
            records.append({
                "app": app, "status": "error", "client_elapsed_ms": client_ms,
                "engine": None, "is_mock": None,
                "error": {
                    "kind": "http", "http_status": response.status_code,
                    "message": _error_message(response),
                },
            })
            continue
        try:
            report = response.json()
            _validate_report(report)
        except Exception as exc:
            records.append({
                "app": app, "status": "error", "client_elapsed_ms": client_ms,
                "engine": None, "is_mock": None,
                "error": {"kind": "invalid_response", "message": f"{type(exc).__name__}: {exc}"},
            })
            continue
        engine = str(report.get("engine") or "").strip()
        records.append({
            "app": app, "status": "ok", "engine": engine or None,
            "is_mock": "mock" in engine.lower() if engine else None,
            "findings": report.get("findings", []),
            "slices": report.get("slices", []),
            "blocked_count": report.get("blocked_count", 0),
            "server_elapsed_ms": report.get("elapsed_ms"),
            "client_elapsed_ms": client_ms,
        })
    return records


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("labeled", help="标注样本 jsonl")
    ap.add_argument("base_url", nargs="?", default="http://localhost:8000")
    ap.add_argument("-o", "--out", default="results/results.jsonl")
    args = ap.parse_args()
    try:
        records = run_rows(load_jsonl(args.labeled), args.base_url)
    except ValueError as exc:
        ap.error(str(exc))

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        for record in records:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            if record["status"] == "ok":
                print(
                    f"[OK] {record['app']}: {len(record['findings'])} findings, "
                    f"server={record['server_elapsed_ms']}ms client={record['client_elapsed_ms']}ms, "
                    f"engine={record['engine'] or 'unknown'}"
                )
            else:
                print(f"[FAIL] {record['app']}: {record['error']['message']}")
    succeeded = sum(record["status"] == "ok" for record in records)
    print(f"written -> {out} ({succeeded}/{len(records)} succeeded; failures retained)")


if __name__ == "__main__":
    main()
