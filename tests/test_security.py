from starlette.requests import Request

from app.core.security import (
    _content_security_policy,
    csrf_token_is_valid,
    ensure_csrf_token,
)


def test_csrf_token_is_created_and_validated_against_the_session() -> None:
    request = Request(
        {
            "type": "http",
            "method": "POST",
            "scheme": "http",
            "path": "/manage/reports/example/actions",
            "headers": [],
            "server": ("testserver", 80),
            "client": ("testclient", 50000),
            "session": {},
        }
    )

    token = ensure_csrf_token(request)

    assert csrf_token_is_valid(request, token)
    assert not csrf_token_is_valid(request, "incorrect")
    assert not csrf_token_is_valid(request, None)


def test_csp_allows_only_the_configured_storage_origin_for_previews() -> None:
    csp = _content_security_policy("test-nonce", "https://project.supabase.co")

    assert "img-src 'self' data: https://project.supabase.co" in csp
    assert "media-src 'self' https://project.supabase.co" in csp
    assert "frame-src 'self' https://project.supabase.co" in csp
    assert "https://untrusted.example" not in csp
