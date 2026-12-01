"""审查流水线总装：输入 → 抓取/OCR → 脱敏 → 切片 → 规则命中 → LLM 判定
→ 引文核验 → 报告 → 外发残留门禁。

顺序约束：脱敏在任何内容进入切片/LLM/报告之前；残留门禁在报告离开服务端之前。
"""

import base64
import time

from ..core.config import Settings
from ..errors import PipelineError, RedactionLeak
from ..schemas import Report, ReviewRequest
from . import desensitize, fetcher, llm, ocr, report, rules, splitter, verify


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
        text = ocr.extract_text(image_bytes, settings.ocr_backend)
    else:
        text = req.text or ""
        if not text.strip():
            raise PipelineError("缺少协议文本", hint="请粘贴协议全文。")

    # 2) 脱敏（仅内存）
    text, masked_entities = desensitize.desensitize(text)

    # 3) 切片 + 规则命中
    slices = splitter.split_clauses(text)
    if not slices:
        raise PipelineError("未切分出有效条款", hint="提交的内容可能是图片但识别为空，请改用粘贴文本。")
    perms = rules.load_permissions()
    cats = rules.load_categories()
    category_info = {"label": req.app_category, **(cats.get(req.app_category) or {})}

    # 4) LLM 判定（多供应商适配）
    findings = llm.get_llm(settings).judge(rules.find_candidates(slices, perms), category_info, perms)

    # 5) 引文核验：逐字匹配，不匹配 → 拦截
    slice_map = {s.slice_id: s for s in slices}
    verified, blocked = [], 0
    for f in findings:
        st = slice_map.get(f.slice_id)
        if st and verify.verify_finding(f.quote, st.text):
            verified.append(f)
        else:
            blocked += 1

    # 6) 组装报告（含关闭步骤与申请草稿）
    rep = report.build(
        verified, slices, req, int((time.perf_counter() - t0) * 1000), blocked, perms
    )

    # 7) 外发残留门禁：报告全文不得含被脱敏的原始值
    leak = desensitize.contains_any(rep.model_dump_json(), masked_entities)
    if leak:
        raise RedactionLeak(f"外发内容中检出 {len(leak)} 处未脱敏个人信息，已阻断")

    return rep
