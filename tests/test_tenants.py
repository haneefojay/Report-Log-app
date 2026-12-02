from __future__ import annotations

from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.domain.tenants import (
    CreateOrganizationCommand,
    CreateProjectCommand,
    InviteMemberCommand,
    Organization,
    Project,
    TenantContext,
    TenantMembership,
    TenantRole,
    UpdateOrganizationCommand,
    UpdateProjectCommand,
)
from app.services.tenant_service import InMemoryTenantRepository, TenantService


@pytest.fixture
def tenant_service() -> TenantService:
    return TenantService(InMemoryTenantRepository())


def test_create_organization_and_owner_membership(
    tenant_service: TenantService,
) -> None:
    owner_id = uuid4()
    command = CreateOrganizationCommand(name="Acme Corp", slug="acme")

    org = tenant_service.create_organization(
        command, owner_user_id=owner_id, owner_email="admin@acme.com"
    )

    assert org.name == "Acme Corp"
    assert org.slug == "acme"
    assert org.id is not None

    # Owner membership is created automatically
    membership = tenant_service.get_user_membership(org.id, owner_id)
    assert membership is not None
    assert membership.role is TenantRole.OWNER
    assert membership.email == "admin@acme.com"


def test_duplicate_organization_slug_is_rejected(
    tenant_service: TenantService,
) -> None:
    owner_id = uuid4()
    command = CreateOrganizationCommand(name="First", slug="acme")
    tenant_service.create_organization(
        command, owner_user_id=owner_id, owner_email="a@acme.com"
    )

    with pytest.raises(ValueError, match="already taken"):
        tenant_service.create_organization(
            CreateOrganizationCommand(name="Second", slug="acme"),
            owner_user_id=uuid4(),
            owner_email="b@acme.com",
        )


def test_list_user_organizations(tenant_service: TenantService) -> None:
    user_id = uuid4()
    for i in range(3):
        tenant_service.create_organization(
            CreateOrganizationCommand(name=f"Org {i}", slug=f"org-{i}"),
            owner_user_id=user_id,
            owner_email="user@test.com",
        )

    orgs = tenant_service.list_user_organizations(user_id)
    assert len(orgs) == 3

    # A different user sees nothing
    other_orgs = tenant_service.list_user_organizations(uuid4())
    assert len(other_orgs) == 0


def test_create_project_under_organization(tenant_service: TenantService) -> None:
    owner_id = uuid4()
    org = tenant_service.create_organization(
        CreateOrganizationCommand(name="Acme", slug="acme"),
        owner_user_id=owner_id,
        owner_email="admin@acme.com",
    )

    project = tenant_service.create_project(
        org.id,
        CreateProjectCommand(
            name="Mobile iOS", slug="mobile-ios", description="iOS beta testing"
        ),
    )

    assert project.name == "Mobile iOS"
    assert project.slug == "mobile-ios"
    assert project.tenant_id == org.id
    assert project.is_public is True

    projects = tenant_service.list_projects(org.id)
    assert len(projects) == 1


def test_duplicate_project_slug_within_org_is_rejected(
    tenant_service: TenantService,
) -> None:
    owner_id = uuid4()
    org = tenant_service.create_organization(
        CreateOrganizationCommand(name="Acme", slug="acme"),
        owner_user_id=owner_id,
        owner_email="admin@acme.com",
    )

    tenant_service.create_project(org.id, CreateProjectCommand(name="App", slug="app"))

    with pytest.raises(ValueError, match="already in use"):
        tenant_service.create_project(
            org.id, CreateProjectCommand(name="App 2", slug="app")
        )


def test_same_slug_in_different_orgs_is_allowed(
    tenant_service: TenantService,
) -> None:
    org_a = tenant_service.create_organization(
        CreateOrganizationCommand(name="Org A", slug="org-a"),
        owner_user_id=uuid4(),
        owner_email="a@a.com",
    )
    org_b = tenant_service.create_organization(
        CreateOrganizationCommand(name="Org B", slug="org-b"),
        owner_user_id=uuid4(),
        owner_email="b@b.com",
    )

    p_a = tenant_service.create_project(
        org_a.id, CreateProjectCommand(name="App", slug="app")
    )
    p_b = tenant_service.create_project(
        org_b.id, CreateProjectCommand(name="App", slug="app")
    )

    assert p_a.slug == p_b.slug
    assert p_a.tenant_id != p_b.tenant_id


def test_invite_member_and_list_members(tenant_service: TenantService) -> None:
    owner_id = uuid4()
    org = tenant_service.create_organization(
        CreateOrganizationCommand(name="Acme", slug="acme"),
        owner_user_id=owner_id,
        owner_email="admin@acme.com",
    )

    invite_cmd = InviteMemberCommand(email="reviewer@acme.com", role=TenantRole.MANAGER)
    new_member = tenant_service.invite_member(org.id, invite_cmd)

    assert new_member.email == "reviewer@acme.com"
    assert new_member.role is TenantRole.MANAGER

    members = tenant_service.list_members(org.id)
    assert len(members) == 2  # owner + new member


