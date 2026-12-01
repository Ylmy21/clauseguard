"""压力测试：超长协议（默认约 5 万字）下的切片数、结论数与端到端耗时。

用法：
  python stress_test.py http://localhost:8000 --chars 50000
开题口径：从提交到看懂主要风险目标 < 30 秒。
"""

import argparse
import time

import httpx

BASE_TEXT = (
    "我们可能将你的设备信息与第三方 SDK 共享用于广告推荐。"
    "你上传的照片可能用于模型训练以改进服务。"
    "会员服务到期后将自动续费。"
    "为提供基础服务，我们需要收集你的注册手机号。"
)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("base_url", nargs="?", default="http://localhost:8000")
    ap.add_argument("--chars", type=int, default=50000)
    args = ap.parse_args()

    text = (BASE_TEXT * (args.chars // len(BASE_TEXT) + 1))[: args.chars]
    t0 = time.perf_counter()
    resp = httpx.post(
        args.base_url + "/api/review",
        json={"mode": "text", "text": text, "app_category": "拍摄美化", "app_name": "压测"},
        timeout=600,
    )
    client_s = time.perf_counter() - t0
    if resp.status_code != 200:
        print(f"FAIL: HTTP {resp.status_code} {resp.text[:300]}")
        raise SystemExit(1)
    rep = resp.json()
    print(f"输入 {len(text)} 字 → 切片 {len(rep['slices'])} 条，结论 {len(rep['findings'])} 条，"
          f"拦截 {rep['blocked_count']} 条")
    print(f"服务端耗时 {rep['elapsed_ms']/1000:.1f}s，端到端 {client_s:.1f}s")
    if client_s > 30:
        print("⚠ 超过 30 秒目标，需要优化（候选：切片预筛、LLM 批量判定、并行调用）")


if __name__ == "__main__":
    main()
