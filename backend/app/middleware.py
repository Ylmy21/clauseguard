"""限流与安全响应头（公网开放试用前的基本防护）。"""

import time

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

CSP = (
    "default-src 'self'; img-src 'self' data: blob:; style-src 'self'; script-src 'self'; "
    "connect-src 'self'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
)


class RateLimitMiddleware(BaseHTTPMiddleware):
    """按客户端 IP 的固定窗口限流，默认只限 POST /api/review。limit=0 关闭。"""

    def __init__(self, app, path_prefix: str = "/api/review", limit: int = 20, window: int = 60):
        super().__init__(app)
        self.path_prefix = path_prefix
        self.limit = limit
        self.window = window
        self._hits: dict[str, list[float]] = {}

    async def dispatch(self, request, call_next):
        if self.limit > 0 and request.method == "POST" and request.url.path.startswith(self.path_prefix):
            ip = request.client.host if request.client else "unknown"
            now = time.monotonic()
            bucket = [t for t in self._hits.get(ip, []) if now - t < self.window]
            if len(bucket) >= self.limit:
                return JSONResponse(
                    {"detail": {"message": "请求过于频繁", "hint": "每分钟审查次数有限，请稍后再试。"}},
                    status_code=429,
                )
            bucket.append(now)
            self._hits[ip] = bucket
        return await call_next(request)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    HEADERS = {
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "X-Frame-Options": "DENY",
        "Content-Security-Policy": CSP,
    }

    async def dispatch(self, request, call_next):
        resp = await call_next(request)
        for k, v in self.HEADERS.items():
            resp.headers.setdefault(k, v)
        return resp
