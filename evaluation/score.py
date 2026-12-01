"""评分：召回率 / 误报率 / 引用准确率（独立复核，不信任服务端已做的核验）。

用法：
  python score.py samples/labels.jsonl results/results.jsonl

labeled.jsonl 每行：{"app": "...", "overreach": ["通讯录", ...], ...}
results.jsonl 每行：run_batch.py 的输出（含 findings 与 slices）。
"""

import argparse
import json


def load_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def norm(s: str) -> str:
    return "".join(s.split())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("labeled")
    ap.add_argument("results")
    args = ap.parse_args()
    labeled = {r["app"]: r for r in load_jsonl(args.labeled)}
    results = {r["app"]: r for r in load_jsonl(args.results)}

    tp = fn = fp = 0
    quote_ok = quote_total = 0
    blocked_total = 0
    per_app = []

    for app, lab in labeled.items():
        res = results.get(app)
        if not res:
            per_app.append((app, "缺失结果", 0, 0))
            continue
        flagged = {f["permission"] for f in res.get("findings", [])
                   if f["classification"] == "suspected_overreach"}
        truth = set(lab.get("overreach", []))
        tp += len(flagged & truth)
        fn += len(truth - flagged)
        fp += len(flagged - truth)
        blocked_total += res.get("blocked_count", 0)

        smap = {s["slice_id"]: s["text"] for s in res.get("slices", [])}
        for f in res.get("findings", []):
            quote_total += 1
            if norm(f.get("quote", "")) in norm(smap.get(f.get("slice_id", ""), "")):
                quote_ok += 1
        per_app.append((app, f"召回 {len(flagged & truth)}/{len(truth)}", len(flagged), res.get("elapsed_ms", 0)))

    def ratio(a, b):
        return f"{a / b:.1%}" if b else "n/a"

    print(f"{'App':<14}结果\t\t命中\t耗时")
    for row in per_app:
        print(f"{row[0]:<14}{row[1]}\t{row[2]}\t{row[3]}ms")
    print("-" * 50)
    print(f"召回率（违规权限命中比例）: {ratio(tp, tp + fn)}  (tp={tp}, fn={fn})")
    print(f"误报率（被判疑似越权但标注为正常）: {ratio(fp, tp + fp)}  (fp={fp})")
    print(f"引用准确率（独立逐字复核）: {ratio(quote_ok, quote_total)}")
    print(f"服务端拦截数（引文无法核验）: {blocked_total}")


if __name__ == "__main__":
    main()
