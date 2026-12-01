from __future__ import annotations

from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID, uuid4

from app.domain.tenants import (
    CreateOrganizationCommand,
    CreateProjectCommand,
    InviteMemberCommand,
    Organization,
    Project,
    TenantMembership,
    TenantRole,
)


class TenantRepository(Protocol):
    def get_organization_by_id(self, tenant_id: UUID) -> Organization | None: ...

    def get_organization_by_slug(self, slug: str) -> Organization | None: ...

    def create_organization(
        self,
        command: CreateOrganizationCommand,
        *,
        owner_user_id: UUID,
        owner_email: str,
    ) -> Organization: ...

    def list_user_organizations(self, user_id: UUID) -> list[Organization]: ...

    def get_membership(
        self, tenant_id: UUID, user_id: UUID
    ) -> TenantMembership | None: ...

    def list_memberships(self, tenant_id: UUID) -> list[TenantMembership]: ...

    def add_membership(
        self,
        tenant_id: UUID,
        *,
        user_id: UUID,
        email: str,
        role: TenantRole,
        display_name: str | None = None,
    ) -> TenantMembership: ...

    def update_membership_role(
        self, tenant_id: UUID, user_id: UUID, role: TenantRole
    ) -> TenantMembership: ...

    def remove_membership(self, tenant_id: UUID, user_id: UUID) -> None: ...

    def create_project(
        self, tenant_id: UUID, command: CreateProjectCommand
    ) -> Project: ...

    def get_project_by_slug(self, tenant_id: UUID, slug: str) -> Project | None: ...

    def get_project_by_id(self, project_id: UUID) -> Project | None: ...

    def list_projects(self, tenant_id: UUID) -> list[Project]: ...


class InMemoryTenantRepository:
    """In-memory multi-tenant storage for testing and local exploration."""

    def __init__(self) -> None:
        self.organizations: dict[UUID, Organization] = {}
        self.projects: dict[UUID, Project] = {}
        self.memberships: dict[UUID, TenantMembership] = {}

    def get_organization_by_id(self, tenant_id: UUID) -> Organization | None:
        return self.organizations.get(tenant_id)

    def get_organization_by_slug(self, slug: str) -> Organization | None:
        normalised = slug.strip().lower()
        for org in self.organizations.values():
            if org.slug == normalised:
                return org
        return None

    def create_organization(
        self,
        command: CreateOrganizationCommand,
        *,
        owner_user_id: UUID,
        owner_email: str,
    ) -> Organization:
        if self.get_organization_by_slug(command.slug):
            raise ValueError(f"Organization slug '{command.slug}' is already taken.")

        now = datetime.now(UTC)
        org = Organization(
            id=uuid4(),
            name=command.name,
            slug=command.slug,
            created_at=now,
            updated_at=now,
        )
        self.organizations[org.id] = org

        # Create owner membership
        self.add_membership(
            tenant_id=org.id,
            user_id=owner_user_id,
            email=owner_email,
            role=TenantRole.OWNER,
        )
        return org

    def list_user_organizations(self, user_id: UUID) -> list[Organization]:
        tenant_ids = {
            m.tenant_id for m in self.memberships.values() if m.user_id == user_id
        }
        return [org for org in self.organizations.values() if org.id in tenant_ids]

    def get_membership(self, tenant_id: UUID, user_id: UUID) -> TenantMembership | None:
        for m in self.memberships.values():
            if m.tenant_id == tenant_id and m.user_id == user_id:
                return m
        return None

    def list_memberships(self, tenant_id: UUID) -> list[TenantMembership]:
        return [m for m in self.memberships.values() if m.tenant_id == tenant_id]

    def add_membership(
        self,
        tenant_id: UUID,
        *,
        user_id: UUID,
        email: str,
        role: TenantRole,
        display_name: str | None = None,
    ) -> TenantMembership:
        existing = self.get_membership(tenant_id, user_id)
        if existing:
            raise ValueError("User is already a member of this organization.")

        membership = TenantMembership(
            id=uuid4(),
            tenant_id=tenant_id,
            user_id=user_id,
            email=email.strip().lower(),
            display_name=display_name,
            role=role,
            created_at=datetime.now(UTC),
        )
        self.memberships[membership.id] = membership
        return membership

    def update_membership_role(
        self, tenant_id: UUID, user_id: UUID, role: TenantRole
    ) -> TenantMembership:
        membership = self.get_membership(tenant_id, user_id)
        if not membership:
            raise ValueError("Membership not found.")
        updated = membership.model_copy(update={"role": role})
        self.memberships[membership.id] = updated
        return updated

    def remove_membership(self, tenant_id: UUID, user_id: UUID) -> None:
        membership = self.get_membership(tenant_id, user_id)
        if membership:
            del self.memberships[membership.id]

    def create_project(self, tenant_id: UUID, command: CreateProjectCommand) -> Project:
        if self.get_project_by_slug(tenant_id, command.slug):
            raise ValueError(
                f"Project slug '{command.slug}' is already in use "
                "within this organization."
            )

        now = datetime.now(UTC)
        project = Project(
            id=uuid4(),
            tenant_id=tenant_id,
            name=command.name,
            slug=command.slug,
            description=command.description,
            is_public=command.is_public,
            created_at=now,
            updated_at=now,
        )
        self.projects[project.id] = project
        return project

    def get_project_by_slug(self, tenant_id: UUID, slug: str) -> Project | None:
        normalised = slug.strip().lower()
        for p in self.projects.values():
            if p.tenant_id == tenant_id and p.slug == normalised:
                return p
        return None

    def get_project_by_id(self, project_id: UUID) -> Project | None:
        return self.projects.get(project_id)

    def list_projects(self, tenant_id: UUID) -> list[Project]:
        return [p for p in self.projects.values() if p.tenant_id == tenant_id]


