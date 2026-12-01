from __future__ import annotations

import re
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

_SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


class TenantRole(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    MANAGER = "manager"
    VIEWER = "viewer"

    @property
    def can_manage_settings(self) -> bool:
        return self in {TenantRole.OWNER, TenantRole.ADMIN}

    @property
    def can_triage(self) -> bool:
        return self in {TenantRole.OWNER, TenantRole.ADMIN, TenantRole.MANAGER}

    @property
    def is_owner(self) -> bool:
        return self is TenantRole.OWNER


class Organization(BaseModel):
    """The root boundary for a tenant workspace, billing, and team memberships."""

    model_config = ConfigDict(extra="ignore")

    id: UUID
    name: str = Field(min_length=1, max_length=160)
    slug: str = Field(
        min_length=2, max_length=64, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
    )
    logo_url: str | None = None
    settings: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class Project(BaseModel):
    """A specific platform or product under test within an organization."""

    model_config = ConfigDict(extra="ignore")

    id: UUID
    tenant_id: UUID
    name: str = Field(min_length=1, max_length=160)
    slug: str = Field(
        min_length=2, max_length=64, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
    )
    description: str | None = None
    is_public: bool = True
    created_at: datetime
    updated_at: datetime


class TenantMembership(BaseModel):
    """Associates a user with an organization and assigns their RBAC role."""

    model_config = ConfigDict(extra="ignore")

    id: UUID
    tenant_id: UUID
    user_id: UUID
    email: str
    display_name: str | None = None
    role: TenantRole
    created_at: datetime


class TenantContext(BaseModel):
    """Active request context identifying the current organization and project."""

    model_config = ConfigDict(extra="ignore")

    tenant: Organization
    project: Project | None = None
    membership: TenantMembership | None = None

    @property
    def tenant_id(self) -> UUID:
        return self.tenant.id

    @property
    def project_id(self) -> UUID | None:
        return self.project.id if self.project else None

    @property
    def role(self) -> TenantRole | None:
        return self.membership.role if self.membership else None


class CreateOrganizationCommand(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=160)
    slug: str = Field(min_length=2, max_length=64)

    @field_validator("slug")
    @classmethod
    def validate_slug(cls, value: str) -> str:
        normalised = value.strip().lower()
        if not _SLUG_PATTERN.match(normalised):
            raise ValueError(
                "Organization slug must contain only lowercase letters, "
                "numbers, and single hyphens."
            )
        return normalised


class CreateProjectCommand(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=160)
    slug: str = Field(min_length=2, max_length=64)
    description: str | None = Field(default=None, max_length=1000)
    is_public: bool = True

    @field_validator("slug")
    @classmethod
    def validate_slug(cls, value: str) -> str:
        normalised = value.strip().lower()
        if not _SLUG_PATTERN.match(normalised):
            raise ValueError(
                "Project slug must contain only lowercase letters, "
                "numbers, and single hyphens."
            )
        return normalised


class InviteMemberCommand(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    email: str = Field(min_length=3, max_length=254)
    role: TenantRole = TenantRole.VIEWER

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        normalised = value.strip().lower()
        if not _EMAIL_PATTERN.fullmatch(normalised):
            raise ValueError("Enter a valid email address.")
        return normalised
