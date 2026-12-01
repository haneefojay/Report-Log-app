from __future__ import annotations

from typing import Annotated
from uuid import uuid4

import pytest
from fastapi import Depends, FastAPI, Request
from fastapi.testclient import TestClient
from starlette.middleware.sessions import SessionMiddleware

from app.core.context import get_current_tenant_context, get_current_tenant_id
from app.core.middleware import (
    TenantContextMiddleware,
    require_tenant,
    require_tenant_permission,
)
from app.domain.tenants import (
    CreateOrganizationCommand,
    InviteMemberCommand,
    TenantContext,
    TenantRole,
)
from app.services.tenant_service import InMemoryTenantRepository, TenantService


@pytest.fixture
def tenant_app_and_service() -> tuple[FastAPI, TenantService]:
    tenant_service = TenantService(InMemoryTenantRepository())
    app = FastAPI()
    app.state.tenant_service = tenant_service
    app.add_middleware(TenantContextMiddleware)
    app.add_middleware(SessionMiddleware, secret_key="test-secret-key-1234")

    @app.post("/test/login-as")
    def login_as(user_id: str, active_org_slug: str, request: Request):
        request.session["internal_user_id"] = user_id
        request.session["active_tenant_slug"] = active_org_slug
        return {"status": "logged_in"}

    @app.get("/test/tenant-info")
    def get_info(ctx: Annotated[TenantContext, Depends(require_tenant)]):
        return {
            "tenant_id": str(ctx.tenant_id),
            "tenant_slug": ctx.tenant.slug,
            "context_var_id": str(get_current_tenant_id()),
        }

    @app.get("/test/manager-only")
    def manager_action(
        ctx: Annotated[
            TenantContext, Depends(require_tenant_permission(TenantRole.MANAGER))
        ],
    ):
        return {"status": "ok", "role": ctx.role.value if ctx.role else None}

    @app.get("/test/admin-only")
    def admin_action(
        ctx: Annotated[
            TenantContext, Depends(require_tenant_permission(TenantRole.ADMIN))
        ],
    ):
        return {"status": "ok", "role": ctx.role.value if ctx.role else None}

    return app, tenant_service


def test_tenant_resolution_via_header(tenant_app_and_service) -> None:
    app, tenant_service = tenant_app_and_service
    owner_id = uuid4()
    org = tenant_service.create_organization(
        CreateOrganizationCommand(name="Acme", slug="acme"),
        owner_user_id=owner_id,
        owner_email="admin@acme.com",
    )

    client = TestClient(app)

    # Missing header -> 404
    res = client.get("/test/tenant-info")
    assert res.status_code == 404

    # With header -> 200 and matches ContextVar
    res = client.get("/test/tenant-info", headers={"x-tenant-slug": "acme"})
    assert res.status_code == 200
    data = res.json()
    assert data["tenant_id"] == str(org.id)
    assert data["tenant_slug"] == "acme"
    assert data["context_var_id"] == str(org.id)

    # ContextVar is cleaned up after request
    assert get_current_tenant_context() is None


def test_tenant_role_permission_checks(tenant_app_and_service) -> None:
    app, tenant_service = tenant_app_and_service
    owner_id = uuid4()
    org = tenant_service.create_organization(
        CreateOrganizationCommand(name="Acme", slug="acme"),
        owner_user_id=owner_id,
        owner_email="admin@acme.com",
    )

    viewer_id = uuid4()
    tenant_service.invite_member(
        org.id,
        InviteMemberCommand(email="viewer@acme.com", role=TenantRole.VIEWER),
        assigned_user_id=viewer_id,
    )

    manager_id = uuid4()
    tenant_service.invite_member(
        org.id,
        InviteMemberCommand(email="mgr@acme.com", role=TenantRole.MANAGER),
        assigned_user_id=manager_id,
    )

    client = TestClient(app)

    # 1. No membership -> 403
    res = client.get("/test/manager-only", headers={"x-tenant-slug": "acme"})
    assert res.status_code == 403
    assert "not a member" in res.json()["detail"]

    # 2. Viewer logged in -> allowed on viewer, but forbidden on manager-only
    client.post(f"/test/login-as?user_id={viewer_id}&active_org_slug=acme")
    res = client.get("/test/manager-only")
    assert res.status_code == 403

    # 3. Manager logged in -> allowed on manager-only, forbidden on admin-only
    client.post(f"/test/login-as?user_id={manager_id}&active_org_slug=acme")
    res = client.get("/test/manager-only")
    assert res.status_code == 200
    assert res.json()["role"] == "manager"

    res = client.get("/test/admin-only")
    assert res.status_code == 403

    # 4. Owner logged in -> allowed on both manager and admin
    client.post(f"/test/login-as?user_id={owner_id}&active_org_slug=acme")
    res = client.get("/test/admin-only")
    assert res.status_code == 200
    assert res.json()["role"] == "owner"
