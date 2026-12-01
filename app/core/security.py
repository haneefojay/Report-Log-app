from __future__ import annotations

from hmac import compare_digest
from secrets import token_urlsafe
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach a request ID and browser protections without logging request content."""

    async def dispatch(self, request: Request, call_next) -> Response:
        request_id = _safe_request_id(request.headers.get("x-request-id"))
        csp_nonce = token_urlsafe(18)
        request.state.request_id = request_id
        request.state.csp_nonce = csp_nonce

        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Permissions-Policy"] = (
            "camera=(), geolocation=(), microphone=()"
        )
        if request.url.path != "/docs":
            response.headers["Content-Security-Policy"] = _content_security_policy(
                csp_nonce, _storage_origin(request)
            )
        if request.app.state.settings.app_environment == "production":
            response.headers["Strict-Transport-Security"] = (
                "max-age=31536000; includeSubDomains"
            )
        return response


def ensure_csrf_token(request: Request) -> str:
    token = request.session.get("csrf_token")
    if not isinstance(token, str) or not token:
        token = token_urlsafe(32)
        request.session["csrf_token"] = token
    return token


def csrf_token_is_valid(request: Request, submitted_token: str | None) -> bool:
    expected_token = request.session.get("csrf_token")
    return (
        isinstance(expected_token, str)
        and isinstance(submitted_token, str)
        and bool(submitted_token)
        and compare_digest(expected_token, submitted_token)
    )


def _safe_request_id(candidate: str | None) -> str:
    if candidate and candidate.isascii() and 1 <= len(candidate) <= 128:
        return candidate
    return str(uuid4())


def _storage_origin(request: Request) -> str | None:
    supabase_url = request.app.state.settings.supabase_url
    if supabase_url is None:
        return None
    parsed = urlsplit(str(supabase_url))
    if parsed.scheme != "https" or not parsed.netloc:
        return None
    return f"{parsed.scheme}://{parsed.netloc}"


def _content_security_policy(csp_nonce: str, storage_origin: str | None) -> str:
    storage_source = f" {storage_origin}" if storage_origin else ""
    return "; ".join(
        (
            "default-src 'self'",
            "base-uri 'self'",
            "connect-src 'self'",
            "form-action 'self'",
            "frame-ancestors 'none'",
            f"img-src 'self' data:{storage_source}",
            f"media-src 'self'{storage_source}",
            f"frame-src 'self'{storage_source}",
            "object-src 'none'",
            (
                f"script-src 'self' 'nonce-{csp_nonce}' "
                "https://cdn.tailwindcss.com 'unsafe-eval'"
            ),
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
            "font-src 'self' https://fonts.gstatic.com data:",
        )
    )
