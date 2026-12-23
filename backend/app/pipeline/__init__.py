"""审查流水线总装：输入 → 抓取/OCR → 脱敏 → 切片 → 规则命中 → LLM 判定
→ 引文核验（失败重检）→ 报告 → 外发残留门禁。

顺序约束：脱敏在任何内容进入切片/LLM/报告之前；残留门禁在报告离开服务端之前。
两类结论：
  - permission（权限必要性）：规则命中候选 → LLM 分批判定 → 引文核验
  - risk_clause（风险条款：自动续费/第三方共享/AI 训练/免责/未成年人）：确定性规则，不经 LLM
"""

import base64
import logging
import time
from collections import Counter
from pathlib import Path

from ..core.config import Settings
from ..errors import PipelineError, RedactionLeak
from ..schemas import Report, ReviewRequest
from . import desensitize, fetcher, llm, ocr, report, risk_clauses, rules, splitter, verify

log = logging.getLogger("clauseguard.pipeline")

MAX_TEXT_CHARS = 200_000  # 约 20 万字，超出建议分段
MAX_IMAGE_BYTES = 10 * 1024 * 1024
CHAT_FEATURE_LIMIT = 2  # 聊天时间戳 ≥2 判定混入聊天窗口，整体拒绝


def run_review(req: ReviewRequest, settings: Settings) -> Report:
    t0 = time.perf_counter()
    note_suffix = ""

    # 1) 取文本
    if req.mode == "url":
        if not req.url:
            raise PipelineError("缺少 URL", hint="请填写协议链接，或改用粘贴文本。")
        text = fetcher.fetch(req.url, settings.fetch_timeout, settings.fetch_interval)
        # 展开式/交互式页面（JS 动态加载，如按游戏名选择的 SDK 清单页）：
        # 静态抓取只有壳，明确引导粘贴而不是给出空报告
        if len(text) < 500:
            raise PipelineError(
                f"该链接只能抓到 {len(text)} 字（疑似需要点击展开/选择后动态加载的页面）",
                hint="请在浏览器打开该页面，展开或选择对应内容后，全选复制正文粘贴提交。"
                "（渲染抓取支持已在开发计划中）",
            )
    elif req.mode == "image":
        if not req.image_base64:
            raise PipelineError("缺少截图", hint="请上传协议截图（PNG/JPG）。")
        try:
            image_bytes = base64.b64decode(req.image_base64)
        except Exception as e:
            raise PipelineError(f"截图解码失败：{e}", hint="请重新上传 PNG 或 JPG 格式截图。")
        if len(image_bytes) > MAX_IMAGE_BYTES:
            raise PipelineError("截图过大", hint="请上传 10MB 以内的截图，或改用粘贴文本。")
        text, ocr_meta = ocr.extract_text(image_bytes, settings.ocr_backend)
        ocr_dropped = ocr_meta.get("dropped", 0)
        if ocr_dropped:
            log.info("stage=ocr auto_crop_dropped=%d 行（自动聚焦主体文本区域）", ocr_dropped)
            note_suffix = f"本次截图自动聚焦了主要文本区域，忽略了 {ocr_dropped} 行离群内容（红框标注，可在下方预览核对）。"
        try:
            ocr_preview = ocr.render_preview(image_bytes, ocr_meta)  # 所见即所审：回显识别区域
        except Exception as e:  # 回显失败不影响审查
            log.warning("识别区域回显失败：%s", e)
            ocr_preview = ""
    else:
        text = req.text or ""
        if not text.strip():
            raise PipelineError("缺少协议文本", hint="请粘贴协议全文。")
    if len(text) > MAX_TEXT_CHARS:
        raise PipelineError(
            f"文本过长（{len(text)} 字符）", hint=f"单次最多 {MAX_TEXT_CHARS} 字符，请分段提交。"
        )

    # 聊天界面检测：截图误含微信/聊天窗口时分级处理——
    # ≥2 处时间特征整体拒绝（句中散落人名无法靠规则全部脱净）；
    # 恰 1 处不阻断但报告警示（裁剪框内常无时间戳，信号不足时靠透明提示）
    chat_score = desensitize.count_chat_features(text)
    if chat_score >= CHAT_FEATURE_LIMIT:
        raise PipelineError(
            "提交内容疑似包含聊天窗口（检测到群名/联系人/消息时间等特征）",
            hint="截图可能截到了微信等聊天界面。请只截取协议文本区域后重新上传，"
            "或改用粘贴文本。你的截图不会被保存。",
        )
    if chat_score == 1:
        note_suffix += "注意：检测到 1 处聊天时间特征，提交内容可能混有非协议文本（如聊天窗口），请核对切片列表。"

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

    # 4) 判定：LLM 分批（权限必要性）+ 确定性规则（风险条款）
    t_llm = time.perf_counter()
    model = llm.get_llm(settings)
    perm_findings, failed_batches = model.judge(candidates, category_info, perms)
    llm_ms = int((time.perf_counter() - t_llm) * 1000)
    if failed_batches and not perm_findings and candidates:
        raise PipelineError(
            "模型输出无法解析为 JSON（全部批次失败）",
            hint="请重试；若反复出现，换 LLM_PROVIDER/更大模型，或查看服务端日志。",
        )
    findings = perm_findings + risk_clauses.find(slices)

    # 5) 引文核验：逐字匹配；失败的重检一次（对应开题「不匹配就重检」），仍失败才拦截
    slice_map = {s.slice_id: s for s in slices}
    cand_map = {(c.slice.slice_id, c.permission): c for c in candidates}
    verified, blocked, recovered = [], 0, 0
    for f in findings:
        st = slice_map.get(f.slice_id)
        if st and verify.verify_finding(f.quote, st.text):
            verified.append(f)
            continue
        log.warning("引文核验未通过 kind=%s slice=%s quote=%.60s", f.kind, f.slice_id, f.quote)
        fixed = None
        if f.kind == "permission":
            c = cand_map.get((f.slice_id, f.permission))
            if c:
                retry_findings, _ = model.judge([c], category_info, perms)
                for nf in retry_findings:
                    nst = slice_map.get(nf.slice_id)
                    if nst and verify.verify_finding(nf.quote, nst.text):
                        fixed = nf
                        break
        if fixed:
            recovered += 1
            log.info("重检成功 slice=%s permission=%s", f.slice_id, f.permission)
            verified.append(fixed)
        else:
            blocked += 1
    log.info(
        "stage=judge provider=%s llm_ms=%d findings=%d verified=%d blocked=%d recovered=%d failed_batches=%d",
        settings.llm_provider, llm_ms, len(findings), len(verified), blocked, recovered, failed_batches,
    )

    # 6) 组装报告（含关闭步骤与申请草稿）
    if isinstance(model, llm.MockLLM):
        engine = "Mock 规则模板（未接入大模型）"
    else:
        engine = f"{settings.llm_provider}/{getattr(model, 'model', '')}"
    # 类别不符提示：所选类别与文本特征差异大时提醒（防用户选错类别导致基准错误）
    hint = ""
    best, score = rules.detect_category(text)
    if best and best != req.app_category:
        hint = f"文本特征更像「{best}」类（命中 {score} 个特征词）。当前按「{req.app_category}」的必要信息范围审查，若类别有误请重新选择。"
    # 命中权限与风险条款的关键词平铺（切片展示加粗用）
    hit_perms = {f.permission for f in verified if f.kind == "permission"}
    hit_risks = {f.clause_type for f in verified if f.kind == "risk_clause"}
    keywords = sorted({
        kw
        for perm, meta in (perms or {}).items()
        if perm in hit_perms
        for kw in (meta or {}).get("keywords", [])
    } | {
        kw
        for ctype, meta in (risk_clauses.load() or {}).items()
        if ctype in hit_risks
        for kw in (meta or {}).get("keywords", [])
    })
    rep = report.build(
        verified, slices, req, int((time.perf_counter() - t0) * 1000), blocked, perms,
        failed_batches=failed_batches,
        engine=engine,
        masked_count=len(masked_entities),
        category_hint=hint,
        ocr_preview=locals().get("ocr_preview", ""),
        highlight_keywords=keywords,
    )

    # 7) 外发残留门禁：报告全文不得含被脱敏的原始值
    if note_suffix:
        rep.privacy_note = rep.privacy_note + note_suffix
    leak = desensitize.contains_any(rep.model_dump_json(), masked_entities)
    if leak:
        raise RedactionLeak(f"外发内容中检出 {len(leak)} 处未脱敏个人信息，已阻断")

    # 8) 内测调优留存（EVAL_CAPTURE=1 时）：脱敏后切片+结论落本地 jsonl，
    #    供 analyze_captures.py 做误报/耗时分析。正式环境保持关闭。
    if settings.eval_capture:
        try:
            import json as _json
            import time as _time

            from .. import stats as _stats

            cap_dir = _stats.DATA_DIR / "captures"  # 与统计/反馈同目录（backend/data/）
            cap_dir.mkdir(parents=True, exist_ok=True)
            cap_file = cap_dir / (_time.strftime("%Y-%m-%d") + ".jsonl")
            with open(cap_file, "a", encoding="utf-8") as f:
                f.write(_json.dumps({
                    "ts": _time.time(),
                    "app_category": req.app_category,
                    "known_category": category_info.get("known", False),
                    "mode": req.mode,
                    "engine": engine,
                    "slices": [s.model_dump() for s in slices],  # 脱敏后文本
                    "findings": [f.model_dump() for f in verified],
                    "blocked_count": blocked,
                    "failed_batches": failed_batches,
                    "elapsed_ms": rep.elapsed_ms,
                    "masked_count": len(masked_entities),
                    "masked_types": dict(Counter(e["type"] for e in masked_entities)),
                }, ensure_ascii=False) + "\n")
            rep.privacy_note += "（内测模式：本次审查的脱敏后内容已本地留存用于改进）"
        except Exception as e:  # 留存失败不影响审查
            log.warning("调优留存写入失败：%s", e)

    return rep
