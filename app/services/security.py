from collections.abc import Sequence
from time import perf_counter

from fastapi import FastAPI, Request
from fastapi.middleware.httpsredirect import HTTPSRedirectMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware


def register_middleware(
    app: FastAPI,
    *,
    allowed_hosts: Sequence[str] | None = None,
    enforce_https: bool = False,
) -> None:
    """Register basic HTTP security middleware on the application."""
    if allowed_hosts:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(allowed_hosts))
    if enforce_https:
        app.add_middleware(HTTPSRedirectMiddleware)

    @app.middleware("http")
    async def security_headers_and_timing(request: Request, call_next):
        start_time = perf_counter()
        response = await call_next(request)
        response.headers["X-Process-Time"] = f"{perf_counter() - start_time:.6f}"
        # response.headers["X-Content-Type-Options"] = "nosniff"
        # response.headers["X-Frame-Options"] = "DENY"
        # response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        # response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if request.url.scheme == "https":
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response
