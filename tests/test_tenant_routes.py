from __future__ import annotations

import re
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import Request
from fastapi.responses import PlainTextResponse
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.domain.management import InternalUser
from app.domain.reports import InternalRole, ReportStatus
from app.domain.tenants import (
    CreateOrganizationCommand,
    InviteMemberCommand,
    TenantRole,
)
from app.main import create_app
from app.services.tenant_service import InMemoryTenantRepository, TenantService


class FakeManagementService:
    def __init__(self, users: dict[UUID, InternalUser]) -> None:
        self._users = users

    def get_internal_user(self, user_id: UUID) -> InternalUser | None:
        return self._users.get(user_id)

    def list_reports(self, **_: object) -> list[object]:
        return []

    def count_reports(self) -> dict[ReportStatus, int]:
        return {status: 0 for status in ReportStatus}


def _extract_csrf_token(html: str) -> str:
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    assert match is not None
    return match.group(1)


def _setup_app_with_users():
    now = datetime.now(UTC)
    admin_user = InternalUser(
        id=uuid4(),
        display_name="Software Admin",
        email="landlord@example.com",
        role=InternalRole.MANAGER,
        active=True,
        created_at=now,
    )
    member_user = InternalUser(
        id=uuid4(),
        display_name="Org Viewer",
        email="viewer@acme.com",
        role=InternalRole.VIEWER,
        active=True,
        created_at=now,
    )
    settings = Settings(
        app_environment="test",
        app_session_secret="test-session-secret-with-at-least-32-chars",
        app_administrator_email="landlord@example.com",
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="service-role-secret",
        _env_file=None,
    )
    tenant_service = TenantService(InMemoryTenantRepository())
    app = create_app(settings, tenant_service=tenant_service)
    app.state.management_service = FakeManagementService(
        {admin_user.id: admin_user, member_user.id: member_user}
    )
    return app, tenant_service, admin_user, member_user


def _create_signed_in_client(app, user: InternalUser) -> TestClient:
    @app.get("/_test-signin/{uid}")
    def _signin(request: Request, uid: UUID):
        request.session.clear()
        request.session["internal_user_id"] = str(uid)
        return PlainTextResponse("ok")

    client = TestClient(app)
    res = client.get(f"/_test-signin/{user.id}")
    assert res.status_code == 200
    return client


def test_landlord_tenants_console_requires_administrator() -> None:
    app, _, _, member_user = _setup_app_with_users()
    client = _create_signed_in_client(app, member_user)

    resp = client.get("/manage/tenants")
    assert resp.status_code == 403
    assert "Access directory unavailable" in resp.text


def test_landlord_can_create_view_and_select_organizations() -> None:
    app, tenant_service, admin_user, _ = _setup_app_with_users()
    client = _create_signed_in_client(app, admin_user)

    page = client.get("/manage/tenants")
    assert page.status_code == 200
    assert "Organizations &amp; Tenants" in page.text
    csrf_token = _extract_csrf_token(page.text)

    created = client.post(
        "/manage/tenants",
        data={
            "csrf_token": csrf_token,
            "name": "Acme Corp",
            "slug": "acme-corp",
            "owner_email": admin_user.email,
        },
        follow_redirects=True,
    )
    assert created.status_code == 200
    assert "Acme Corp" in created.text
    assert "acme-corp" in created.text

    orgs = tenant_service.list_all_organizations()
    assert len(orgs) == 1
    assert orgs[0].name == "Acme Corp"


def test_organization_settings_edit_projects_and_members() -> None:
    app, tenant_service, admin_user, member_user = _setup_app_with_users()
    org = tenant_service.create_organization(
        CreateOrganizationCommand(name="Beta Org", slug="beta-org"),
        owner_user_id=admin_user.id,
        owner_email=admin_user.email,
    )
    client = _create_signed_in_client(app, admin_user)

    org_page = client.get("/manage/organization")
    assert org_page.status_code == 200
    assert "Beta Org" in org_page.text
    csrf_token = _extract_csrf_token(org_page.text)

    # Edit organization profile
    edited = client.post(
        "/manage/organization/settings",
        data={
            "csrf_token": csrf_token,
            "name": "Beta Labs",
            "slug": "beta-labs",
            "logo_url": "https://example.com/beta.png",
        },
        follow_redirects=True,
    )
    assert edited.status_code == 200
    assert "Organization settings updated." in edited.text
    assert "Beta Labs" in edited.text

    # Add project
    proj_resp = client.post(
        "/manage/organization/projects",
        data={
            "csrf_token": csrf_token,
            "name": "iOS App",
            "slug": "ios-app",
            "description": "Mobile beta",
            "is_public": "1",
        },
        follow_redirects=True,
    )
    assert proj_resp.status_code == 200
    assert "iOS App" in proj_resp.text

    # Invite viewer member
    invite_resp = client.post(
        "/manage/organization/members",
        data={
            "csrf_token": csrf_token,
            "email": member_user.email,
            "role": "viewer",
        },
        follow_redirects=True,
    )
    assert invite_resp.status_code == 200
    assert member_user.email in invite_resp.text

    # Viewer cannot edit organization settings
    tenant_service.sync_user_memberships(
        user_id=member_user.id, email=member_user.email
    )
    viewer_client = _create_signed_in_client(app, member_user)
    viewer_page = viewer_client.get("/manage/organization")
    assert viewer_page.status_code == 200
    assert "View-only mode" in viewer_page.text
    viewer_csrf = _extract_csrf_token(viewer_page.text)

    blocked_edit = viewer_client.post(
        "/manage/organization/settings",
        data={
            "csrf_token": viewer_csrf,
            "name": "Hijacked Name",
            "slug": "beta-labs",
        },
        follow_redirects=True,
    )
    assert (
        "Only an organization Owner, Admin, or Instance Administrator"
        in blocked_edit.text
    )
    assert tenant_service.get_organization_by_id(org.id).name == "Beta Labs"


def test_cannot_remove_last_owner_of_organization() -> None:
    app, tenant_service, admin_user, member_user = _setup_app_with_users()
    org = tenant_service.create_organization(
        CreateOrganizationCommand(name="Solo Org", slug="solo-org"),
        owner_user_id=admin_user.id,
        owner_email=admin_user.email,
    )
    tenant_service.invite_member(
        org.id,
        InviteMemberCommand(email=member_user.email, role=TenantRole.VIEWER),
        assigned_user_id=member_user.id,
    )
    owner_membership = tenant_service.get_user_membership(org.id, admin_user.id)
    assert owner_membership is not None

    client = _create_signed_in_client(app, admin_user)
    page = client.get("/manage/organization")
    csrf_token = _extract_csrf_token(page.text)

    res = client.post(
        f"/manage/organization/members/{owner_membership.id}/remove",
        data={"csrf_token": csrf_token},
        follow_redirects=True,
    )
    assert "Cannot remove the last Owner" in res.text
    assert len(tenant_service.list_members(org.id)) == 2