class TenantService:
    """Service layer governing tenant isolation, workspaces, and team memberships."""

    def __init__(self, repository: TenantRepository) -> None:
        self._repository = repository

    def get_organization_by_id(self, tenant_id: UUID) -> Organization | None:
        return self._repository.get_organization_by_id(tenant_id)

    def get_organization_by_slug(self, slug: str) -> Organization | None:
        return self._repository.get_organization_by_slug(slug)

    def create_organization(
        self,
        command: CreateOrganizationCommand,
        *,
        owner_user_id: UUID,
        owner_email: str,
    ) -> Organization:
        return self._repository.create_organization(
            command, owner_user_id=owner_user_id, owner_email=owner_email
        )

    def list_user_organizations(self, user_id: UUID) -> list[Organization]:
        return self._repository.list_user_organizations(user_id)

    def get_user_membership(
        self, tenant_id: UUID, user_id: UUID
    ) -> TenantMembership | None:
        return self._repository.get_membership(tenant_id, user_id)

    def list_members(self, tenant_id: UUID) -> list[TenantMembership]:
        return self._repository.list_memberships(tenant_id)

    def invite_member(
        self,
        tenant_id: UUID,
        command: InviteMemberCommand,
        *,
        assigned_user_id: UUID | None = None,
    ) -> TenantMembership:
        user_id = assigned_user_id or uuid4()
        return self._repository.add_membership(
            tenant_id=tenant_id,
            user_id=user_id,
            email=command.email,
            role=command.role,
        )

    def update_member_role(
        self, tenant_id: UUID, target_user_id: UUID, role: TenantRole
    ) -> TenantMembership:
        return self._repository.update_membership_role(tenant_id, target_user_id, role)

    def remove_member(self, tenant_id: UUID, target_user_id: UUID) -> None:
        self._repository.remove_membership(tenant_id, target_user_id)

    def create_project(self, tenant_id: UUID, command: CreateProjectCommand) -> Project:
        return self._repository.create_project(tenant_id, command)

    def get_project_by_slug(self, tenant_id: UUID, slug: str) -> Project | None:
        return self._repository.get_project_by_slug(tenant_id, slug)

    def get_project_by_id(self, project_id: UUID) -> Project | None:
        return self._repository.get_project_by_id(project_id)

    def list_projects(self, tenant_id: UUID) -> list[Project]:
        return self._repository.list_projects(tenant_id)
