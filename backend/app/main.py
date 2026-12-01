from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .core.config import settings
from .errors import PipelineError
from .pipeline import run_review
from .pipeline import rules as rules_mod
from .schemas import ReviewRequest

app = FastAPI(title="ClauseGuard 条款卫士", version="0.1.0")
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
)


@app.get("/api/health")
def health():
    return {"status": "ok", "llm_provider": settings.llm_provider}


@app.get("/api/categories")
def categories():
    return sorted(rules_mod.load_categories().keys())


@app.post("/api/review")
def review(req: ReviewRequest):
    try:
        return run_review(req, settings)
    except PipelineError as e:
        raise HTTPException(status_code=422, detail={"message": str(e), "hint": e.hint})


frontend_dir = Path(__file__).resolve().parents[2] / "frontend"
app.mount("/", StaticFiles(directory=frontend_dir, html=True), name="frontend")
