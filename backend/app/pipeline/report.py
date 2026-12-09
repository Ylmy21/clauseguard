"""报告组装：三分类汇总、风险条款、关闭步骤、申请草稿（只起草，不代发）。"""

from collections import Counter

from ..schemas import Finding, Report, ReviewRequest, Slice

CLASS_LABEL = {
    "suspected_overreach": "疑似越权",
    "optional": "可选",
    "necessary": "必要",
}

WITHDRAW_DRAFT = """致{app}：

本人系贵方 App 用户。根据《中华人民共和国个人信息保护法》第十五条，本人现撤回
此前就贵方处理本人个人信息作出的同意。请停止基于该同意的个人信息处理活动，
并依法删除相关个人信息，同时告知处理结果。

用户姓名：＿＿＿＿　联系方式：＿＿＿＿
日期：＿＿年＿＿月＿＿日
"""

DELETE_DRAFT = """致{app}：

本人系贵方 App 用户。根据《中华人民共和国个人信息保护法》第四十七条，本人请求
贵方删除本人的个人信息（范围：＿＿＿＿，如账号资料、上传照片、位置记录等）。
请于法定期限内予以处理并告知结果。

用户姓名：＿＿＿＿　联系方式：＿＿＿＿
日期：＿＿年＿＿月＿＿日
"""


def build(
    findings: list[Finding],
    slices: list[Slice],
    req: ReviewRequest,
    elapsed_ms: int,
    blocked: int,
    perms: dict,
    failed_batches: int = 0,
    engine: str = "",
    masked_count: int = 0,
    category_hint: str = "",
    ocr_preview: str = "",
    highlight_keywords: list[str] | None = None,
) -> Report:
    # 相邻切片共享原句；保留一个可核验出处，避免重复卡片与计数。
    # 不同分类或解释仍保留，不能靠去重隐藏相互矛盾的判断。
    unique, seen = [], set()
    for finding in findings:
        key = (finding.kind, finding.permission, finding.clause_type,
               finding.classification, "".join(finding.quote.split()),
               finding.explanation, finding.consequence)
        if key not in seen:
            seen.add(key)
            unique.append(finding)
    findings = unique
    perm_findings = [f for f in findings if f.kind == "permission"]
    risk_findings = [f for f in findings if f.kind == "risk_clause"]

    for f in perm_findings:
        meta = (perms or {}).get(f.permission) or {}
        f.risk = meta.get("risk", "")
        f.ios_steps = meta.get("ios_steps", "")
        f.android_steps = meta.get("android_steps", "")

    counts = Counter(f.classification for f in perm_findings)
    app = req.app_name or "该 App"
    summary = (
        f"共切分 {len(slices)} 条条款：权限相关 {len(perm_findings)} 条"
        f"（疑似越权 {counts['suspected_overreach']}、可选 {counts['optional']}、"
        f"必要 {counts['necessary']}），风险条款提示 {len(risk_findings)} 条。"
        + (f"另有 {blocked} 条结论因引文无法与原文逐字核对而被拦截，未予展示。" if blocked else "")
        + (f"{failed_batches} 个批次模型判定失败，对应条款未评估。" if failed_batches else "")
    )
    return Report(
        app_name=req.app_name,
        app_category=req.app_category,
        summary=summary,
        findings=findings,
        blocked_count=blocked,
        engine=engine,
        masked_count=masked_count,
        category_hint=category_hint,
        ocr_preview=ocr_preview,
        highlight_keywords=highlight_keywords or [],
        elapsed_ms=elapsed_ms,
        input_chars=sum(len(s.text) for s in slices),
        slices=slices,
        drafts={
            "withdraw": WITHDRAW_DRAFT.format(app=app),
            "delete": DELETE_DRAFT.format(app=app),
        },
    )
