"""批量审查：读标注样本 → 调用本地 API → 输出 results.jsonl。

用法：
  python run_batch.py samples/labels.jsonl http://localhost:8000 -o results/results.jsonl
"""

import argparse
import json
from pathlib import Path

import httpx


def load_jsonl(path: str):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("labeled", help="标注样本 jsonl")
    ap.add_argument("base_url", nargs="?", default="http://localhost:8000")
    ap.add_argument("-o", "--out", default="results/results.jsonl")
    args = ap.parse_args()

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = load_jsonl(args.labeled)
    with open(out, "w", encoding="utf-8") as f:
        for r in rows:
            resp = httpx.post(
                args.base_url + "/api/review",
                json={
                    "mode": "text",
                    "text": r["text"],
                    "app_category": r.get("category", ""),
                    "app_name": r.get("app", ""),
                },
                timeout=300,
            )
            if resp.status_code != 200:
                print(f"[FAIL] {r['app']}: HTTP {resp.status_code} {resp.text[:200]}")
                continue
            rep = resp.json()
            rec = {
                "app": r["app"],
                "findings": rep.get("findings", []),
                "slices": rep.get("slices", []),
                "blocked_count": rep.get("blocked_count", 0),
                "elapsed_ms": rep.get("elapsed_ms", 0),
            }
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            print(f"[OK] {r['app']}: {len(rec['findings'])} findings, {rec['elapsed_ms']}ms")
    print(f"written -> {out}")


if __name__ == "__main__":
    main()
