"""审查流水线总装：输入 → 抓取/OCR → 脱敏 → 切片 → 规则命中 → LLM 判定
→ 引文核验 → 报告 → 外发残留门禁。

顺序约束：脱敏在任何内容进入切片/LLM/报告之前；残留门禁在报告离开服务端之前。
两类结论：
  - permission（权限必要性）：规则命中候选 → LLM 判定 → 引文核验
  - risk_clause（风险条款：自动续费/第三方共享/AI 训练/免责/未成年人）：确定性规则，不经 LLM
"""

import base64
import logging
import time

from ..core.config import Settings
from ..errors import PipelineError, RedactionLeak
from ..schemas import Report, ReviewRequest
from . import desensitize, fetcher, llm, ocr, report, risk_clauses, rules, splitter, verify

log = logging.getLogger("clauseguard.pipeline")

MAX_TEXT_CHARS = 200_000  # 约 20 万字，超出建议分段
MAX_IMAGE_BYTES = 10 * 1024 * 1024


def run_review(req: ReviewRequest, settings: Settings) -> Report:
    t0 = time.perf_counter()

    # 1) 取文本
    if req.mode == "url":
        if not req.url:
            raise PipelineError("缺少 URL", hint="请填写协议链接，或改用粘贴文本。")
        text = fetcher.fetch(req.url, settings.fetch_timeout, settings.fetch_interval)
    elif req.mode == "image":
        if not req.image_base64:
            raise PipelineError("缺少截图", hint="请上传协议截图（PNG/JPG）。")
        try:
            image_bytes = base64.b64decode(req.image_base64)
        except Exception as e:
            raise PipelineError(f"截图解码失败：{e}", hint="请重新上传 PNG 或 JPG 格式截图。")
        if len(image_bytes) > MAX_IMAGE_BYTES:
            raise PipelineError("截图过大", hint="请上传 10MB 以内的截图，或改用粘贴文本。")
        text = ocr.extract_text(image_bytes, settings.ocr_backend)
    else:
        text = req.text or ""
        if not text.strip():
            raise PipelineError("缺少协议文本", hint="请粘贴协议全文。")
    if len(text) > MAX_TEXT_CHARS:
        raise PipelineError(
            f"文本过长（{len(text)} 字符）", hint=f"单次最多 {MAX_TEXT_CHARS} 字符，请分段提交。"
        )

    # 2) 脱敏（仅内存）
    text, masked_entities = desensitize.desensitize(text)

    # 3) 切片 + 规则命中
    slices = splitter.split_clauses(text)
    if not slices:
        raise PipelineError("未切分出有效条款", hint="提交的内容可能是图片但识别为空，请改用粘贴文本。")
    perms = rules.load_permissions()
    cats = rules.load_categories()
    category_info = {
        "label": req.app_category,
        "known": req.app_category in cats,
        **(cats.get(req.app_category) or {}),
    }
    candidates = rules.find_candidates(slices, perms)
    log.info(
        "stage=input mode=%s chars=%d masked=%d slices=%d candidates=%d category=%s known=%s",
        req.mode, len(text), len(masked_entities), len(slices), len(candidates),
        req.app_category, category_info["known"],
    )

    # 4) 判定：LLM（权限必要性）+ 确定性规则（风险条款）
    t_llm = time.perf_counter()
    findings = llm.get_llm(settings).judge(candidates, category_info, perms)
    llm_ms = int((time.perf_counter() - t_llm) * 1000)
    findings += risk_clauses.find(slices)

    # 5) 引文核验：逐字匹配，不匹配 → 拦截
    slice_map = {s.slice_id: s for s in slices}
    verified, blocked = [], 0
    for f in findings:
        st = slice_map.get(f.slice_id)
        if st and verify.verify_finding(f.quote, st.text):
            verified.append(f)
        else:
            blocked += 1
            log.warning("引文核验未通过，已拦截 kind=%s slice=%s quote=%.60s", f.kind, f.slice_id, f.quote)
    log.info(
        "stage=judge provider=%s llm_ms=%d findings=%d verified=%d blocked=%d",
        settings.llm_provider, llm_ms, len(findings), len(verified), blocked,
    )

    # 6) 组装报告（含关闭步骤与申请草稿）
    rep = report.build(
        verified, slices, req, int((time.perf_counter() - t0) * 1000), blocked, perms
    )

    # 7) 外发残留门禁：报告全文不得含被脱敏的原始值
    leak = desensitize.contains_any(rep.model_dump_json(), masked_entities)
    if leak:
        raise RedactionLeak(f"外发内容中检出 {len(leak)} 处未脱敏个人信息，已阻断")

    return rep
