from __future__ import annotations

from secrets import token_urlsafe

from fastapi import FastAPI
from starlette.middleware.sessions import SessionMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.core.config import Settings, get_settings
from app.core.middleware import TenantContextMiddleware
from app.core.security import SecurityHeadersMiddleware
from app.core.supabase import create_server_supabase_client
from app.routes.manage import router as manage_router
from app.routes.public import router as public_router
from app.routes.system import router as system_router
from app.services.attachments import (
    AttachmentStorage,
    AttachmentUploadService,
    InMemoryAttachmentStorage,
    SupabaseAttachmentStorage,
)
from app.services.management import ManagementService, SupabaseManagementRepository
from app.services.management_auth import ManagementAuthenticationService
from app.services.rate_limit import FixedWindowRateLimiter
from app.services.report_service import InMemoryReportRepository, ReportService
from app.services.supabase_reports import SupabaseReportRepository
from app.services.tenant_service import (
    InMemoryTenantRepository,
    SupabaseTenantRepository,
    TenantService,
)
from app.web import static_files


def create_app(
    settings: Settings | None = None,
    *,
    report_service: ReportService | None = None,
    attachment_storage: AttachmentStorage | None = None,
    tenant_service: TenantService | None = None,
    public_rate_limiter: FixedWindowRateLimiter | None = None,
    management_login_rate_limiter: FixedWindowRateLimiter | None = None,
) -> FastAPI:
    """Create the application without creating external clients at import time."""

    app_settings = settings or get_settings()
    app = FastAPI(
        title="Feedback & Issue Tracker",
        summary="A lightweight closed-testing feedback and issue tracker.",
        version="0.1.0",
        docs_url="/docs" if app_settings.app_environment != "production" else None,
        redoc_url=None,
    )
    app.state.settings = app_settings
    # Starlette runs the most recently added middleware first, so these are
    # registered innermost → outermost: the tenant context needs the session,
    # and the host check should reject requests before anything else runs.
    app.add_middleware(TenantContextMiddleware)
    session_secret = (
        app_settings.app_session_secret.get_secret_value()
        if app_settings.app_session_secret is not None
        else token_urlsafe(48)
    )
    app.add_middleware(
        SessionMiddleware,
        secret_key=session_secret,
        session_cookie="feedback_tracker_session",
        max_age=8 * 60 * 60,
        same_site="lax",
        https_only=app_settings.app_environment == "production",
    )
    app.add_middleware(SecurityHeadersMiddleware)
    if app_settings.app_environment == "production":
        app.add_middleware(
            TrustedHostMiddleware,
            allowed_hosts=list(app_settings.app_allowed_hosts),
        )
    _configure_public_submission_services(
        app,
        report_service=report_service,
        attachment_storage=attachment_storage,
        tenant_service=tenant_service,
        public_rate_limiter=public_rate_limiter,
        management_login_rate_limiter=management_login_rate_limiter,
    )
    app.mount("/static", static_files, name="static")
    app.include_router(system_router)
    app.include_router(public_router)
    app.include_router(manage_router)
    return app


def _configure_public_submission_services(
    app: FastAPI,
    *,
    report_service: ReportService | None,
    attachment_storage: AttachmentStorage | None,
    tenant_service: TenantService | None,
    public_rate_limiter: FixedWindowRateLimiter | None,
    management_login_rate_limiter: FixedWindowRateLimiter | None,
) -> None:
    settings: Settings = app.state.settings
    if report_service is None:
        if settings.has_supabase_configuration:
            client = create_server_supabase_client(settings)
            app.state.supabase_client = client
            repository = SupabaseReportRepository(client)
            report_service = ReportService(repository)
            attachment_storage = attachment_storage or SupabaseAttachmentStorage(client)
        else:
            repository = InMemoryReportRepository()
            report_service = ReportService(repository)
            attachment_storage = attachment_storage or InMemoryAttachmentStorage()
        app.state.report_repository = repository

    if tenant_service is None:
        supabase_client = getattr(app.state, "supabase_client", None)
        if supabase_client is not None:
            tenant_repository = SupabaseTenantRepository(supabase_client)
        elif settings.has_supabase_configuration:
            client = create_server_supabase_client(settings)
            app.state.supabase_client = client
            tenant_repository = SupabaseTenantRepository(client)
        else:
            tenant_repository = InMemoryTenantRepository()
        tenant_service = TenantService(tenant_repository)
    app.state.tenant_service = tenant_service

    app.state.report_service = report_service
    app.state.attachment_upload_service = AttachmentUploadService(
        max_attachments=settings.max_attachments_per_report,
        max_attachment_bytes=settings.max_attachment_bytes,
        max_total_bytes=settings.max_report_attachment_bytes,
    )
    app.state.attachment_storage = attachment_storage or InMemoryAttachmentStorage()
    app.state.public_rate_limiter = public_rate_limiter or FixedWindowRateLimiter(
        limit=settings.public_submission_rate_limit,
        window_seconds=settings.public_submission_rate_window_seconds,
    )
    app.state.management_login_rate_limiter = (
        management_login_rate_limiter
        or FixedWindowRateLimiter(
            limit=settings.management_login_rate_limit,
            window_seconds=settings.management_login_rate_window_seconds,
        )
    )
    _configure_management_services(app)


def _configure_management_services(app: FastAPI) -> None:
    settings: Settings = app.state.settings
    client = getattr(app.state, "supabase_client", None)
    if client is None or not settings.management_is_configured:
        app.state.management_service = None
        app.state.management_auth_service = None
        return

    management_service = ManagementService(SupabaseManagementRepository(client))
    app.state.management_service = management_service
    app.state.management_auth_service = ManagementAuthenticationService(
        client,
        management_service,
        administrator_email=settings.app_administrator_email or "",
        public_url=str(settings.app_public_url),
        signup_mode=settings.app_signup_mode,
        tenant_service=getattr(app.state, "tenant_service", None),
    )


app = create_app()