def test_update_member_role(tenant_service: TenantService) -> None:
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

    updated = tenant_service.update_member_role(org.id, viewer_id, TenantRole.ADMIN)
    assert updated.role is TenantRole.ADMIN


def test_remove_member(tenant_service: TenantService) -> None:
    owner_id = uuid4()
    org = tenant_service.create_organization(
        CreateOrganizationCommand(name="Acme", slug="acme"),
        owner_user_id=owner_id,
        owner_email="admin@acme.com",
    )

    member_id = uuid4()
    tenant_service.invite_member(
        org.id,
        InviteMemberCommand(email="temp@acme.com"),
        assigned_user_id=member_id,
    )
    assert len(tenant_service.list_members(org.id)) == 2

    tenant_service.remove_member(org.id, member_id)
    assert len(tenant_service.list_members(org.id)) == 1


def test_tenant_role_permissions() -> None:
    assert TenantRole.OWNER.can_manage_settings is True
    assert TenantRole.ADMIN.can_manage_settings is True
    assert TenantRole.MANAGER.can_manage_settings is False
    assert TenantRole.VIEWER.can_manage_settings is False

    assert TenantRole.OWNER.can_triage is True
    assert TenantRole.ADMIN.can_triage is True
    assert TenantRole.MANAGER.can_triage is True
    assert TenantRole.VIEWER.can_triage is False


def test_tenant_context_exposes_identifiers() -> None:
    from datetime import UTC, datetime

    now = datetime.now(UTC)
    org = Organization(
        id=uuid4(),
        name="Test",
        slug="test",
        created_at=now,
        updated_at=now,
    )
    project = Project(
        id=uuid4(),
        tenant_id=org.id,
        name="App",
        slug="app",
        created_at=now,
        updated_at=now,
    )
    membership = TenantMembership(
        id=uuid4(),
        tenant_id=org.id,
        user_id=uuid4(),
        email="user@test.com",
        role=TenantRole.MANAGER,
        created_at=now,
    )
    ctx = TenantContext(tenant=org, project=project, membership=membership)

    assert ctx.tenant_id == org.id
    assert ctx.project_id == project.id
    assert ctx.role is TenantRole.MANAGER


def test_organization_slug_validation() -> None:
    # Valid slugs
    CreateOrganizationCommand(name="Valid", slug="acme")
    CreateOrganizationCommand(name="Valid", slug="my-team-123")

    # Invalid slugs
    with pytest.raises(ValidationError):
        CreateOrganizationCommand(name="Invalid", slug="My Team")

    with pytest.raises(ValidationError):
        CreateOrganizationCommand(name="Invalid", slug="team--bad")

    with pytest.raises(ValidationError):
        CreateOrganizationCommand(name="Invalid", slug="-leading")


def test_invite_email_is_normalised() -> None:
    cmd = InviteMemberCommand(email="  Admin@ACME.com  ", role=TenantRole.VIEWER)
    assert cmd.email == "admin@acme.com"


def test_update_organization_and_list_all_overviews(
    tenant_service: TenantService,
) -> None:
    owner_id = uuid4()
    org = tenant_service.create_organization(
        CreateOrganizationCommand(name="Acme", slug="acme"),
        owner_user_id=owner_id,
        owner_email="owner@acme.com",
    )
    tenant_service.create_project(org.id, CreateProjectCommand(name="App", slug="app"))

    updated = tenant_service.update_organization(
        org.id,
        UpdateOrganizationCommand(
            name="Acme Labs",
            slug="acme-labs",
            logo_url="https://example.com/logo.png",
        ),
    )
    assert updated.name == "Acme Labs"
    assert updated.slug == "acme-labs"
    assert updated.logo_url == "https://example.com/logo.png"

    overviews = tenant_service.list_all_organizations()
    assert len(overviews) == 1
    assert overviews[0].project_count == 1
    assert overviews[0].member_count == 1

    with pytest.raises(ValidationError):
        UpdateOrganizationCommand(
            name="Bad Logo", slug="acme-labs", logo_url="javascript:alert(1)"
        )


def test_update_project_and_sync_pending_memberships(
    tenant_service: TenantService,
) -> None:
    owner_id = uuid4()
    org = tenant_service.create_organization(
        CreateOrganizationCommand(name="Acme", slug="acme"),
        owner_user_id=owner_id,
        owner_email="owner@acme.com",
    )
    project = tenant_service.create_project(
        org.id, CreateProjectCommand(name="Web", slug="web")
    )
    updated_project = tenant_service.update_project(
        org.id,
        project.id,
        UpdateProjectCommand(
            name="Web Portal", slug="web-portal", description="v2", is_public=False
        ),
    )
    assert updated_project.name == "Web Portal"
    assert updated_project.slug == "web-portal"
    assert updated_project.is_public is False

    pending = tenant_service.invite_member(
        org.id, InviteMemberCommand(email="NewUser@Acme.com", role=TenantRole.MANAGER)
    )
    assert pending.user_id is None

    new_user_id = uuid4()
    tenant_service.sync_user_memberships(user_id=new_user_id, email="newuser@acme.com")
    synced_orgs = tenant_service.list_user_organizations(new_user_id)
    assert [item.id for item in synced_orgs] == [org.id]
