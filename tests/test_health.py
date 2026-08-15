from fastapi.testclient import TestClient


def test_health_endpoint_returns_safe_runtime_state(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "environment": "test",
        "supabase_configured": False,
    }
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert response.headers["content-security-policy"]
    assert response.headers["x-request-id"]


def test_readiness_endpoint_reports_safe_development_state(client: TestClient) -> None:
    response = client.get("/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "supabase_configured": False,
        "management_configured": False,
    }
