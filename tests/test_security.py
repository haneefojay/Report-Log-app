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


def test_csp_does_not_allow_eval_or_remote_script_hosts() -> None:
    csp = _content_security_policy("test-nonce", None)

    assert "script-src 'self' 'nonce-test-nonce';" in csp
    assert "unsafe-eval" not in csp
    assert "cdn.tailwindcss.com" not in csp


def test_pages_use_the_precompiled_stylesheet(client) -> None:
    page = client.get("/report")

    assert page.status_code == 200
    assert "cdn.tailwindcss.com" not in page.text
    assert "/static/app.css" in page.text
    assert "unsafe-eval" not in page.headers["content-security-policy"]

    stylesheet = client.get("/static/app.css")
    assert stylesheet.status_code == 200
    assert stylesheet.headers["content-type"].startswith("text/css")
    assert ".dark\\:bg-dark-surface" in stylesheet.text
