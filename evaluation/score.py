"""可审计评分：覆盖率、权限召回/精确率与引用逐字复核。

用法：
  python score.py samples/labels.jsonl results/results.jsonl
  python score.py samples/labels.jsonl results/results.jsonl --json-out results/score.json

只有 ``annotation_complete: true`` 或 ``normal_permissions`` 明确标注的权限，
才能计为误报；未知权限不会被擅自当作正常权限。
"""

import argparse
import json
from pathlib import Path


def load_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def norm(s: str) -> str:
    return "".join(str(s or "").split())


def _index_unique(rows: list[dict], source: str) -> dict[str, dict]:
    indexed = {}
    for i, row in enumerate(rows, 1):
        app = str(row.get("app", "")).strip()
        if not app:
            raise ValueError(f"{source} 第 {i} 行缺少 app")
        if app in indexed:
            raise ValueError(f"{source} 存在重复 app：{app}")
        indexed[app] = row
    return indexed


def _ratio(numerator: int, denominator: int):
    return numerator / denominator if denominator else None


def _is_ok(result: dict | None) -> bool:
    if not result:
        return False
    return result.get("status", "ok") == "ok"


def _quote_counts(result: dict) -> tuple[int, int]:
    slices = {
        str(s.get("slice_id", "")): str(s.get("text", ""))
        for s in result.get("slices", [])
        if isinstance(s, dict)
    }
    verified = total = 0
    for finding in result.get("findings", []):
        total += 1
        if not isinstance(finding, dict):
            continue
        quote = norm(finding.get("quote", ""))
        source = norm(slices.get(str(finding.get("slice_id", "")), ""))
        if quote and source and quote in source:
            verified += 1
    return verified, total


def score_rows(labeled_rows: list[dict], result_rows: list[dict]) -> dict:
    labels = _index_unique(labeled_rows, "标注文件")
    results = _index_unique(result_rows, "结果文件")
    unfinished = [app for app, row in labels.items() if str(row.get("todo", "")).strip()]
    if unfinished:
        raise ValueError("以下样本尚未完成标注，拒绝评分：" + "、".join(unfinished))

    tp = fn = confirmed_fp = unknown_flagged = 0
    quote_ok = quote_total = blocked_total = 0
    succeeded = failed = missing = 0
    successful_truth = total_truth = 0
    engine_counts: dict[str, int] = {}
    mock_apps: list[str] = []
    unknown_engine_apps: list[str] = []
    per_app = []

    for app, label in labels.items():
        truth = {str(x) for x in label.get("overreach", []) if str(x)}
        normal = {str(x) for x in label.get("normal_permissions", []) if str(x)}
        complete = label.get("annotation_complete") is True
        total_truth += len(truth)
        result = results.get(app)

        if result is None:
            missing += 1
            fn += len(truth)
            per_app.append({
                "app": app, "status": "missing", "truth": sorted(truth),
                "flagged": [], "tp": 0, "fn": len(truth),
                "confirmed_fp": 0, "unknown_flagged": 0,
            })
            continue
        if not _is_ok(result):
            failed += 1
            fn += len(truth)
            per_app.append({
                "app": app, "status": "error", "truth": sorted(truth),
                "flagged": [], "tp": 0, "fn": len(truth),
                "confirmed_fp": 0, "unknown_flagged": 0,
                "error": result.get("error", {}),
            })
            continue

        succeeded += 1
        successful_truth += len(truth)
        findings = [f for f in result.get("findings", []) if isinstance(f, dict)]
        flagged = {
            str(f.get("permission", ""))
            for f in findings
            if f.get("kind", "permission") == "permission"
            and f.get("classification") == "suspected_overreach"
            and str(f.get("permission", ""))
        }
        app_tp = flagged & truth
        app_fn = truth - flagged
        extra = flagged - truth
        app_fp = extra if complete else extra & normal
        app_unknown = extra - app_fp
        tp += len(app_tp)
        fn += len(app_fn)
        confirmed_fp += len(app_fp)
        unknown_flagged += len(app_unknown)
        ok, total = _quote_counts(result)
        quote_ok += ok
        quote_total += total
        blocked = result.get("blocked_count", 0)
        if type(blocked) is not int or blocked < 0:
            raise ValueError(f"{app} 的 blocked_count 必须是非负整数")
        blocked_total += blocked

        engine = str(result.get("engine") or "").strip()
        if engine:
            engine_counts[engine] = engine_counts.get(engine, 0) + 1
            if result.get("is_mock") is True or "mock" in engine.lower():
                mock_apps.append(app)
        else:
            unknown_engine_apps.append(app)
        per_app.append({
            "app": app, "status": "ok", "truth": sorted(truth),
            "flagged": sorted(flagged), "tp": len(app_tp), "fn": len(app_fn),
            "confirmed_fp": len(app_fp), "unknown_flagged": len(app_unknown),
            "quote_verified": ok, "quote_total": total,
            "engine": engine or None,
            "server_elapsed_ms": result.get("server_elapsed_ms", result.get("elapsed_ms")),
            "client_elapsed_ms": result.get("client_elapsed_ms"),
        })

    precision_evaluable = unknown_flagged == 0
    precision = _ratio(tp, tp + confirmed_fp) if precision_evaluable else None
    false_discovery = _ratio(confirmed_fp, tp + confirmed_fp) if precision_evaluable else None
    extra_results = sorted(set(results) - set(labels))
    warnings = []
    if unknown_flagged:
        warnings.append(
            f"有 {unknown_flagged} 个额外命中缺少正常/完整标注，precision 与误报占比不报告。"
        )
    if mock_apps:
        warnings.append("结果包含 Mock 引擎，不代表真模型效果。")
    if unknown_engine_apps:
        warnings.append("部分成功结果缺少 engine，无法确认判定引擎。")
    if len(engine_counts) > 1:
        warnings.append("结果混用了多个判定引擎，不宜作为单一配置的效果结论。")
    if extra_results:
        warnings.append("结果文件含未参与评分的额外 App：" + "、".join(extra_results))

    total_apps = len(labels)
    return {
        "schema_version": 1,
        "requests": {
            "total": total_apps, "succeeded": succeeded, "failed": failed, "missing": missing,
            "success_rate": _ratio(succeeded, total_apps),
        },
        "coverage": {
            "successful_apps": _ratio(succeeded, total_apps),
            "ground_truth_permissions_with_successful_result": _ratio(successful_truth, total_truth),
        },
        "permissions": {
            "tp": tp, "fn": fn, "confirmed_fp": confirmed_fp,
            "unknown_flagged": unknown_flagged,
            "recall": _ratio(tp, tp + fn),
            "precision": precision,
            "false_discovery_proportion": false_discovery,
            "false_positive_rate": None,
        },
        "quotes": {
            "verified": quote_ok, "total": quote_total,
            "accuracy": _ratio(quote_ok, quote_total),
        },
        "blocked_total": blocked_total,
        "engines": {
            "counts": engine_counts,
            "mixed": len(engine_counts) > 1,
            "mock_apps": mock_apps,
            "unknown_apps": unknown_engine_apps,
        },
        "unmatched_result_apps": extra_results,
        "warnings": warnings,
        "per_app": per_app,
    }


