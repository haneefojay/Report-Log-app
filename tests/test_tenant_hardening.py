"""Regression tests for the multi-tenant hardening pass."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from starlette.middleware.sessions import SessionMiddleware

from app.core.config import Settings
from app.core.middleware import TenantContextMiddleware
from app.domain.management import InternalUser, ReportActionCommand, ReportDetail
from app.domain.reports import (
    InternalRole,
    ReportSource,
    ReportStatus,
    ReportType,
    StoredReport,
)
from app.domain.tenants import (
    CreateOrganizationCommand,
    CreateProjectCommand,
    InviteMemberCommand,
    TenantRole,
)
from app.main import create_app
from app.services.management import ManagementService
from app.services.management_auth import ManagementAuthenticationService
from app.services.tenant_service import InMemoryTenantRepository, TenantService
from tests.test_tenant_routes import (
    FakeManagementService,
    _create_signed_in_client,
    _extract_csrf_token,
    _setup_app_with_users,
)


def _add_user(app, name: str, email: str) -> InternalUser:
    user = InternalUser(
        id=uuid4(),
        display_name=name,
        email=email,
        role=InternalRole.VIEWER,
        active=True,
        created_at=datetime.now(UTC),
    )
    app.state.management_service._users[user.id] = user
    return user


def _stored_report(reference: str, **overrides) -> StoredReport:
    now = datetime.now(UTC)
    values = {
        "id": uuid4(),
        "reference": reference,
        "description": "Something broke",
        "report_type": ReportType.BUG,
        "status": ReportStatus.NEW,
        "source": ReportSource.EXTERNAL,
        "submitted_at": now,
        "updated_at": now,
    }
    values.update(overrides)
    return StoredReport(**values)


# --- Middleware -----------------------------------------------------------------


def test_tenant_middleware_runs_inside_the_session_middleware() -> None:
    app = create_app(Settings(app_environment="test", _env_file=None))
    # user_middleware is ordered outermost first.
    classes = [item.cls for item in app.user_middleware]
    assert classes.index(SessionMiddleware) < classes.index(TenantContextMiddleware)


def test_tenant_lookup_failures_never_break_requests() -> None:
    class BrokenTenantService(TenantService):
        def get_organization_by_slug(self, slug: str):
            raise RuntimeError("database unavailable")

    app = create_app(
        Settings(app_environment="test", _env_file=None),
        tenant_service=BrokenTenantService(InMemoryTenantRepository()),
    )
    client = TestClient(app)

    assert client.get("/health", headers={"x-tenant-slug": "acme"}).status_code == 200
    assert client.get("/report", headers={"x-tenant-slug": "acme"}).status_code == 200


def test_tenant_header_cannot_change_the_organization_shown_in_the_ui() -> None:
    app, tenant_service, admin_user, _ = _setup_app_with_users()
    tenant_service.create_organization(
        CreateOrganizationCommand(name="Real Org", slug="real-org"),
        owner_user_id=admin_user.id,
        owner_email=admin_user.email,
    )
    tenant_service.create_organization(
        CreateOrganizationCommand(name="Spoofed Org", slug="spoofed-org"),
        owner_user_id=uuid4(),
        owner_email="someone@else.com",
    )
    report = _stored_report("RPT-20261216-HEADER01")
    app.state.management_service._details[report.reference] = ReportDetail(
        report=report, attachments=[], history=[]
    )
    client = _create_signed_in_client(app, admin_user)
    client.get("/manage/organization?org=real-org")

    page = client.get(
        f"/manage/reports/{report.reference}",
        headers={"x-tenant-slug": "spoofed-org"},
    )
    assert page.status_code == 200
    assert "Spoofed Org" not in page.text


# --- Unassigned reports ---------------------------------------------------------


class RecordingManagementService(FakeManagementService):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.list_calls: list[dict] = []

    def list_reports(self, **kwargs):
        self.list_calls.append(kwargs)
        return []


def test_administrator_can_open_unassigned_reports_once_orgs_exist() -> None:
    app, tenant_service, admin_user, _ = _setup_app_with_users()
    users = app.state.management_service._users
    app.state.management_service = RecordingManagementService(users)
    tenant_service.create_organization(
        CreateOrganizationCommand(name="Acme", slug="acme"),
        owner_user_id=admin_user.id,
        owner_email=admin_user.email,
    )
    client = _create_signed_in_client(app, admin_user)

    scoped = client.get("/manage/reports")
    assert scoped.status_code == 200
    assert "Unassigned reports" in scoped.text  # offered in the scope switcher
    last = app.state.management_service.list_calls[-1]
    assert last["tenant_id"] is not None
    assert last["include_unscoped"] is False

    unassigned = client.get("/manage/reports?org=_unassigned")
    assert unassigned.status_code == 200
    last = app.state.management_service.list_calls[-1]
    assert last["tenant_id"] is None
    assert last["include_unscoped"] is True


def test_org_members_without_directory_access_cannot_see_unassigned_reports() -> None:
    app, tenant_service, _, member_user = _setup_app_with_users()
    users = app.state.management_service._users
    app.state.management_service = RecordingManagementService(users)
    tenant_service.create_organization(
        CreateOrganizationCommand(name="Member Org", slug="member-org"),
        owner_user_id=member_user.id,
        owner_email=member_user.email,
    )
    client = _create_signed_in_client(app, member_user)

    page = client.get("/manage/reports?org=_unassigned")
    assert page.status_code == 200
    assert "Unassigned reports" not in page.text
    last = app.state.management_service.list_calls[-1]
    assert last["tenant_id"] is not None
    assert last["include_unscoped"] is False


def test_queue_shows_the_project_filter_and_keeps_filters_on_status_chips() -> None:
    app, tenant_service, admin_user, _ = _setup_app_with_users()
    org = tenant_service.create_organization(
        CreateOrganizationCommand(name="Acme", slug="acme"),
        owner_user_id=admin_user.id,
        owner_email=admin_user.email,
    )
    tenant_service.create_project(
        org.id, CreateProjectCommand(name="iOS App", slug="ios", is_public=True)
    )
    client = _create_signed_in_client(app, admin_user)

    page = client.get("/manage/reports?org=acme&project=ios&search=crash")
    assert page.status_code == 200
    assert 'name="project"' in page.text
    assert '<option value="ios" selected>iOS App</option>' in page.text
    assert "org=acme&amp;project=ios&amp;search=crash&amp;status=new" in page.text


# --- Owner protections ----------------------------------------------------------


def _org_with_owner_and_admin():
    app, tenant_service, _, owner_user = _setup_app_with_users()
    org_admin = _add_user(app, "Org Admin", "admin@acme.com")
    org = tenant_service.create_organization(
        CreateOrganizationCommand(name="Acme", slug="acme"),
        owner_user_id=owner_user.id,
        owner_email=owner_user.email,
    )
    tenant_service.invite_member(
        org.id,
        InviteMemberCommand(email=org_admin.email, role=TenantRole.ADMIN),
        assigned_user_id=org_admin.id,
    )
    return app, tenant_service, org, owner_user, org_admin


def test_org_admin_cannot_promote_themselves_to_owner() -> None:
    app, tenant_service, org, _, org_admin = _org_with_owner_and_admin()
    client = _create_signed_in_client(app, org_admin)
    csrf = _extract_csrf_token(client.get("/manage/organization").text)
    own_membership = tenant_service.get_user_membership(org.id, org_admin.id)

    res = client.post(
        f"/manage/organization/members/{own_membership.id}/role",
        data={"csrf_token": csrf, "tenant_id": str(org.id), "role": "owner"},
        follow_redirects=True,
    )
    assert "Only an Owner can grant the Owner role" in res.text
    assert (
        tenant_service.get_user_membership(org.id, org_admin.id).role
        is TenantRole.ADMIN
    )


def test_org_admin_cannot_demote_remove_or_invite_owners() -> None:
    app, tenant_service, org, owner_user, org_admin = _org_with_owner_and_admin()
    client = _create_signed_in_client(app, org_admin)
    csrf = _extract_csrf_token(client.get("/manage/organization").text)
    owner_membership = tenant_service.get_user_membership(org.id, owner_user.id)

    demote = client.post(
        f"/manage/organization/members/{owner_membership.id}/role",
        data={"csrf_token": csrf, "tenant_id": str(org.id), "role": "viewer"},
        follow_redirects=True,
    )
    assert "Only an Owner can grant the Owner role or change an Owner" in demote.text

    remove = client.post(
        f"/manage/organization/members/{owner_membership.id}/remove",
        data={"csrf_token": csrf, "tenant_id": str(org.id)},
        follow_redirects=True,
    )
    assert "Only an Owner can remove an Owner" in remove.text

    invite = client.post(
        "/manage/organization/members",
        data={
            "csrf_token": csrf,
            "tenant_id": str(org.id),
            "email": "new-owner@acme.com",
            "role": "owner",
        },
        follow_redirects=True,
    )
    assert "Only an Owner can add another Owner" in invite.text
    assert (
        tenant_service.get_user_membership(org.id, owner_user.id).role
        is TenantRole.OWNER
    )
    assert len(tenant_service.list_members(org.id)) == 2


def test_owner_can_promote_an_admin_to_owner() -> None:
    app, tenant_service, org, owner_user, org_admin = _org_with_owner_and_admin()
    client = _create_signed_in_client(app, owner_user)
    csrf = _extract_csrf_token(client.get("/manage/organization").text)
    admin_membership = tenant_service.get_user_membership(org.id, org_admin.id)

    res = client.post(
        f"/manage/organization/members/{admin_membership.id}/role",
        data={"csrf_token": csrf, "tenant_id": str(org.id), "role": "owner"},
        follow_redirects=True,
    )
    assert "Member role updated." in res.text
    assert (
        tenant_service.get_user_membership(org.id, org_admin.id).role
        is TenantRole.OWNER
    )


# --- Org-bound edits ------------------------------------------------------------


def test_org_edits_require_the_org_on_screen_and_access_to_it() -> None:
    app, tenant_service, admin_user, member_user = _setup_app_with_users()
    own_org = tenant_service.create_organization(
        CreateOrganizationCommand(name="Mine", slug="mine"),
        owner_user_id=member_user.id,
        owner_email=member_user.email,
    )
    other_org = tenant_service.create_organization(
        CreateOrganizationCommand(name="Theirs", slug="theirs"),
        owner_user_id=admin_user.id,
        owner_email=admin_user.email,
    )
    client = _create_signed_in_client(app, member_user)
    csrf = _extract_csrf_token(client.get("/manage/organization").text)

    stale = client.post(
        "/manage/organization/projects",
        data={"csrf_token": csrf, "name": "Web", "slug": "web"},
        follow_redirects=True,
    )
    assert "This page is out of date" in stale.text

    foreign = client.post(
        "/manage/organization/projects",
        data={
            "csrf_token": csrf,
            "tenant_id": str(other_org.id),
            "name": "Web",
            "slug": "web",
        },
        follow_redirects=True,
    )
    assert "You do not have access to that organization" in foreign.text
    assert tenant_service.list_projects(other_org.id) == []
    assert tenant_service.list_projects(own_org.id) == []


# --- Triage permissions ---------------------------------------------------------


class _RecordingRepository:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def apply_action(self, *, reference, actor_user_id, action):
        self.calls.append(reference)
        return None


def test_org_reports_can_be_triaged_by_org_role_not_only_global_manager() -> None:
    repository = _RecordingRepository()
    service = ManagementService(repository)
    viewer = InternalUser(
        id=uuid4(),
        display_name="Org Owner",
        email="owner@acme.com",
        role=InternalRole.VIEWER,
        active=True,
        created_at=datetime.now(UTC),
    )
    action = ReportActionCommand(internal_note="Looking into it")

    service.apply_action(
        reference="RPT-20261216-ORGSCOPE",
        actor=viewer,
        action=action,
        tenant_scoped=True,
    )
    assert repository.calls == ["RPT-20261216-ORGSCOPE"]

    with pytest.raises(PermissionError):
        service.apply_action(
            reference="RPT-20261216-LEGACY01", actor=viewer, action=action
        )


def test_self_serve_signups_get_no_global_manager_role() -> None:
    auth = ManagementAuthenticationService(
        client=SimpleNamespace(),
        management_service=FakeManagementService({}),
        administrator_email="landlord@example.com",
        public_url="https://example.com",
        signup_mode="open",
        tenant_service=TenantService(InMemoryTenantRepository()),
    )
    user = auth._sync_authenticated_user(
        SimpleNamespace(id=uuid4(), email="founder@startup.io", user_metadata={})
    )
    assert user.role is InternalRole.VIEWER

    admin = auth._sync_authenticated_user(
        SimpleNamespace(id=uuid4(), email="landlord@example.com", user_metadata={})
    )
    assert admin.role is InternalRole.MANAGER


def test_report_detail_breadcrumb_names_the_reports_own_org_and_project() -> None:
    app, tenant_service, admin_user, _ = _setup_app_with_users()
    org = tenant_service.create_organization(
        CreateOrganizationCommand(name="Acme Labs", slug="acme"),
        owner_user_id=admin_user.id,
        owner_email=admin_user.email,
    )
    project = tenant_service.create_project(
        org.id, CreateProjectCommand(name="Checkout API", slug="checkout")
    )
    report = _stored_report(
        "RPT-20261216-CRUMBS01", tenant_id=org.id, project_id=project.id
    )
    app.state.management_service._details[report.reference] = ReportDetail(
        report=report, attachments=[], history=[]
    )
    client = _create_signed_in_client(app, admin_user)

    page = client.get(f"/manage/reports/{report.reference}")
    assert page.status_code == 200
    assert "Acme Labs" in page.text
    assert "Checkout API" in page.text
    assert str(project.id) not in page.text


# --- Onboarding -----------------------------------------------------------------


def test_onboarding_rolls_back_the_org_when_the_first_project_fails() -> None:
    class FailingProjectTenantService(TenantService):
        def create_project(self, tenant_id, command):
            raise RuntimeError("storage offline")

    app, _, _, member_user = _setup_app_with_users()
    tenant_service = FailingProjectTenantService(InMemoryTenantRepository())
    app.state.tenant_service = tenant_service
    client = _create_signed_in_client(app, member_user)
    csrf = _extract_csrf_token(client.get("/manage/onboarding").text)

    res = client.post(
        "/manage/onboarding",
        data={
            "csrf_token": csrf,
            "name": "Retry Inc",
            "slug": "retry-inc",
            "project_name": "Web",
            "project_slug": "web",
        },
    )
    assert res.status_code == 200
    assert "storage offline" in res.text
    assert tenant_service.get_organization_by_slug("retry-inc") is None
    assert tenant_service.list_user_organizations(member_user.id) == []


# --- Public routes --------------------------------------------------------------


def test_public_form_reports_an_outage_as_temporary_not_missing() -> None:
    class BrokenTenantService(TenantService):
        def get_organization_by_slug(self, slug: str):
            raise RuntimeError("database unavailable")

    app = create_app(
        Settings(app_environment="test", _env_file=None),
        tenant_service=BrokenTenantService(InMemoryTenantRepository()),
    )
    res = TestClient(app).get("/submit/acme/mobile")
    assert res.status_code == 503
    assert "temporarily unavailable" in res.text
    assert res.headers["retry-after"] == "120"


def test_thanks_page_only_links_back_to_a_real_public_project() -> None:
    tenant_service = TenantService(InMemoryTenantRepository())
    org = tenant_service.create_organization(
        CreateOrganizationCommand(name="Acme", slug="acme"),
        owner_user_id=uuid4(),
        owner_email="owner@acme.com",
    )
    tenant_service.create_project(
        org.id, CreateProjectCommand(name="Mobile", slug="mobile", is_public=True)
    )
    client = TestClient(
        create_app(
            Settings(app_environment="test", _env_file=None),
            tenant_service=tenant_service,
        )
    )

    real = client.get("/report/thanks/RPT-20261216-THANKS01?org=acme&project=mobile")
    assert "/submit/acme/mobile" in real.text

    unknown = client.get("/report/thanks/RPT-20261216-THANKS01?org=evil&project=x")
    assert "/submit/evil/x" not in unknown.text
    assert "/report" in unknown.text
