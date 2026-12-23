"""内测调优分析：读 backend/data/captures/*.jsonl + feedback.jsonl，
输出误报聚集、拦截率、耗时分位——直接指导规则与 prompt 迭代。

用法：python analyze_captures.py [captures目录]（默认 ../backend/data/captures）
"""

import json
import sys
from collections import Counter
from pathlib import Path


def load_jsonl_dir(d: Path) -> list[dict]:
    rows = []
    for f in sorted(d.glob("*.jsonl")):
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    return rows


def pct(vals: list[float], p: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    return s[min(len(s) - 1, int(len(s) * p))]


def main():
    cap_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent.parent / "backend" / "data" / "captures"
    fb_path = cap_dir.parent / "feedback.jsonl"
    rows = load_jsonl_dir(cap_dir)
    if not rows:
        print("无留存数据（需 EVAL_CAPTURE=1 运行一段时间）")
        return

    print(f"=== 审查留存 {len(rows)} 条 ===")
    perm_cnt, risk_cnt, cls_cnt = Counter(), Counter(), Counter()
    elapsed, blocked_total, findings_total = [], 0, 0
    cat_cnt = Counter()
    for r in rows:
        for f in r.get("findings", []):
            if f.get("kind") == "permission":
                perm_cnt[f["permission"]] += 1
                cls_cnt[f.get("classification")] += 1
            else:
                risk_cnt[f.get("clause_type")] += 1
        elapsed.append(r.get("elapsed_ms", 0))
        blocked_total += r.get("blocked_count", 0)
        findings_total += len(r.get("findings", []))
        cat_cnt[r.get("app_category", "?")] += 1

    print(f"累计结论 {findings_total} 条（拦截 {blocked_total}，拦截率 "
          f"{blocked_total / max(findings_total + blocked_total, 1):.1%}）")
    masked_rows = [r for r in rows if r.get("masked_count")]
    if masked_rows:
        types = Counter()
        for r in masked_rows:
            types.update(r.get("masked_types") or {})
        print(f"含脱敏替换的审查 {len(masked_rows)}/{len(rows)}：{dict(types)}")
        print("（误报分析时若高误报样本集中于含脱敏替换的审查，优先在合成样本上回归脱敏规则）")
    print(f"耗时：中位 {pct(elapsed, 0.5)/1000:.1f}s · P90 {pct(elapsed, 0.9)/1000:.1f}s · "
          f"最大 {max(elapsed)/1000:.1f}s")
    print(f"审查类别分布：{dict(cat_cnt.most_common(5))}")
    print(f"权限结论分布：{dict(perm_cnt.most_common(8))}")
    print(f"三分类分布：{dict(cls_cnt)}")
    print(f"风险条款分布：{dict(risk_cnt)}")

    # 结合误报反馈：找误报聚集的权限
    if fb_path.exists():
        mis = Counter()
        for line in fb_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                fb = json.loads(line)
            except json.JSONDecodeError:
                continue
            if fb.get("kind") == "misreport" and fb.get("permission"):
                mis[fb["permission"]] += 1
        if mis:
            print(f"\n=== 用户上报误报（重点迭代对象） ===")
            for perm, n in mis.most_common():
                total = perm_cnt.get(perm, 0)
                print(f"  {perm}: 被上报 {n} 次 / 共判 {total} 条"
                      f"（上报率 {n / max(total, 1):.0%}）")
            print("迭代建议：上报率高的权限 → 检查词表误命中 / 必要性映射 / prompt 判据，")
            print("对照 captures 里对应切片逐条人审后改 rules 或 categories 映射。")


if __name__ == "__main__":
    main()
