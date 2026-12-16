from __future__ import annotations

import logging
from typing import TYPE_CHECKING
from uuid import UUID

from fastapi import HTTPException, Request, status
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.context import (
    reset_current_tenant_context,
    set_current_tenant_context,
)
from app.domain.tenants import TenantContext, TenantRole

if TYPE_CHECKING:
    from app.services.tenant_service import TenantService

logger = logging.getLogger(__name__)

# Requests that never need an organization context (and should never wait on,
# or fail because of, a tenant lookup).
_SKIPPED_PATH_PREFIXES = ("/static/", "/health")


class TenantContextMiddleware:
    """ASGI middleware managing request-scoped tenant ContextVar."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        request = Request(scope)
        context = None
        if not request.url.path.startswith(_SKIPPED_PATH_PREFIXES):
            try:
                context = resolve_request_tenant(request)
            except Exception:
                logger.warning("Unable to resolve the tenant context for a request.")
                context = None
        token = set_current_tenant_context(context)
        try:
            await self.app(scope, receive, send)
        finally:
            reset_current_tenant_context(token)


def get_tenant_service(request: Request) -> TenantService | None:
    return getattr(request.app.state, "tenant_service", None)


def resolve_request_tenant(request: Request) -> TenantContext | None:
    """Resolve active tenant from session, header, or route parameters."""
    tenant_service = get_tenant_service(request)
    if tenant_service is None:
        return None

    tenant = None
    project = None
    membership = None

    # 1. Header resolution (useful for API keys and automated testing pipelines)
    tenant_slug_header = request.headers.get("x-tenant-slug")
    if tenant_slug_header:
        tenant = tenant_service.get_organization_by_slug(tenant_slug_header)

    # 2. Session resolution (active organization in management workspace)
    session = request.scope.get("session")
    if tenant is None and isinstance(session, dict):
        session_tenant_slug = session.get("active_tenant_slug")
        if session_tenant_slug:
            tenant = tenant_service.get_organization_by_slug(session_tenant_slug)

    # 3. Path parameter resolution (when route contains org_slug)
    if tenant is None and "org_slug" in request.path_params:
        tenant = tenant_service.get_organization_by_slug(
            request.path_params["org_slug"]
        )

    if tenant is None:
        return None

    # Optional project resolution from path or header
    if "project_slug" in request.path_params:
        project = tenant_service.get_project_by_slug(
            tenant.id, request.path_params["project_slug"]
        )

    # Membership resolution if current user exists
    user_id_raw = session.get("internal_user_id") if isinstance(session, dict) else None
    if user_id_raw:
        try:
            user_id = UUID(str(user_id_raw))
            membership = tenant_service.get_user_membership(tenant.id, user_id)
        except (ValueError, TypeError):
            membership = None

    context = TenantContext(tenant=tenant, project=project, membership=membership)
    set_current_tenant_context(context)
    request.state.tenant_context = context
    return context


async def require_tenant(request: Request) -> TenantContext:
    """Dependency that ensures a tenant is active for the current route."""
    context = getattr(request.state, "tenant_context", None) or resolve_request_tenant(
        request
    )
    if context is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization not found or not specified.",
        )
    return context


def require_tenant_permission(min_role: TenantRole):
    """Enforces role-based access control within the active tenant."""

    async def dependency(request: Request) -> TenantContext:
        context = await require_tenant(request)
        if context.membership is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You are not a member of this organization.",
            )

        role_hierarchy = {
            TenantRole.VIEWER: 1,
            TenantRole.MANAGER: 2,
            TenantRole.ADMIN: 3,
            TenantRole.OWNER: 4,
        }

        user_level = role_hierarchy.get(context.membership.role, 0)
        required_level = role_hierarchy.get(min_role, 0)

        if user_level < required_level:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to perform this action.",
            )
        return context

    return dependency
