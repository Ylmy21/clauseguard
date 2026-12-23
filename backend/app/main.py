import logging
import threading
import time
from pathlib import Path

import httpx
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from . import stats
from .core.config import settings
from .errors import PipelineError
from .middleware import RateLimitMiddleware, SecurityHeadersMiddleware
from .pipeline import run_review
from .pipeline import llm as llm_mod
from .pipeline import rules as rules_mod
from .schemas import FeedbackRequest, ReviewRequest

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)

app = FastAPI(
    title="ClauseGuard 条款卫士",
    version="0.2.1",
    # 对外部署默认关闭交互式文档，避免暴露 API 结构（调试可在 .env 开 DOCS_ENABLED=1）
    docs_url="/docs" if settings.docs_enabled else None,
    redoc_url=None,
    openapi_url="/openapi.json" if settings.docs_enabled else None,
)

# 后添加的在外层：安全头覆盖所有响应（含错误），限流只拦 POST /api/review
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.add_middleware(RateLimitMiddleware, limit=settings.rate_limit_per_minute)
app.add_middleware(SecurityHeadersMiddleware)


@app.get("/api/health")
def health(deep: bool = False):
    """deep=1 时顺带探测 LLM 端点连通性（调试用，不产生 token 消耗）。"""
    out = {"status": "ok", "llm_provider": settings.llm_provider, "version": app.version}
    if deep:
        out["llm"] = _check_llm()
    return out


def _check_llm() -> dict:
    try:
        endpoint = llm_mod.resolve_endpoint(settings)
    except PipelineError as e:
        return {"reachable": False, "detail": str(e)}
    if endpoint is None:
        return {"reachable": True, "detail": "mock 模式，无需模型"}
    base_url, _model, api_key, _extra = endpoint
    try:
        resp = httpx.get(
            base_url.rstrip("/") + "/models",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=3,
        )
        return {"reachable": resp.status_code < 500, "detail": f"HTTP {resp.status_code}"}
    except Exception as e:
        return {"reachable": False, "detail": str(e)}


@app.get("/api/categories")
def categories():
    return sorted(rules_mod.load_categories().keys())


# 模型并发闸：上游（智谱 Coding Plan）实测并发约 5，超额会被拒。
# 信号量让超额请求排队等待而不是失败（等待上限 180s，超时友好提示）。
_MODEL_GATE = threading.Semaphore(5)


@app.post("/api/review")
def review(req: ReviewRequest):
    if not _MODEL_GATE.acquire(timeout=180):
        raise HTTPException(
            status_code=503,
            detail={"message": "当前使用人数较多", "hint": "请稍等片刻后重试。"},
        )
    try:
        try:
            rep = run_review(req, settings)
        except PipelineError as e:
            raise HTTPException(status_code=422, detail={"message": str(e), "hint": e.hint})
    finally:
        _MODEL_GATE.release()
    # 统计只记计数（client_id 仅匿名哈希去重），绝不落盘用户内容；失败不影响审查
    try:
        stats.bump_review(
            blocked=rep.blocked_count,
            findings=len(rep.findings),
            client_id=req.client_id,
            category=req.app_category,
            masked=rep.masked_count,
        )
    except Exception:
        pass
    return rep


@app.get("/api/stats")
def get_stats():
    snap = stats.snapshot()
    snap["total_uv"] = stats.total_uv(snap)
    return snap


@app.post("/api/feedback")
def feedback(req: FeedbackRequest):
    stats.save_feedback(req.model_dump())
    return {"ok": True, "note": "感谢反馈。我们只保存这条反馈本身，不收集任何个人数据。"}


def _check_admin(x_admin_token: str | None) -> bool:
    import hmac

    if not settings.admin_token:
        return False
    return bool(x_admin_token) and hmac.compare_digest(x_admin_token, settings.admin_token)


@app.get("/api/admin/overview")
def admin_overview(x_admin_token: str | None = Header(None, alias="X-Admin-Token")):
    """内测数据总览（口令保护；未配置 ADMIN_TOKEN 时面板禁用）。"""
    if not _check_admin(x_admin_token):
        raise HTTPException(status_code=403, detail={"message": "管理口令错误或未配置"})
    snap = stats.snapshot()
    snap["total_uv"] = stats.total_uv(snap)
    return {
        "stats": snap,
        "daily_trend": [
            {"date": d, "reviews": v.get("reviews", 0), "uv": len(v.get("uv_hashes", []))}
            for d, v in sorted((snap.get("daily") or {}).items())
        ],
        "feedback": stats.load_feedback(),
        "captures": stats.capture_summary(),
        "generated_at": time.time(),
    }


@app.get("/api/admin/captures")
def admin_captures(limit: int = 30, x_admin_token: str | None = Header(None, alias="X-Admin-Token")):
    """最近 N 次审查明细（脱敏后内容；口令保护）。"""
    if not _check_admin(x_admin_token):
        raise HTTPException(status_code=403, detail={"message": "管理口令错误或未配置"})
    return {"rows": stats.load_captures(limit=min(max(limit, 1), 100))}


frontend_dir = Path(__file__).resolve().parents[2] / "frontend"
app.mount("/", StaticFiles(directory=frontend_dir, html=True), name="frontend")
