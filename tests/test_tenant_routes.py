from __future__ import annotations

import re
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import Request
from fastapi.responses import PlainTextResponse
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.domain.management import InternalUser, ReportDetail
from app.domain.reports import InternalRole, ReportStatus
from app.domain.tenants import (
    CreateOrganizationCommand,
    CreateProjectCommand,
    InviteMemberCommand,
    TenantRole,
)
from app.main import create_app
from app.services.attachments import InMemoryAttachmentStorage
from app.services.management_auth import ManagementAuthenticationService
from app.services.report_service import InMemoryReportRepository, ReportService
from app.services.tenant_service import InMemoryTenantRepository, TenantService


class FakeManagementService:
    def __init__(
        self,
        users: dict[UUID, InternalUser],
        details: dict[str, ReportDetail] | None = None,
    ) -> None:
        self._users = users
        self._details = details or {}
        self.synced_users: list[InternalUser] = []

    def get_internal_user(self, user_id: UUID) -> InternalUser | None:
        return self._users.get(user_id)

    def get_internal_access_entry(self, email: str) -> None:
        return None

    def is_internal_email_allowed(self, email: str) -> bool:
        return False

    def sync_internal_user(
        self, *, user_id: UUID, email: str, display_name: str, role: InternalRole
    ) -> InternalUser:
        user = InternalUser(
            id=user_id,
            display_name=display_name,
            email=email,
            role=role,
            active=True,
            created_at=datetime.now(UTC),
        )
        self._users[user_id] = user
        self.synced_users.append(user)
        return user

    def list_reports(self, **_: object) -> list[object]:
        return []

    def count_reports(self, **_: object) -> dict[ReportStatus, int]:
        return {status: 0 for status in ReportStatus}

    def get_report_detail(self, reference: str) -> ReportDetail | None:
        return self._details.get(reference)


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
    report_repo = InMemoryReportRepository()
    app = create_app(
        settings,
        report_service=ReportService(report_repo),
        attachment_storage=InMemoryAttachmentStorage(),
        tenant_service=tenant_service,
    )
    app.state.report_repository = report_repo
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
            "tenant_id": str(org.id),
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
            "tenant_id": str(org.id),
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
            "tenant_id": str(org.id),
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
            "tenant_id": str(org.id),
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
        data={"csrf_token": csrf_token, "tenant_id": str(org.id)},
        follow_redirects=True,
    )
    assert "Cannot remove the last Owner" in res.text
    assert len(tenant_service.list_members(org.id)) == 2


def test_landing_page_and_signup_are_publicly_accessible(client: TestClient) -> None:
    landing = client.get("/")
    assert landing.status_code == 200
    assert "Create your organization" in landing.text
    assert "/submit/" in landing.text

    signup = client.get("/signup", follow_redirects=False)
    assert signup.status_code == 303
    assert "/manage/login?mode=signup" in signup.headers["location"]

    login_page = client.get("/manage/login?mode=signup")
    assert login_page.status_code == 200
    assert "Create your workspace" in login_page.text


def test_new_user_without_orgs_is_guided_to_self_serve_onboarding() -> None:
    app, tenant_service, _, member_user = _setup_app_with_users()
    client = _create_signed_in_client(app, member_user)

    # New self-serve user visiting /manage/reports goes straight to onboarding
    redirect_res = client.get("/manage/reports", follow_redirects=False)
    assert redirect_res.status_code == 303
    assert redirect_res.headers["location"].endswith("/manage/onboarding")

    onboarding_page = client.get("/manage/onboarding")
    assert onboarding_page.status_code == 200
    assert "Create your organization" in onboarding_page.text
    csrf_token = _extract_csrf_token(onboarding_page.text)

    created = client.post(
        "/manage/onboarding",
        data={
            "csrf_token": csrf_token,
            "name": "Startup Inc",
            "slug": "startup-inc",
            "project_name": "Web App",
            "project_slug": "web-app",
        },
        follow_redirects=True,
    )
    assert created.status_code == 200
    assert "Startup Inc" in created.text
    assert "/submit/startup-inc/web-app" in created.text

    org = tenant_service.get_organization_by_slug("startup-inc")
    assert org is not None
    membership = tenant_service.get_user_membership(org.id, member_user.id)
    assert membership is not None
    assert membership.role is TenantRole.OWNER


