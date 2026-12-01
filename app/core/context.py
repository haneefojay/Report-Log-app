from __future__ import annotations

from contextvars import ContextVar, Token
from uuid import UUID

from app.domain.tenants import Organization, Project, TenantContext, TenantRole

_tenant_context_var: ContextVar[TenantContext | None] = ContextVar(
    "tenant_context", default=None
)


def get_current_tenant_context() -> TenantContext | None:
    """Return the active tenant context for the current asynchronous request."""
    return _tenant_context_var.get()


def set_current_tenant_context(context: TenantContext | None) -> Token:
    """Set the active tenant context for the current request scope."""
    return _tenant_context_var.set(context)


def reset_current_tenant_context(token: Token) -> None:
    """Reset the tenant context back to its previous state."""
    _tenant_context_var.reset(token)


def get_current_tenant() -> Organization | None:
    context = get_current_tenant_context()
    return context.tenant if context else None


def get_current_tenant_id() -> UUID | None:
    context = get_current_tenant_context()
    return context.tenant_id if context else None


def get_current_project() -> Project | None:
    context = get_current_tenant_context()
    return context.project if context else None


def get_current_project_id() -> UUID | None:
    context = get_current_tenant_context()
    return context.project_id if context else None


def get_current_tenant_role() -> TenantRole | None:
    context = get_current_tenant_context()
    return context.role if context else None
