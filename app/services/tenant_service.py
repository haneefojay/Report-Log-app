from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID, uuid4

from app.domain.tenants import (
    CreateOrganizationCommand,
    CreateProjectCommand,
    InviteMemberCommand,
    Organization,
    OrganizationOverview,
    Project,
    TenantMembership,
    TenantRole,
    UpdateOrganizationCommand,
    UpdateProjectCommand,
)
from supabase import Client


class TenantRepository(Protocol):
    def get_organization_by_id(self, tenant_id: UUID) -> Organization | None: ...

    def get_organization_by_slug(self, slug: str) -> Organization | None: ...

    def create_organization(
        self,
        command: CreateOrganizationCommand,
        *,
        owner_user_id: UUID | None,
        owner_email: str,
    ) -> Organization: ...

    def update_organization(
        self, tenant_id: UUID, command: UpdateOrganizationCommand
    ) -> Organization: ...

    def delete_organization(self, tenant_id: UUID) -> None: ...

    def list_all_organizations(self) -> list[OrganizationOverview]: ...

    def list_user_organizations(
        self, user_id: UUID, *, email: str | None = None
    ) -> list[Organization]: ...

    def get_membership(
        self, tenant_id: UUID, user_id: UUID
    ) -> TenantMembership | None: ...

    def list_memberships(self, tenant_id: UUID) -> list[TenantMembership]: ...

    def add_membership(
        self,
        tenant_id: UUID,
        *,
        user_id: UUID | None,
        email: str,
        role: TenantRole,
        display_name: str | None = None,
    ) -> TenantMembership: ...

    def update_membership_role(
        self, tenant_id: UUID, user_id: UUID, role: TenantRole
    ) -> TenantMembership: ...

    def update_membership_role_by_id(
        self, tenant_id: UUID, membership_id: UUID, role: TenantRole
    ) -> TenantMembership: ...

    def remove_membership(self, tenant_id: UUID, user_id: UUID) -> None: ...

    def remove_membership_by_id(self, tenant_id: UUID, membership_id: UUID) -> None: ...

    def sync_user_memberships(self, *, user_id: UUID, email: str) -> None: ...

    def is_member_email(self, email: str) -> bool: ...

    def create_project(
        self, tenant_id: UUID, command: CreateProjectCommand
    ) -> Project: ...

    def update_project(
        self, tenant_id: UUID, project_id: UUID, command: UpdateProjectCommand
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
        owner_user_id: UUID | None,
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

        self.add_membership(
            tenant_id=org.id,
            user_id=owner_user_id,
            email=owner_email,
            role=TenantRole.OWNER,
        )
        return org

    def update_organization(
        self, tenant_id: UUID, command: UpdateOrganizationCommand
    ) -> Organization:
        existing = self.organizations.get(tenant_id)
        if not existing:
            raise ValueError("Organization not found.")

        slug_conflict = self.get_organization_by_slug(command.slug)
        if slug_conflict and slug_conflict.id != tenant_id:
            raise ValueError(f"Organization slug '{command.slug}' is already taken.")

        updated = existing.model_copy(
            update={
                "name": command.name,
                "slug": command.slug,
                "logo_url": command.logo_url,
                "updated_at": datetime.now(UTC),
            }
        )
        self.organizations[tenant_id] = updated
        return updated

    def delete_organization(self, tenant_id: UUID) -> None:
        self.organizations.pop(tenant_id, None)
        for project_id in [
            pid
            for pid, project in self.projects.items()
            if project.tenant_id == tenant_id
        ]:
            del self.projects[project_id]
        for membership_id in [
            mid for mid, m in self.memberships.items() if m.tenant_id == tenant_id
        ]:
            del self.memberships[membership_id]

    def list_all_organizations(self) -> list[OrganizationOverview]:
        overviews: list[OrganizationOverview] = []
        for org in sorted(
            self.organizations.values(), key=lambda o: o.created_at, reverse=True
        ):
            project_count = sum(
                1 for project in self.projects.values() if project.tenant_id == org.id
            )
            member_count = sum(
                1 for member in self.memberships.values() if member.tenant_id == org.id
            )
            overviews.append(
                OrganizationOverview(
                    **org.model_dump(),
                    project_count=project_count,
                    member_count=member_count,
                    report_count=0,
                )
            )
        return overviews

    def list_user_organizations(
        self, user_id: UUID, *, email: str | None = None
    ) -> list[Organization]:
        normalised_email = email.strip().lower() if email else None
        tenant_ids = {
            m.tenant_id
            for m in self.memberships.values()
            if m.user_id == user_id
            or (normalised_email is not None and m.email == normalised_email)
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
        user_id: UUID | None,
        email: str,
        role: TenantRole,
        display_name: str | None = None,
    ) -> TenantMembership:
        normalised_email = email.strip().lower()
        for m in self.memberships.values():
            if m.tenant_id == tenant_id and (
                (user_id is not None and m.user_id == user_id)
                or m.email == normalised_email
            ):
                raise ValueError("User is already a member of this organization.")

        membership = TenantMembership(
            id=uuid4(),
            tenant_id=tenant_id,
            user_id=user_id,
            email=normalised_email,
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
        return self.update_membership_role_by_id(tenant_id, membership.id, role)

    def update_membership_role_by_id(
        self, tenant_id: UUID, membership_id: UUID, role: TenantRole
    ) -> TenantMembership:
        membership = self.memberships.get(membership_id)
        if not membership or membership.tenant_id != tenant_id:
            raise ValueError("Membership not found.")
        updated = membership.model_copy(update={"role": role})
        self.memberships[membership.id] = updated
        return updated

    def remove_membership(self, tenant_id: UUID, user_id: UUID) -> None:
        membership = self.get_membership(tenant_id, user_id)
        if membership:
            del self.memberships[membership.id]

    def remove_membership_by_id(self, tenant_id: UUID, membership_id: UUID) -> None:
        membership = self.memberships.get(membership_id)
        if membership and membership.tenant_id == tenant_id:
            del self.memberships[membership_id]

    def sync_user_memberships(self, *, user_id: UUID, email: str) -> None:
        normalised_email = email.strip().lower()
        for membership_id, membership in list(self.memberships.items()):
            if membership.user_id is None and membership.email == normalised_email:
                self.memberships[membership_id] = membership.model_copy(
                    update={"user_id": user_id}
                )

    def is_member_email(self, email: str) -> bool:
        normalised_email = email.strip().lower()
        return any(m.email == normalised_email for m in self.memberships.values())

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

    def update_project(
        self, tenant_id: UUID, project_id: UUID, command: UpdateProjectCommand
    ) -> Project:
        existing = self.projects.get(project_id)
        if not existing or existing.tenant_id != tenant_id:
            raise ValueError("Project not found.")

        slug_conflict = self.get_project_by_slug(tenant_id, command.slug)
        if slug_conflict and slug_conflict.id != project_id:
            raise ValueError(
                f"Project slug '{command.slug}' is already in use "
                "within this organization."
            )

        updated = existing.model_copy(
            update={
                "name": command.name,
                "slug": command.slug,
                "description": command.description,
                "is_public": command.is_public,
                "updated_at": datetime.now(UTC),
            }
        )
        self.projects[project_id] = updated
        return updated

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


class SupabaseTenantRepository:
    """Server-only multi-tenant adapter backed by Supabase SECURITY DEFINER RPCs."""

    def __init__(self, client: Client) -> None:
        self._client = client

    def get_organization_by_id(self, tenant_id: UUID) -> Organization | None:
        data = (
            self._client.rpc(
                "tenant_get_organization_by_id", {"p_tenant_id": str(tenant_id)}
            )
            .execute()
            .data
        )
        row = _optional_single_result(data)
        return Organization.model_validate(row) if row else None

    def get_organization_by_slug(self, slug: str) -> Organization | None:
        data = (
            self._client.rpc(
                "tenant_get_organization_by_slug", {"p_slug": slug.strip().lower()}
            )
            .execute()
            .data
        )
        row = _optional_single_result(data)
        return Organization.model_validate(row) if row else None

    def create_organization(
        self,
        command: CreateOrganizationCommand,
        *,
        owner_user_id: UUID | None,
        owner_email: str,
    ) -> Organization:
        data = (
            self._client.rpc(
                "tenant_create_organization",
                {
                    "p_name": command.name,
                    "p_slug": command.slug,
                    "p_owner_user_id": str(owner_user_id) if owner_user_id else None,
                    "p_owner_email": owner_email.strip().lower(),
                },
            )
            .execute()
            .data
        )
        return Organization.model_validate(_single_result(data))

    def update_organization(
        self, tenant_id: UUID, command: UpdateOrganizationCommand
    ) -> Organization:
        data = (
            self._client.rpc(
                "tenant_update_organization",
                {
                    "p_tenant_id": str(tenant_id),
                    "p_name": command.name,
                    "p_slug": command.slug,
                    "p_logo_url": command.logo_url,
                },
            )
            .execute()
            .data
        )
        return Organization.model_validate(_single_result(data))

    def delete_organization(self, tenant_id: UUID) -> None:
        self._client.rpc(
            "tenant_delete_organization", {"p_tenant_id": str(tenant_id)}
        ).execute()

    def list_all_organizations(self) -> list[OrganizationOverview]:
        data = self._client.rpc("tenant_list_all_organizations").execute().data
        return [OrganizationOverview.model_validate(item) for item in data or []]

    def list_user_organizations(
        self, user_id: UUID, *, email: str | None = None
    ) -> list[Organization]:
        data = (
            self._client.rpc(
                "tenant_list_user_organizations",
                {
                    "p_user_id": str(user_id),
                    "p_email": email.strip().lower() if email else None,
                },
            )
            .execute()
            .data
        )
        return [Organization.model_validate(item) for item in data or []]

    def get_membership(self, tenant_id: UUID, user_id: UUID) -> TenantMembership | None:
        data = (
            self._client.rpc(
                "tenant_get_membership",
                {"p_tenant_id": str(tenant_id), "p_user_id": str(user_id)},
            )
            .execute()
            .data
        )
        row = _optional_single_result(data)
        return TenantMembership.model_validate(row) if row else None

    def list_memberships(self, tenant_id: UUID) -> list[TenantMembership]:
        data = (
            self._client.rpc("tenant_list_memberships", {"p_tenant_id": str(tenant_id)})
            .execute()
            .data
        )
        return [TenantMembership.model_validate(item) for item in data or []]

    def add_membership(
        self,
        tenant_id: UUID,
        *,
        user_id: UUID | None,
        email: str,
        role: TenantRole,
        display_name: str | None = None,
    ) -> TenantMembership:
        data = (
            self._client.rpc(
                "tenant_add_membership",
                {
                    "p_tenant_id": str(tenant_id),
                    "p_user_id": str(user_id) if user_id else None,
                    "p_email": email.strip().lower(),
                    "p_role": role.value,
                    "p_display_name": display_name,
                },
            )
            .execute()
            .data
        )
        return TenantMembership.model_validate(_single_result(data))

    def update_membership_role(
        self, tenant_id: UUID, user_id: UUID, role: TenantRole
    ) -> TenantMembership:
        membership = self.get_membership(tenant_id, user_id)
        if not membership:
            raise ValueError("Membership not found.")
        return self.update_membership_role_by_id(tenant_id, membership.id, role)

    def update_membership_role_by_id(
        self, tenant_id: UUID, membership_id: UUID, role: TenantRole
    ) -> TenantMembership:
        data = (
            self._client.rpc(
                "tenant_update_membership_role_by_id",
                {
                    "p_tenant_id": str(tenant_id),
                    "p_membership_id": str(membership_id),
                    "p_role": role.value,
                },
            )
            .execute()
            .data
        )
        return TenantMembership.model_validate(_single_result(data))

    def remove_membership(self, tenant_id: UUID, user_id: UUID) -> None:
        membership = self.get_membership(tenant_id, user_id)
        if membership:
            self.remove_membership_by_id(tenant_id, membership.id)

    def remove_membership_by_id(self, tenant_id: UUID, membership_id: UUID) -> None:
        self._client.rpc(
            "tenant_remove_membership_by_id",
            {"p_tenant_id": str(tenant_id), "p_membership_id": str(membership_id)},
        ).execute()

    def sync_user_memberships(self, *, user_id: UUID, email: str) -> None:
        self._client.rpc(
            "tenant_sync_user_memberships",
            {"p_user_id": str(user_id), "p_email": email.strip().lower()},
        ).execute()

    def is_member_email(self, email: str) -> bool:
        data = (
            self._client.rpc(
                "tenant_is_member_email", {"p_email": email.strip().lower()}
            )
            .execute()
            .data
        )
        return bool(data)

    def create_project(self, tenant_id: UUID, command: CreateProjectCommand) -> Project:
        data = (
            self._client.rpc(
                "tenant_create_project",
                {
                    "p_tenant_id": str(tenant_id),
                    "p_name": command.name,
                    "p_slug": command.slug,
                    "p_description": command.description,
                    "p_is_public": command.is_public,
                },
            )
            .execute()
            .data
        )
        return Project.model_validate(_single_result(data))

    def update_project(
        self, tenant_id: UUID, project_id: UUID, command: UpdateProjectCommand
    ) -> Project:
        data = (
            self._client.rpc(
                "tenant_update_project",
                {
                    "p_tenant_id": str(tenant_id),
                    "p_project_id": str(project_id),
                    "p_name": command.name,
                    "p_slug": command.slug,
                    "p_description": command.description,
                    "p_is_public": command.is_public,
                },
            )
            .execute()
            .data
        )
        return Project.model_validate(_single_result(data))

    def get_project_by_slug(self, tenant_id: UUID, slug: str) -> Project | None:
        data = (
            self._client.rpc(
                "tenant_get_project_by_slug",
                {"p_tenant_id": str(tenant_id), "p_slug": slug.strip().lower()},
            )
            .execute()
            .data
        )
        row = _optional_single_result(data)
        return Project.model_validate(row) if row else None

    def get_project_by_id(self, project_id: UUID) -> Project | None:
        data = (
            self._client.rpc(
                "tenant_get_project_by_id", {"p_project_id": str(project_id)}
            )
            .execute()
            .data
        )
        row = _optional_single_result(data)
        return Project.model_validate(row) if row else None

    def list_projects(self, tenant_id: UUID) -> list[Project]:
        data = (
            self._client.rpc("tenant_list_projects", {"p_tenant_id": str(tenant_id)})
            .execute()
            .data
        )
        return [Project.model_validate(item) for item in data or []]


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
        owner_user_id: UUID | None,
        owner_email: str,
    ) -> Organization:
        return self._repository.create_organization(
            command, owner_user_id=owner_user_id, owner_email=owner_email
        )

    def update_organization(
        self, tenant_id: UUID, command: UpdateOrganizationCommand
    ) -> Organization:
        return self._repository.update_organization(tenant_id, command)

    def delete_organization(self, tenant_id: UUID) -> None:
        self._repository.delete_organization(tenant_id)

    def list_all_organizations(self) -> list[OrganizationOverview]:
        return self._repository.list_all_organizations()

    def list_user_organizations(
        self, user_id: UUID, *, email: str | None = None
    ) -> list[Organization]:
        return self._repository.list_user_organizations(user_id, email=email)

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
        return self._repository.add_membership(
            tenant_id=tenant_id,
            user_id=assigned_user_id,
            email=command.email,
            role=command.role,
            display_name=command.display_name,
        )

    def update_member_role(
        self, tenant_id: UUID, target_user_id: UUID, role: TenantRole
    ) -> TenantMembership:
        return self._repository.update_membership_role(tenant_id, target_user_id, role)

    def update_member_role_by_id(
        self, tenant_id: UUID, membership_id: UUID, role: TenantRole
    ) -> TenantMembership:
        return self._repository.update_membership_role_by_id(
            tenant_id, membership_id, role
        )

    def remove_member(self, tenant_id: UUID, target_user_id: UUID) -> None:
        self._repository.remove_membership(tenant_id, target_user_id)

    def remove_member_by_id(self, tenant_id: UUID, membership_id: UUID) -> None:
        self._repository.remove_membership_by_id(tenant_id, membership_id)

    def sync_user_memberships(self, *, user_id: UUID, email: str) -> None:
        self._repository.sync_user_memberships(user_id=user_id, email=email)

    def is_member_email(self, email: str) -> bool:
        return self._repository.is_member_email(email)

    def create_project(self, tenant_id: UUID, command: CreateProjectCommand) -> Project:
        return self._repository.create_project(tenant_id, command)

    def update_project(
        self, tenant_id: UUID, project_id: UUID, command: UpdateProjectCommand
    ) -> Project:
        return self._repository.update_project(tenant_id, project_id, command)

    def get_project_by_slug(self, tenant_id: UUID, slug: str) -> Project | None:
        return self._repository.get_project_by_slug(tenant_id, slug)

    def get_project_by_id(self, project_id: UUID) -> Project | None:
        return self._repository.get_project_by_id(project_id)

    def list_projects(self, tenant_id: UUID) -> list[Project]:
        return self._repository.list_projects(tenant_id)


def _single_result(data: Any) -> dict[str, Any]:
    if isinstance(data, list):
        if len(data) != 1:
            raise RuntimeError("Tenant operation did not return exactly one row.")
        return data[0]
    if isinstance(data, dict):
        return data
    raise RuntimeError("Tenant operation returned an unexpected response.")


def _optional_single_result(data: Any) -> dict[str, Any] | None:
    if isinstance(data, list):
        return data[0] if data else None
    if isinstance(data, dict):
        return data
    return None