def _percent(value) -> str:
    return f"{value:.1%}" if value is not None else "n/a"


def format_report(report: dict) -> str:
    req = report["requests"]
    perms = report["permissions"]
    quotes = report["quotes"]
    lines = [
        f"请求成功率: {_percent(req['success_rate'])} "
        f"({req['succeeded']}/{req['total']}，失败 {req['failed']}，缺失 {req['missing']})",
        "标注真值覆盖（有成功结果）: "
        + _percent(report["coverage"]["ground_truth_permissions_with_successful_result"]),
        f"召回率: {_percent(perms['recall'])} (tp={perms['tp']}, fn={perms['fn']})",
        f"Precision: {_percent(perms['precision'])} "
        f"(confirmed_fp={perms['confirmed_fp']}, unknown={perms['unknown_flagged']})",
        "误报占比 FP/(TP+FP): " + _percent(perms["false_discovery_proportion"]),
        "统计学 FPR FP/(FP+TN): n/a（当前标注未枚举全部正常权限机会）",
        f"引用逐字复核: {_percent(quotes['accuracy'])} "
        f"({quotes['verified']}/{quotes['total']})",
        f"服务端拦截数: {report['blocked_total']}",
    ]
    if report["warnings"]:
        lines.append("注意：")
        lines.extend("- " + warning for warning in report["warnings"])
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("labeled")
    ap.add_argument("results")
    ap.add_argument("--json", action="store_true", help="仅输出 JSON 报告")
    ap.add_argument("--json-out", help="另存完整 JSON 报告")
    args = ap.parse_args()
    try:
        report = score_rows(load_jsonl(args.labeled), load_jsonl(args.results))
    except ValueError as exc:
        ap.error(str(exc))
    if args.json_out:
        path = Path(args.json_out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(format_report(report))


if __name__ == "__main__":
    main()