def test_scoped_public_project_report_submission_and_unavailable_404() -> None:
    app, tenant_service, admin_user, _ = _setup_app_with_users()
    org = tenant_service.create_organization(
        CreateOrganizationCommand(name="Gamma Org", slug="gamma-org"),
        owner_user_id=admin_user.id,
        owner_email=admin_user.email,
    )
    project = tenant_service.create_project(
        org.id, CreateProjectCommand(name="Mobile Beta", slug="mobile-beta")
    )
    private_project = tenant_service.create_project(
        org.id,
        CreateProjectCommand(name="Private", slug="private-app", is_public=False),
    )

    client = TestClient(app)
    form_resp = client.get("/submit/gamma-org/mobile-beta")
    assert form_resp.status_code == 200
    assert "Gamma Org" in form_resp.text
    assert "Mobile Beta" in form_resp.text

    submit_resp = client.post(
        "/submit/gamma-org/mobile-beta",
        data={"description": "Crash when tapping export."},
        follow_redirects=False,
    )
    assert submit_resp.status_code == 303
    assert "org=gamma-org&project=mobile-beta" in submit_resp.headers["location"]

    stored = next(iter(app.state.report_repository.reports.values()))
    assert stored.tenant_id == org.id
    assert stored.project_id == project.id

    private_resp = client.get(f"/submit/gamma-org/{private_project.slug}")
    assert private_resp.status_code == 404
    assert "Project form not found" in private_resp.text


def test_cross_tenant_report_detail_access_is_blocked() -> None:
    from app.domain.reports import ReportSource, ReportType, StoredReport

    app, tenant_service, admin_user, member_user = _setup_app_with_users()
    org_a = tenant_service.create_organization(
        CreateOrganizationCommand(name="Org A", slug="org-a"),
        owner_user_id=member_user.id,
        owner_email=member_user.email,
    )
    org_b = tenant_service.create_organization(
        CreateOrganizationCommand(name="Org B", slug="org-b"),
        owner_user_id=admin_user.id,
        owner_email=admin_user.email,
    )

    now = datetime.now(UTC)
    report_b = StoredReport(
        id=uuid4(),
        reference="RPT-20261202-SECRET01",
        description="Confidential Org B bug",
        report_type=ReportType.BUG,
        status=ReportStatus.NEW,
        source=ReportSource.EXTERNAL,
        tenant_id=org_b.id,
        submitted_at=now,
        updated_at=now,
    )
    app.state.management_service._details[report_b.reference] = ReportDetail(
        report=report_b, attachments=[], history=[]
    )

    # Member of Org A cannot view Org B's report
    member_client = _create_signed_in_client(app, member_user)
    denied = member_client.get(f"/manage/reports/{report_b.reference}")
    assert denied.status_code == 404
    assert org_a.slug != org_b.slug

    # Software Admin (Landlord) can still inspect it
    admin_client = _create_signed_in_client(app, admin_user)
    allowed = admin_client.get(f"/manage/reports/{report_b.reference}")
    assert allowed.status_code == 200


def test_open_vs_invite_only_auth_modes() -> None:
    from types import SimpleNamespace

    tenant_service = TenantService(InMemoryTenantRepository())
    org = tenant_service.create_organization(
        CreateOrganizationCommand(name="Team", slug="team"),
        owner_user_id=uuid4(),
        owner_email="owner@team.com",
    )
    tenant_service.invite_member(
        org.id, InviteMemberCommand(email="invited@team.com", role=TenantRole.MANAGER)
    )
    fake_mgmt = FakeManagementService({})

    open_auth = ManagementAuthenticationService(
        client=SimpleNamespace(),
        management_service=fake_mgmt,
        administrator_email="landlord@example.com",
        public_url="https://report-log-app.fastapicloud.dev",
        signup_mode="open",
        tenant_service=tenant_service,
    )
    assert open_auth._is_email_allowed("stranger@startup.io") is True
    synced = open_auth._sync_authenticated_user(
        SimpleNamespace(
            id=uuid4(), email="stranger@startup.io", user_metadata={"name": "Founder"}
        )
    )
    assert synced.email == "stranger@startup.io"

    closed_auth = ManagementAuthenticationService(
        client=SimpleNamespace(),
        management_service=fake_mgmt,
        administrator_email="landlord@example.com",
        public_url="https://report-log-app.fastapicloud.dev",
        signup_mode="invite_only",
        tenant_service=tenant_service,
    )
    assert closed_auth._is_email_allowed("stranger@startup.io") is False
    assert closed_auth._is_email_allowed("invited@team.com") is True
    assert closed_auth._is_email_allowed("landlord@example.com") is True
