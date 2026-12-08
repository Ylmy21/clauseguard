"""限流与安全响应头。"""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.middleware import RateLimitMiddleware, SecurityHeadersMiddleware


def test_rate_limit_kicks_in():
    app = FastAPI()

    @app.post("/ping")
    def ping():
        return {"ok": True}

    app.add_middleware(RateLimitMiddleware, path_prefix="/ping", limit=3, window=60)
    client = TestClient(app)
    codes = []
    for _ in range(5):
        codes.append(client.post("/ping").status_code)
    assert codes[:3] == [200, 200, 200]
    assert codes[3:] == [429, 429]


def test_rate_limit_ignores_other_paths():
    app = FastAPI()

    @app.get("/other")
    def other():
        return {"ok": True}

    app.add_middleware(RateLimitMiddleware, path_prefix="/api/review", limit=1, window=60)
    client = TestClient(app)
    assert all(client.get("/other").status_code == 200 for _ in range(5))


def test_security_headers():
    app = FastAPI()

    @app.get("/x")
    def x():
        return {"ok": True}

    app.add_middleware(SecurityHeadersMiddleware)
    resp = TestClient(app).get("/x")
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    csp = resp.headers["Content-Security-Policy"]
    assert "default-src 'self'" in csp
    assert resp.headers["X-Frame-Options"] == "DENY"
    # 回归：截图预览用 blob: URL，img-src 必须放行（曾因缺失导致预览只显示 alt 文字）
    assert "img-src 'self' data: blob:" in csp


def test_health_deep_mock(monkeypatch):
    """mock 模式下 deep 检查应可达（不依赖网络）。"""
    from app.core.config import settings
    from app.main import app

    monkeypatch.setattr(settings, "llm_provider", "mock")
    resp = TestClient(app).get("/api/health", params={"deep": 1})
    assert resp.status_code == 200
    body = resp.json()
    assert body["llm"]["reachable"] is True
