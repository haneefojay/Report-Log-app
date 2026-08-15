from starlette.requests import Request

from app.core.security import csrf_token_is_valid, ensure_csrf_token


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
