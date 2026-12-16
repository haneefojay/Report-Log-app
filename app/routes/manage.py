from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Form, Path, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field, ValidationError

from app.core.security import csrf_token_is_valid, ensure_csrf_token
from app.domain.management import (
    AccessDirectoryCommand,
    AccessSubjectType,
    InternalUser,
    ReportActionCommand,
)
from app.domain.reports import InternalRole, ReportStatus, ReportType, StoredAttachment
from app.domain.tenants import (
    CreateOrganizationCommand,
    CreateProjectCommand,
    InviteMemberCommand,
    Organization,
    TenantMembership,
    TenantRole,
    UpdateOrganizationCommand,
    UpdateProjectCommand,
)
from app.services.attachments import AttachmentStorage, AttachmentStorageError
from app.services.management import ManagementService
from app.services.management_auth import (
    ManagementAuthenticationError,
    ManagementAuthenticationService,
)
from app.services.tenant_service import TenantService
from app.web import templates

# Query value for reports that belong to no organization. Underscores are not
# allowed in organization slugs, so this can never collide with a real one.
UNASSIGNED_SCOPE = "_unassigned"

router = APIRouter(prefix="/manage", tags=["internal management"])
logger = logging.getLogger(__name__)


class AccessTokenPayload(BaseModel):
    access_token: str = Field(min_length=20, max_length=10_000)


def get_management_service(request: Request) -> ManagementService | None:
    return getattr(request.app.state, "management_service", None)


def get_management_auth_service(
    request: Request,
) -> ManagementAuthenticationService | None:
    return getattr(request.app.state, "management_auth_service", None)


def get_attachment_storage(request: Request) -> AttachmentStorage:
    return request.app.state.attachment_storage


def get_management_login_rate_limiter(request: Request):
    return request.app.state.management_login_rate_limiter


def get_tenant_service(request: Request) -> TenantService | None:
    return getattr(request.app.state, "tenant_service", None)


@router.get("/login", response_class=HTMLResponse, response_model=None)
def show_login(
    request: Request,
    mode: Annotated[str | None, Query(max_length=16)] = None,
) -> HTMLResponse | RedirectResponse:
    if _current_user(request) is not None:
        return RedirectResponse(url=request.url_for("manage_reports"), status_code=303)
    return _login_response(request, mode=mode or "")


@router.post("/login", response_class=HTMLResponse)
def request_login_link(
    request: Request,
    email: Annotated[str, Form(max_length=254)],
) -> HTMLResponse:
    auth_service = get_management_auth_service(request)
    if auth_service is None:
        return _login_response(
            request,
            status_code=503,
            error="Internal access has not been configured yet.",
        )
    retry_after = get_management_login_rate_limiter(request).try_acquire(
        _client_address(request)
    )
    if retry_after is not None:
        response = _login_response(
            request,
            email=email,
            error="Please wait a few minutes before requesting another sign-in link.",
            status_code=429,
        )
        response.headers["Retry-After"] = str(retry_after)
        return response
    try:
        auth_service.request_magic_link(email)
    except ManagementAuthenticationError as error:
        return _login_response(request, email=email, error=str(error))
    except Exception:
        logger.exception("Unable to send management magic link.")
        return _login_response(
            request,
            email=email,
            status_code=503,
            error="We could not send a sign-in link. Please try again shortly.",
        )

    return _login_response(request, email=email, sent=True)


@router.get("/auth/callback", response_class=HTMLResponse, response_model=None)
def auth_callback(
    request: Request,
    token_hash: Annotated[str | None, Query(max_length=2_048)] = None,
    token_type: Annotated[str | None, Query(alias="type", max_length=32)] = None,
) -> HTMLResponse | RedirectResponse:
    if token_hash and token_type:
        auth_service = get_management_auth_service(request)
        if auth_service is None:
            return _login_response(
                request,
                status_code=503,
                error="Internal access has not been configured yet.",
            )
        try:
            internal_user = auth_service.establish_from_token_hash(
                token_hash, token_type
            )
        except ManagementAuthenticationError as error:
            return _login_response(request, error=str(error))
        _start_session(request, internal_user)
        return RedirectResponse(url=request.url_for("manage_reports"), status_code=303)

    return templates.TemplateResponse(
        request=request,
        name="manage/auth_callback.html",
    )


@router.post("/auth/session")
def establish_session_from_fragment(
    request: Request,
    payload: Annotated[AccessTokenPayload, Body()],
) -> JSONResponse:
    auth_service = get_management_auth_service(request)
    if auth_service is None:
        return JSONResponse(
            {"error": "Internal access has not been configured yet."}, status_code=503
        )
    try:
        internal_user = auth_service.establish_from_access_token(payload.access_token)
    except ManagementAuthenticationError as error:
        return JSONResponse({"error": str(error)}, status_code=401)
    _start_session(request, internal_user)
    return JSONResponse({"redirect_to": str(request.url_for("manage_reports"))})


@router.post("/logout")
def logout(
    request: Request,
    csrf_token: Annotated[str | None, Form(max_length=200)] = None,
) -> RedirectResponse:
    if not csrf_token_is_valid(request, csrf_token):
        return RedirectResponse(url=request.url_for("show_login"), status_code=303)
    request.session.clear()
    return RedirectResponse(url=request.url_for("show_login"), status_code=303)


@router.get("/reports", response_class=HTMLResponse, response_model=None)
def manage_reports(
    request: Request,
    search: Annotated[str | None, Query(max_length=250)] = None,
    status: Annotated[str | None, Query(max_length=32)] = None,
    report_type: Annotated[str | None, Query(max_length=32)] = None,
    org: Annotated[str | None, Query(max_length=64)] = None,
    project: Annotated[str | None, Query(max_length=64)] = None,
) -> HTMLResponse | RedirectResponse:
    current_user = _require_current_user_or_redirect(request)
    if isinstance(current_user, RedirectResponse):
        return current_user
    management_service = _management_service_or_error(request)
    if management_service is None:
        return _login_response(
            request, status_code=503, error="Internal access is unavailable."
        )

    is_admin = _is_administrator(request, current_user)
    wants_unassigned = (org or "").strip().lower() == UNASSIGNED_SCOPE
    available_orgs, active_org, _, _ = _resolve_org_workspace(
        request,
        current_user,
        requested_slug=None if wants_unassigned else org,
        is_admin=is_admin,
    )
    # Reports sent through the shared /report form belong to no organization.
    # The administrator and legacy access-directory reviewers can still triage
    # them through an "Unassigned reports" scope.
    can_view_unassigned = is_admin or (
        _safe_legacy_entry(management_service, current_user.email) is not None
    )
    if not available_orgs and not can_view_unassigned:
        return RedirectResponse(url=request.url_for("show_onboarding"), status_code=303)
    viewing_unassigned = can_view_unassigned and (
        wants_unassigned or active_org is None
    )
    if viewing_unassigned:
        active_org = None

    tenant_service = get_tenant_service(request)
    projects = []
    selected_project = None
    if active_org is not None:
        request.session["active_tenant_slug"] = active_org.slug
        if tenant_service is not None:
            try:
                projects = tenant_service.list_projects(active_org.id)
            except Exception:
                logger.warning("Unable to load projects for report queue.")
        if project:
            selected_project = next(
                (item for item in projects if item.slug == project.strip().lower()),
                None,
            )

    include_unscoped = viewing_unassigned
    selected_status = _parse_filter(status, ReportStatus)
    selected_type = _parse_filter(report_type, ReportType)
    reports = management_service.list_reports(
        search=search,
        status=selected_status,
        report_type=selected_type,
        tenant_id=active_org.id if active_org else None,
        project_id=selected_project.id if selected_project else None,
        include_unscoped=include_unscoped,
    )
    counts = management_service.count_reports(
        tenant_id=active_org.id if active_org else None,
        project_id=selected_project.id if selected_project else None,
        include_unscoped=include_unscoped,
    )
    unresolved_count = sum(
        counts[item]
        for item in (
            ReportStatus.NEW,
            ReportStatus.REVIEWING,
            ReportStatus.IN_PROGRESS,
            ReportStatus.CANNOT_REPRODUCE,
            ReportStatus.DEFERRED,
        )
    )
    public_form_path = (
        f"/submit/{active_org.slug}/{selected_project.slug}"
        if active_org and selected_project
        else (
            f"/submit/{active_org.slug}/{projects[0].slug}"
            if active_org and projects
            else str(request.url_for("show_report_form"))
        )
    )
    return templates.TemplateResponse(
        request=request,
        name="manage/reports.html",
        context={
            "current_user": current_user,
            "reports": reports,
            "counts": counts,
            "unresolved_count": unresolved_count,
            "search": search or "",
            "selected_status": selected_status.value if selected_status else "",
            "selected_type": selected_type.value if selected_type else "",
            "selected_project": selected_project.slug if selected_project else "",
            "statuses": list(ReportStatus),
            "report_types": list(ReportType),
            "csrf_token": ensure_csrf_token(request),
            "is_administrator": is_admin,
            "available_orgs": available_orgs,
            "active_org": active_org,
            "projects": projects,
            "public_form_path": public_form_path,
            "active_org_name": (
                active_org.name if active_org else "Unassigned reports"
            ),
            "can_view_unassigned": can_view_unassigned,
            "viewing_unassigned": viewing_unassigned,
            "unassigned_scope": UNASSIGNED_SCOPE,
            "scope_slug": UNASSIGNED_SCOPE if viewing_unassigned else active_org.slug,
        },
    )


@router.get("/reports/{reference}", response_class=HTMLResponse, response_model=None)
def manage_report_detail(
    request: Request,
    reference: Annotated[str, Path(pattern=r"^RPT-\d{8}-[A-Z0-9]{8}$")],
    action_error: Annotated[str | None, Query(max_length=500)] = None,
) -> HTMLResponse | RedirectResponse:
    current_user = _require_current_user_or_redirect(request)
    if isinstance(current_user, RedirectResponse):
        return current_user
    management_service = _management_service_or_error(request)
    if management_service is None:
        return _login_response(
            request, status_code=503, error="Internal access is unavailable."
        )
    detail = management_service.get_report_detail(reference)
    if detail is None or not _can_access_report(
        request, management_service, current_user, detail.report
    ):
        return templates.TemplateResponse(
            request=request,
            name="manage/not_found.html",
            context={"current_user": current_user, "reference": reference},
            status_code=404,
        )
    preview_urls = _create_preview_urls(request, detail.attachments)
    return templates.TemplateResponse(
        request=request,
        name="manage/report_detail.html",
        context={
            "current_user": current_user,
            "detail": detail,
            "statuses": list(ReportStatus),
            "action_error": action_error,
            "csrf_token": ensure_csrf_token(request),
            "preview_urls": preview_urls,
            "preview_kinds": {
                attachment.id: preview_kind
                for attachment in detail.attachments
                if (preview_kind := _preview_kind(attachment.mime_type))
            },
            "is_administrator": _is_administrator(request, current_user),
            "can_triage": _can_triage_report(request, current_user, detail.report),
            "active_org_name": _active_org_display_name(request),
            **_report_scope_names(request, detail.report),
        },
    )


def _report_scope_names(request: Request, report) -> dict[str, str | None]:
    """Names of the report's own organization and project, for its breadcrumb."""
    names: dict[str, str | None] = {
        "report_org_name": None,
        "report_project_name": None,
    }
    tenant_service = get_tenant_service(request)
    if tenant_service is None or report.tenant_id is None:
        return names
    try:
        org = tenant_service.get_organization_by_id(report.tenant_id)
        project = (
            tenant_service.get_project_by_id(report.project_id)
            if report.project_id
            else None
        )
    except Exception:
        logger.warning("Unable to load organization names for a report.")
        return names
    names["report_org_name"] = org.name if org else None
    names["report_project_name"] = project.name if project else None
    return names


@router.get("/access", response_class=HTMLResponse, response_model=None)
def manage_access_directory(
    request: Request,
    error: Annotated[str | None, Query(max_length=500)] = None,
    notice: Annotated[str | None, Query(max_length=200)] = None,
) -> HTMLResponse | RedirectResponse:
    current_user = _require_current_user_or_redirect(request)
    if isinstance(current_user, RedirectResponse):
        return current_user
    if not _is_administrator(request, current_user):
        return _access_denied_response(request, current_user)
    management_service = _management_service_or_error(request)
    if management_service is None:
        return _login_response(
            request, status_code=503, error="Internal access is unavailable."
        )
    entries = management_service.list_access_directory()
    return templates.TemplateResponse(
        request=request,
        name="manage/access_directory.html",
        context={
            "current_user": current_user,
            "is_administrator": True,
            "entries": entries,
            "subject_types": list(AccessSubjectType),
            "internal_roles": list(InternalRole),
            "error": error,
            "notice": notice,
            "csrf_token": ensure_csrf_token(request),
            "active_org_name": _active_org_display_name(request),
        },
    )


@router.post("/access", response_class=HTMLResponse, response_model=None)
def create_access_directory_entry(
    request: Request,
    email: Annotated[str, Form(max_length=254)],
    display_name: Annotated[str | None, Form(max_length=160)] = None,
    subject_type: Annotated[str, Form(max_length=16)] = "tester",
    internal_role: Annotated[str | None, Form(max_length=16)] = None,
    csrf_token: Annotated[str | None, Form(max_length=200)] = None,
) -> RedirectResponse | HTMLResponse:
    return _save_access_directory_entry(
        request,
        entry_id=None,
        email=email,
        display_name=display_name,
        subject_type=subject_type,
        internal_role=internal_role,
        csrf_token=csrf_token,
    )


@router.post("/access/{entry_id}", response_class=HTMLResponse, response_model=None)
def update_access_directory_entry(
    request: Request,
    entry_id: UUID,
    email: Annotated[str, Form(max_length=254)],
    display_name: Annotated[str | None, Form(max_length=160)] = None,
    subject_type: Annotated[str, Form(max_length=16)] = "tester",
    internal_role: Annotated[str | None, Form(max_length=16)] = None,
    csrf_token: Annotated[str | None, Form(max_length=200)] = None,
) -> RedirectResponse | HTMLResponse:
    return _save_access_directory_entry(
        request,
        entry_id=entry_id,
        email=email,
        display_name=display_name,
        subject_type=subject_type,
        internal_role=internal_role,
        csrf_token=csrf_token,
    )


@router.post(
    "/access/{entry_id}/remove", response_class=HTMLResponse, response_model=None
)
def deactivate_access_directory_entry(
    request: Request,
    entry_id: UUID,
    csrf_token: Annotated[str | None, Form(max_length=200)] = None,
) -> RedirectResponse | HTMLResponse:
    current_user = _require_current_user_or_redirect(request)
    if isinstance(current_user, RedirectResponse):
        return current_user
    if not _is_administrator(request, current_user):
        return _access_denied_response(request, current_user)
    if not csrf_token_is_valid(request, csrf_token):
        return _access_redirect(
            "Your session expired. Reload the directory and try again."
        )
    management_service = _management_service_or_error(request)
    if management_service is None:
        return _access_redirect("Internal access is unavailable.")
    try:
        management_service.deactivate_access_entry(
            entry_id=entry_id, actor=current_user
        )
    except Exception:
        logger.exception("Unable to deactivate access directory entry.")
        return _access_redirect("We could not remove this record. Please try again.")
    return _access_redirect(notice="Record removed from the active directory.")


@router.post("/reports/{reference}/actions", response_class=HTMLResponse)
def update_report(
    request: Request,
    reference: Annotated[str, Path(pattern=r"^RPT-\d{8}-[A-Z0-9]{8}$")],
    new_status: Annotated[str | None, Form(max_length=32)] = None,
    internal_note: Annotated[str | None, Form(max_length=10_000)] = None,
    resolution_note: Annotated[str | None, Form(max_length=10_000)] = None,
    duplicate_reference: Annotated[str | None, Form(max_length=32)] = None,
    csrf_token: Annotated[str | None, Form(max_length=200)] = None,
) -> RedirectResponse:
    current_user = _require_current_user_or_redirect(request)
    if isinstance(current_user, RedirectResponse):
        return current_user
    if not csrf_token_is_valid(request, csrf_token):
        return _detail_redirect(
            reference, "Your session expired. Reload the report and try again."
        )
    management_service = _management_service_or_error(request)
    if management_service is None:
        return _detail_redirect(reference, "Internal access is unavailable.")
    detail = management_service.get_report_detail(reference)
    if detail is None or not _can_access_report(
        request, management_service, current_user, detail.report
    ):
        return _detail_redirect(reference, "Report not found.")
    if not _can_triage_report(request, current_user, detail.report):
        return _detail_redirect(reference, "Only managers can update reports.")
    try:
        action = ReportActionCommand(
            new_status=new_status or None,
            internal_note=internal_note or None,
            resolution_note=resolution_note or None,
            duplicate_reference=duplicate_reference or None,
        )
        management_service.apply_action(
            reference=reference,
            actor=current_user,
            action=action,
            tenant_scoped=detail.report.tenant_id is not None,
        )
    except (ValidationError, ValueError, PermissionError) as error:
        return _detail_redirect(reference, str(error))
    except Exception:
        logger.exception("Unable to apply report action.")
        return _detail_redirect(
            reference, "We could not save that update. Please try again."
        )
    return RedirectResponse(
        url=request.url_for("manage_report_detail", reference=reference),
        status_code=303,
    )


@router.get(
    "/reports/{reference}/attachments/{attachment_id}/view", response_model=None
)
def view_attachment(
    request: Request,
    reference: Annotated[str, Path(pattern=r"^RPT-\d{8}-[A-Z0-9]{8}$")],
    attachment_id: UUID,
) -> RedirectResponse | HTMLResponse:
    return _serve_attachment(request, reference, attachment_id, download=False)


@router.get(
    "/reports/{reference}/attachments/{attachment_id}/download", response_model=None
)
@router.get("/reports/{reference}/attachments/{attachment_id}", response_model=None)
def download_attachment(
    request: Request,
    reference: Annotated[str, Path(pattern=r"^RPT-\d{8}-[A-Z0-9]{8}$")],
    attachment_id: UUID,
) -> RedirectResponse | HTMLResponse:
    return _serve_attachment(request, reference, attachment_id, download=True)


def _serve_attachment(
    request: Request, reference: str, attachment_id: UUID, *, download: bool
) -> RedirectResponse | HTMLResponse:
    current_user = _require_current_user_or_redirect(request)
    if isinstance(current_user, RedirectResponse):
        return current_user
    management_service = _management_service_or_error(request)
    if management_service is None:
        return _login_response(
            request, status_code=503, error="Internal access is unavailable."
        )
    detail = management_service.get_report_detail(reference)
    authorized = detail is not None and _can_access_report(
        request, management_service, current_user, detail.report
    )
    attachment = (
        _find_attachment(detail.attachments, attachment_id) if authorized else None
    )
    if attachment is None:
        return templates.TemplateResponse(
            request=request,
            name="manage/not_found.html",
            context={"current_user": current_user, "reference": reference},
            status_code=404,
        )
    try:
        signed_url = get_attachment_storage(request).create_signed_url(
            attachment, 300, download=download
        )
    except AttachmentStorageError as error:
        return templates.TemplateResponse(
            request=request,
            name="manage/report_detail.html",
            context={
                "current_user": current_user,
                "detail": detail,
                "statuses": list(ReportStatus),
                "action_error": str(error),
                "csrf_token": ensure_csrf_token(request),
                "preview_urls": {},
                "preview_kinds": {},
                "is_administrator": _is_administrator(request, current_user),
                "can_triage": _can_triage_report(request, current_user, detail.report),
                "active_org_name": _active_org_display_name(request),
            },
            status_code=503,
        )
    return RedirectResponse(url=signed_url, status_code=303)


def _login_response(
    request: Request,
    *,
    email: str = "",
    error: str | None = None,
    sent: bool = False,
    status_code: int = 200,
    mode: str = "",
) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="manage/login.html",
        context={
            "email": email,
            "error": error,
            "sent": sent,
            "mode": mode,
            "signup_mode": request.app.state.settings.app_signup_mode,
        },
        status_code=status_code,
    )


def _start_session(request: Request, user: InternalUser) -> None:
    request.session.clear()
    request.session["internal_user_id"] = str(user.id)
    tenant_service = get_tenant_service(request)
    if tenant_service is not None:
        try:
            tenant_service.sync_user_memberships(user_id=user.id, email=user.email)
        except Exception:
            logger.warning("Unable to sync pending tenant memberships during login.")


def _current_user(request: Request) -> InternalUser | None:
    raw_user_id = request.session.get("internal_user_id")
    if not isinstance(raw_user_id, str):
        return None
    management_service = _management_service_or_error(request)
    if management_service is None:
        return None
    try:
        return management_service.get_internal_user(UUID(raw_user_id))
    except (ValueError, TypeError):
        request.session.clear()
        return None
    except Exception:
        logger.exception("Unable to load internal session identity.")
        return None


def _require_current_user_or_redirect(
    request: Request,
) -> InternalUser | RedirectResponse:
    current_user = _current_user(request)
    if current_user is not None:
        return current_user
    request.session.clear()
    return RedirectResponse(url=request.url_for("show_login"), status_code=303)


def _management_service_or_error(request: Request) -> ManagementService | None:
    if not request.app.state.settings.management_is_configured:
        return None
    return get_management_service(request)


def _create_preview_urls(
    request: Request, attachments: list[StoredAttachment]
) -> dict[UUID, str]:
    preview_urls: dict[UUID, str] = {}
    storage = get_attachment_storage(request)
    for attachment in attachments:
        if _preview_kind(attachment.mime_type) is None:
            continue
        try:
            preview_urls[attachment.id] = storage.create_signed_url(
                attachment, 300, download=False
            )
        except AttachmentStorageError:
            logger.warning("Attachment preview URL could not be created.")
    return preview_urls


def _preview_kind(mime_type: str) -> str | None:
    if mime_type.startswith("image/"):
        return "image"
    if mime_type.startswith("video/"):
        return "video"
    if mime_type == "application/pdf":
        return "pdf"
    return None


def _find_attachment(
    attachments: list[StoredAttachment], attachment_id: UUID
) -> StoredAttachment | None:
    return next((item for item in attachments if item.id == attachment_id), None)


def _parse_filter(value: str | None, enum_type: type[ReportStatus] | type[ReportType]):
    if not value:
        return None
    try:
        return enum_type(value)
    except ValueError:
        return None


def _detail_redirect(reference: str, error: str) -> RedirectResponse:
    from urllib.parse import urlencode

    query = urlencode({"action_error": error})
    return RedirectResponse(url=f"/manage/reports/{reference}?{query}", status_code=303)


def _save_access_directory_entry(
    request: Request,
    *,
    entry_id: UUID | None,
    email: str,
    display_name: str | None,
    subject_type: str,
    internal_role: str | None,
    csrf_token: str | None,
) -> RedirectResponse | HTMLResponse:
    current_user = _require_current_user_or_redirect(request)
    if isinstance(current_user, RedirectResponse):
        return current_user
    if not _is_administrator(request, current_user):
        return _access_denied_response(request, current_user)
    if not csrf_token_is_valid(request, csrf_token):
        return _access_redirect(
            "Your session expired. Reload the directory and try again."
        )
    management_service = _management_service_or_error(request)
    if management_service is None:
        return _access_redirect("Internal access is unavailable.")
    try:
        command = AccessDirectoryCommand(
            email=email,
            display_name=display_name or None,
            subject_type=subject_type,
            internal_role=internal_role or None,
        )
        management_service.save_access_entry(
            entry_id=entry_id, command=command, actor=current_user
        )
    except (ValidationError, ValueError) as error:
        return _access_redirect(str(error))
    except Exception:
        logger.exception("Unable to save access directory entry.")
        return _access_redirect("We could not save this record. Please try again.")
    message = "Record updated." if entry_id else "Record added."
    return _access_redirect(notice=message)


def _is_administrator(request: Request, current_user: InternalUser) -> bool:
    configured_email = request.app.state.settings.app_administrator_email
    return (
        bool(configured_email)
        and current_user.email.lower() == configured_email.lower()
    )


def _access_denied_response(
    request: Request, current_user: InternalUser
) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="manage/access_denied.html",
        context={"current_user": current_user, "is_administrator": False},
        status_code=403,
    )


def _access_redirect(
    error: str | None = None, *, notice: str | None = None
) -> RedirectResponse:
    return _redirect_with_feedback("/manage/access", error=error, notice=notice)


def _redirect_with_feedback(
    base_path: str, error: str | None = None, *, notice: str | None = None
) -> RedirectResponse:
    from urllib.parse import urlencode

    query = urlencode(
        {
            key: value
            for key, value in {"error": error, "notice": notice}.items()
            if value
        }
    )
    suffix = f"?{query}" if query else ""
    return RedirectResponse(url=f"{base_path}{suffix}", status_code=303)


def _active_org_display_name(request: Request) -> str | None:
    # Only the signed-in session decides which organization the UI shows; the
    # unauthenticated X-Tenant-Slug header must never influence it.
    slug = request.session.get("active_tenant_slug")
    if isinstance(slug, str) and slug:
        tenant_service = get_tenant_service(request)
        if tenant_service is not None:
            try:
                org = tenant_service.get_organization_by_slug(slug)
                if org is not None:
                    return org.name
            except Exception:
                return slug
    return None


@router.get("/tenants", response_class=HTMLResponse, response_model=None)
def manage_tenants(
    request: Request,
    error: Annotated[str | None, Query(max_length=500)] = None,
    notice: Annotated[str | None, Query(max_length=200)] = None,
) -> HTMLResponse | RedirectResponse:
    current_user = _require_current_user_or_redirect(request)
    if isinstance(current_user, RedirectResponse):
        return current_user
    if not _is_administrator(request, current_user):
        return _access_denied_response(request, current_user)

    tenant_service = get_tenant_service(request)
    organizations = []
    load_error = error
    if tenant_service is not None:
        try:
            organizations = tenant_service.list_all_organizations()
        except Exception:
            logger.exception("Unable to load landlord organizations.")
            load_error = load_error or (
                "Tenant tables or RPCs are not ready yet. "
                "Apply the latest Supabase migrations and reload."
            )

    totals = {
        "organizations": len(organizations),
        "projects": sum(item.project_count for item in organizations),
        "members": sum(item.member_count for item in organizations),
        "reports": sum(item.report_count for item in organizations),
    }
    return templates.TemplateResponse(
        request=request,
        name="manage/tenants.html",
        context={
            "current_user": current_user,
            "is_administrator": True,
            "organizations": organizations,
            "totals": totals,
            "error": load_error,
            "notice": notice,
            "csrf_token": ensure_csrf_token(request),
            "active_org_name": _active_org_display_name(request),
        },
    )


@router.post("/tenants", response_class=HTMLResponse, response_model=None)
def create_tenant_organization(
    request: Request,
    name: Annotated[str, Form(max_length=160)],
    slug: Annotated[str, Form(max_length=64)],
    owner_email: Annotated[str | None, Form(max_length=254)] = None,
    csrf_token: Annotated[str | None, Form(max_length=200)] = None,
) -> RedirectResponse | HTMLResponse:
    current_user = _require_current_user_or_redirect(request)
    if isinstance(current_user, RedirectResponse):
        return current_user
    if not _is_administrator(request, current_user):
        return _access_denied_response(request, current_user)
    if not csrf_token_is_valid(request, csrf_token):
        return _redirect_with_feedback(
            "/manage/tenants", "Your session expired. Reload and try again."
        )
    tenant_service = get_tenant_service(request)
    if tenant_service is None:
        return _redirect_with_feedback(
            "/manage/tenants", "Tenant service is unavailable."
        )

    resolved_email = (owner_email or current_user.email).strip().lower()
    owner_user_id = (
        current_user.id if resolved_email == current_user.email.lower() else None
    )
    try:
        command = CreateOrganizationCommand(name=name, slug=slug)
        created = tenant_service.create_organization(
            command, owner_user_id=owner_user_id, owner_email=resolved_email
        )
        request.session["active_tenant_slug"] = created.slug
    except (ValidationError, ValueError) as exc:
        return _redirect_with_feedback("/manage/tenants", _friendly_error(exc))
    except Exception as exc:
        logger.exception("Unable to create organization.")
        return _redirect_with_feedback(
            "/manage/tenants", _friendly_error(exc, "Could not create organization.")
        )
    return _redirect_with_feedback(
        "/manage/tenants", notice=f"Organization '{created.name}' created."
    )


@router.post("/tenants/{tenant_id}/select", response_model=None)
def select_tenant_organization(
    request: Request,
    tenant_id: UUID,
    next_path: Annotated[str, Form(max_length=64)] = "/manage/organization",
    csrf_token: Annotated[str | None, Form(max_length=200)] = None,
) -> RedirectResponse | HTMLResponse:
    current_user = _require_current_user_or_redirect(request)
    if isinstance(current_user, RedirectResponse):
        return current_user
    if not _is_administrator(request, current_user):
        return _access_denied_response(request, current_user)
    if not csrf_token_is_valid(request, csrf_token):
        return _redirect_with_feedback(
            "/manage/tenants", "Your session expired. Reload and try again."
        )
    tenant_service = get_tenant_service(request)
    if tenant_service is None:
        return _redirect_with_feedback(
            "/manage/tenants", "Tenant service is unavailable."
        )
    org = tenant_service.get_organization_by_id(tenant_id)
    if org is None:
        return _redirect_with_feedback("/manage/tenants", "Organization not found.")
    request.session["active_tenant_slug"] = org.slug
    safe_next = (
        next_path
        if next_path in {"/manage/organization", "/manage/reports"}
        else "/manage/organization"
    )
    return RedirectResponse(url=safe_next, status_code=303)


@router.get("/onboarding", response_class=HTMLResponse, response_model=None)
def show_onboarding(
    request: Request,
    error: Annotated[str | None, Query(max_length=500)] = None,
) -> HTMLResponse | RedirectResponse:
    current_user = _require_current_user_or_redirect(request)
    if isinstance(current_user, RedirectResponse):
        return current_user
    is_admin = _is_administrator(request, current_user)
    available_orgs, _, _, _ = _resolve_org_workspace(
        request, current_user, requested_slug=None, is_admin=is_admin
    )
    return _onboarding_response(
        request,
        current_user=current_user,
        has_orgs=bool(available_orgs),
        error=error,
    )


@router.post("/onboarding", response_class=HTMLResponse, response_model=None)
def complete_onboarding(
    request: Request,
    name: Annotated[str, Form(max_length=160)],
    slug: Annotated[str, Form(max_length=64)],
    project_name: Annotated[str, Form(max_length=160)],
    project_slug: Annotated[str, Form(max_length=64)],
    csrf_token: Annotated[str | None, Form(max_length=200)] = None,
) -> RedirectResponse | HTMLResponse:
    current_user = _require_current_user_or_redirect(request)
    if isinstance(current_user, RedirectResponse):
        return current_user
    form_values = {
        "name": name,
        "slug": slug,
        "project_name": project_name,
        "project_slug": project_slug,
    }
    is_admin = _is_administrator(request, current_user)
    available_orgs, _, _, _ = _resolve_org_workspace(
        request, current_user, requested_slug=None, is_admin=is_admin
    )
    if not csrf_token_is_valid(request, csrf_token):
        return _onboarding_response(
            request,
            current_user=current_user,
            has_orgs=bool(available_orgs),
            form_values=form_values,
            error="Your session expired. Reload and try again.",
        )
    tenant_service = get_tenant_service(request)
    if tenant_service is None:
        return _onboarding_response(
            request,
            current_user=current_user,
            has_orgs=bool(available_orgs),
            form_values=form_values,
            error="Workspace service is unavailable.",
        )
    try:
        org_command = CreateOrganizationCommand(name=name, slug=slug)
        project_command = CreateProjectCommand(
            name=project_name, slug=project_slug, is_public=True
        )
        org = tenant_service.create_organization(
            org_command, owner_user_id=current_user.id, owner_email=current_user.email
        )
        try:
            tenant_service.create_project(org.id, project_command)
        except Exception:
            # Keep onboarding all-or-nothing so a retry is not blocked by an
            # organization that was created without its first project.
            try:
                tenant_service.delete_organization(org.id)
            except Exception:
                logger.exception("Unable to roll back a partially created org.")
            raise
        request.session["active_tenant_slug"] = org.slug
    except (ValidationError, ValueError) as exc:
        return _onboarding_response(
            request,
            current_user=current_user,
            has_orgs=bool(available_orgs),
            form_values=form_values,
            error=_friendly_error(exc),
        )
    except Exception as exc:
        logger.exception("Unable to complete workspace onboarding.")
        return _onboarding_response(
            request,
            current_user=current_user,
            has_orgs=bool(available_orgs),
            form_values=form_values,
            error=_friendly_error(exc, "Could not create organization."),
        )
    return _redirect_with_feedback(
        "/manage/organization",
        notice=(
            f"Organization '{org.name}' is ready. Share your project link "
            "with testers to start collecting reports."
        ),
    )


def _onboarding_response(
    request: Request,
    *,
    current_user: InternalUser,
    has_orgs: bool,
    form_values: dict[str, str] | None = None,
    error: str | None = None,
) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="manage/onboarding.html",
        context={
            "current_user": current_user,
            "has_orgs": has_orgs,
            "form_values": form_values
            or {
                "name": "",
                "slug": "",
                "project_name": "Default Project",
                "project_slug": "default",
            },
            "error": error,
            "csrf_token": ensure_csrf_token(request),
        },
    )


@router.get("/organization", response_class=HTMLResponse, response_model=None)
def manage_organization(
    request: Request,
    org: Annotated[str | None, Query(max_length=64)] = None,
    error: Annotated[str | None, Query(max_length=500)] = None,
    notice: Annotated[str | None, Query(max_length=200)] = None,
) -> HTMLResponse | RedirectResponse:
    current_user = _require_current_user_or_redirect(request)
    if isinstance(current_user, RedirectResponse):
        return current_user

    is_admin = _is_administrator(request, current_user)
    available_orgs, active_org, membership, load_error = _resolve_org_workspace(
        request, current_user, requested_slug=org, is_admin=is_admin
    )
    tenant_service = get_tenant_service(request)
    projects = []
    members = []
    if active_org is not None and tenant_service is not None:
        request.session["active_tenant_slug"] = active_org.slug
        try:
            projects = tenant_service.list_projects(active_org.id)
            members = tenant_service.list_members(active_org.id)
        except Exception:
            logger.exception("Unable to load organization details.")
            load_error = load_error or "Could not load projects and members."

    can_edit_org = is_admin or (
        membership is not None and membership.role.can_manage_settings
    )
    return templates.TemplateResponse(
        request=request,
        name="manage/organization.html",
        context={
            "current_user": current_user,
            "is_administrator": is_admin,
            "available_orgs": available_orgs,
            "active_org": active_org,
            "membership": membership,
            "can_edit_org": can_edit_org,
            "projects": projects,
            "members": members,
            "tenant_roles": list(TenantRole),
            "error": error or load_error,
            "notice": notice,
            "csrf_token": ensure_csrf_token(request),
            "active_org_name": active_org.name if active_org else None,
            "public_base_url": str(request.app.state.settings.app_public_url).rstrip(
                "/"
            ),
        },
    )


@router.post("/organization/switch", response_model=None)
def switch_organization(
    request: Request,
    org_slug: Annotated[str, Form(max_length=64)],
    next_path: Annotated[str, Form(max_length=64)] = "/manage/organization",
    csrf_token: Annotated[str | None, Form(max_length=200)] = None,
) -> RedirectResponse:
    current_user = _require_current_user_or_redirect(request)
    if isinstance(current_user, RedirectResponse):
        return current_user
    if not csrf_token_is_valid(request, csrf_token):
        return _redirect_with_feedback(
            "/manage/organization", "Your session expired. Reload and try again."
        )
    is_admin = _is_administrator(request, current_user)
    available_orgs, _, _, _ = _resolve_org_workspace(
        request, current_user, requested_slug=org_slug, is_admin=is_admin
    )
    if not any(item.slug == org_slug.strip().lower() for item in available_orgs):
        return _redirect_with_feedback(
            "/manage/organization", "You do not have access to that organization."
        )
    request.session["active_tenant_slug"] = org_slug.strip().lower()
    safe_next = (
        next_path
        if next_path in {"/manage/organization", "/manage/reports"}
        else "/manage/organization"
    )
    return RedirectResponse(url=safe_next, status_code=303)


@router.post("/organization/settings", response_model=None)
def update_organization_settings(
    request: Request,
    name: Annotated[str, Form(max_length=160)],
    slug: Annotated[str, Form(max_length=64)],
    logo_url: Annotated[str | None, Form(max_length=500)] = None,
    tenant_id: Annotated[UUID | None, Form()] = None,
    csrf_token: Annotated[str | None, Form(max_length=200)] = None,
) -> RedirectResponse | HTMLResponse:
    editor = _require_org_editor(request, csrf_token, tenant_id)
    if isinstance(editor, (RedirectResponse, HTMLResponse)):
        return editor
    tenant_service, active_org = editor.tenant_service, editor.org
    try:
        command = UpdateOrganizationCommand(
            name=name, slug=slug, logo_url=logo_url or None
        )
        updated = tenant_service.update_organization(active_org.id, command)
        request.session["active_tenant_slug"] = updated.slug
    except (ValidationError, ValueError) as exc:
        return _redirect_with_feedback("/manage/organization", _friendly_error(exc))
    except Exception as exc:
        logger.exception("Unable to update organization settings.")
        return _redirect_with_feedback(
            "/manage/organization",
            _friendly_error(exc, "Could not update organization settings."),
        )
    return _redirect_with_feedback(
        "/manage/organization", notice="Organization settings updated."
    )


@router.post("/organization/projects", response_model=None)
def create_organization_project(
    request: Request,
    name: Annotated[str, Form(max_length=160)],
    slug: Annotated[str, Form(max_length=64)],
    description: Annotated[str | None, Form(max_length=1000)] = None,
    is_public: Annotated[str | None, Form(max_length=16)] = None,
    tenant_id: Annotated[UUID | None, Form()] = None,
    csrf_token: Annotated[str | None, Form(max_length=200)] = None,
) -> RedirectResponse | HTMLResponse:
    editor = _require_org_editor(request, csrf_token, tenant_id)
    if isinstance(editor, (RedirectResponse, HTMLResponse)):
        return editor
    tenant_service, active_org = editor.tenant_service, editor.org
    try:
        command = CreateProjectCommand(
            name=name,
            slug=slug,
            description=description or None,
            is_public=bool(is_public),
        )
        tenant_service.create_project(active_org.id, command)
    except (ValidationError, ValueError) as exc:
        return _redirect_with_feedback("/manage/organization", _friendly_error(exc))
    except Exception as exc:
        logger.exception("Unable to create project.")
        return _redirect_with_feedback(
            "/manage/organization", _friendly_error(exc, "Could not create project.")
        )
    return _redirect_with_feedback("/manage/organization", notice="Project created.")


@router.post("/organization/projects/{project_id}", response_model=None)
def update_organization_project(
    request: Request,
    project_id: UUID,
    name: Annotated[str, Form(max_length=160)],
    slug: Annotated[str, Form(max_length=64)],
    description: Annotated[str | None, Form(max_length=1000)] = None,
    is_public: Annotated[str | None, Form(max_length=16)] = None,
    tenant_id: Annotated[UUID | None, Form()] = None,
    csrf_token: Annotated[str | None, Form(max_length=200)] = None,
) -> RedirectResponse | HTMLResponse:
    editor = _require_org_editor(request, csrf_token, tenant_id)
    if isinstance(editor, (RedirectResponse, HTMLResponse)):
        return editor
    tenant_service, active_org = editor.tenant_service, editor.org
    try:
        command = UpdateProjectCommand(
            name=name,
            slug=slug,
            description=description or None,
            is_public=bool(is_public),
        )
        tenant_service.update_project(active_org.id, project_id, command)
    except (ValidationError, ValueError) as exc:
        return _redirect_with_feedback("/manage/organization", _friendly_error(exc))
    except Exception as exc:
        logger.exception("Unable to update project.")
        return _redirect_with_feedback(
            "/manage/organization", _friendly_error(exc, "Could not update project.")
        )
    return _redirect_with_feedback("/manage/organization", notice="Project updated.")


@router.post("/organization/members", response_model=None)
def invite_organization_member(
    request: Request,
    email: Annotated[str, Form(max_length=254)],
    role: Annotated[str, Form(max_length=16)] = "viewer",
    display_name: Annotated[str | None, Form(max_length=160)] = None,
    tenant_id: Annotated[UUID | None, Form()] = None,
    csrf_token: Annotated[str | None, Form(max_length=200)] = None,
) -> RedirectResponse | HTMLResponse:
    editor = _require_org_editor(request, csrf_token, tenant_id)
    if isinstance(editor, (RedirectResponse, HTMLResponse)):
        return editor
    tenant_service, active_org = editor.tenant_service, editor.org
    try:
        command = InviteMemberCommand(
            email=email, role=TenantRole(role), display_name=display_name or None
        )
        if command.role is TenantRole.OWNER and not editor.is_owner:
            return _redirect_with_feedback(
                "/manage/organization", "Only an Owner can add another Owner."
            )
        tenant_service.invite_member(active_org.id, command)
    except (ValidationError, ValueError) as exc:
        return _redirect_with_feedback("/manage/organization", _friendly_error(exc))
    except Exception as exc:
        logger.exception("Unable to add organization member.")
        return _redirect_with_feedback(
            "/manage/organization", _friendly_error(exc, "Could not add member.")
        )
    return _redirect_with_feedback("/manage/organization", notice="Member added.")


@router.post("/organization/members/{membership_id}/role", response_model=None)
def update_organization_member_role(
    request: Request,
    membership_id: UUID,
    role: Annotated[str, Form(max_length=16)],
    tenant_id: Annotated[UUID | None, Form()] = None,
    csrf_token: Annotated[str | None, Form(max_length=200)] = None,
) -> RedirectResponse | HTMLResponse:
    editor = _require_org_editor(request, csrf_token, tenant_id)
    if isinstance(editor, (RedirectResponse, HTMLResponse)):
        return editor
    tenant_service, active_org = editor.tenant_service, editor.org
    try:
        target_role = TenantRole(role)
        members = tenant_service.list_members(active_org.id)
        target = next((m for m in members if m.id == membership_id), None)
        if target is None:
            return _redirect_with_feedback("/manage/organization", "Member not found.")
        if (
            target.role is TenantRole.OWNER or target_role is TenantRole.OWNER
        ) and not editor.is_owner:
            return _redirect_with_feedback(
                "/manage/organization",
                "Only an Owner can grant the Owner role or change an Owner.",
            )
        owner_count = sum(1 for m in members if m.role is TenantRole.OWNER)
        if (
            target.role is TenantRole.OWNER
            and target_role is not TenantRole.OWNER
            and owner_count <= 1
        ):
            return _redirect_with_feedback(
                "/manage/organization",
                "An organization must keep at least one Owner.",
            )
        tenant_service.update_member_role_by_id(
            active_org.id, membership_id, target_role
        )
    except (ValidationError, ValueError) as exc:
        return _redirect_with_feedback("/manage/organization", _friendly_error(exc))
    except Exception as exc:
        logger.exception("Unable to update member role.")
        return _redirect_with_feedback(
            "/manage/organization", _friendly_error(exc, "Could not update role.")
        )
    return _redirect_with_feedback(
        "/manage/organization", notice="Member role updated."
    )


@router.post("/organization/members/{membership_id}/remove", response_model=None)
def remove_organization_member(
    request: Request,
    membership_id: UUID,
    tenant_id: Annotated[UUID | None, Form()] = None,
    csrf_token: Annotated[str | None, Form(max_length=200)] = None,
) -> RedirectResponse | HTMLResponse:
    editor = _require_org_editor(request, csrf_token, tenant_id)
    if isinstance(editor, (RedirectResponse, HTMLResponse)):
        return editor
    tenant_service, active_org = editor.tenant_service, editor.org
    try:
        members = tenant_service.list_members(active_org.id)
        target = next((m for m in members if m.id == membership_id), None)
        if target is None:
            return _redirect_with_feedback("/manage/organization", "Member not found.")
        if target.role is TenantRole.OWNER and not editor.is_owner:
            return _redirect_with_feedback(
                "/manage/organization", "Only an Owner can remove an Owner."
            )
        owner_count = sum(1 for m in members if m.role is TenantRole.OWNER)
        if target.role is TenantRole.OWNER and owner_count <= 1:
            return _redirect_with_feedback(
                "/manage/organization",
                "Cannot remove the last Owner of an organization.",
            )
        tenant_service.remove_member_by_id(active_org.id, membership_id)
    except Exception as exc:
        logger.exception("Unable to remove member.")
        return _redirect_with_feedback(
            "/manage/organization", _friendly_error(exc, "Could not remove member.")
        )
    return _redirect_with_feedback("/manage/organization", notice="Member removed.")


def _resolve_org_workspace(
    request: Request,
    current_user: InternalUser,
    *,
    requested_slug: str | None,
    is_admin: bool,
) -> tuple[
    list[Organization], Organization | None, TenantMembership | None, str | None
]:
    tenant_service = get_tenant_service(request)
    if tenant_service is None:
        return [], None, None, "Tenant service is unavailable."

    try:
        available_orgs: list[Organization] = (
            list(tenant_service.list_all_organizations())
            if is_admin
            else tenant_service.list_user_organizations(
                current_user.id, email=current_user.email
            )
        )
    except Exception:
        logger.exception("Unable to resolve organization workspace.")
        return (
            [],
            None,
            None,
            "Tenant tables or RPCs are not ready yet. "
            "Apply the latest Supabase migrations and reload.",
        )

    if not available_orgs:
        return [], None, None, None

    target_slug = (
        requested_slug.strip().lower()
        if requested_slug
        else str(request.session.get("active_tenant_slug") or "").strip().lower()
    )
    active_org = next(
        (item for item in available_orgs if item.slug == target_slug),
        available_orgs[0],
    )
    membership = tenant_service.get_user_membership(active_org.id, current_user.id)
    return available_orgs, active_org, membership, None


@dataclass(frozen=True)
class _OrgEditor:
    user: InternalUser
    tenant_service: TenantService
    org: Organization
    membership: TenantMembership | None
    is_admin: bool

    @property
    def is_owner(self) -> bool:
        return self.is_admin or (
            self.membership is not None and self.membership.role is TenantRole.OWNER
        )


def _require_org_editor(
    request: Request, csrf_token: str | None, tenant_id: UUID | None
) -> _OrgEditor | RedirectResponse | HTMLResponse:
    """Authorise an organization settings change for the org shown on the page.

    Mutations always name their organization explicitly (a hidden ``tenant_id``
    field) so a stale session or a second browser tab can never redirect a
    change to a different organization.
    """
    current_user = _require_current_user_or_redirect(request)
    if isinstance(current_user, RedirectResponse):
        return current_user
    if not csrf_token_is_valid(request, csrf_token):
        return _redirect_with_feedback(
            "/manage/organization", "Your session expired. Reload and try again."
        )
    tenant_service = get_tenant_service(request)
    if tenant_service is None:
        return _redirect_with_feedback(
            "/manage/organization", "Tenant service is unavailable."
        )
    if tenant_id is None:
        return _redirect_with_feedback(
            "/manage/organization", "This page is out of date. Reload and try again."
        )
    is_admin = _is_administrator(request, current_user)
    try:
        available_orgs: list[Organization] = (
            list(tenant_service.list_all_organizations())
            if is_admin
            else tenant_service.list_user_organizations(
                current_user.id, email=current_user.email
            )
        )
    except Exception:
        logger.exception("Unable to load organizations for an edit.")
        return _redirect_with_feedback(
            "/manage/organization", "Could not load your organizations."
        )
    org = next((item for item in available_orgs if item.id == tenant_id), None)
    if org is None:
        return _redirect_with_feedback(
            "/manage/organization", "You do not have access to that organization."
        )
    membership = tenant_service.get_user_membership(org.id, current_user.id)
    request.session["active_tenant_slug"] = org.slug
    can_edit = is_admin or (
        membership is not None and membership.role.can_manage_settings
    )
    if not can_edit:
        return _redirect_with_feedback(
            "/manage/organization",
            "Only an organization Owner, Admin, or Instance Administrator "
            "can edit settings.",
        )
    return _OrgEditor(
        user=current_user,
        tenant_service=tenant_service,
        org=org,
        membership=membership,
        is_admin=is_admin,
    )


def _safe_legacy_entry(management_service: ManagementService, email: str):
    try:
        return management_service.get_internal_access_entry(email)
    except Exception:
        return None


def _can_access_report(
    request: Request,
    management_service: ManagementService,
    current_user: InternalUser,
    report,
) -> bool:
    if _is_administrator(request, current_user):
        return True
    if report.tenant_id is None:
        return _safe_legacy_entry(management_service, current_user.email) is not None
    tenant_service = get_tenant_service(request)
    if tenant_service is None:
        return False
    user_orgs = tenant_service.list_user_organizations(
        current_user.id, email=current_user.email
    )
    return any(org.id == report.tenant_id for org in user_orgs)


def _can_triage_report(request: Request, current_user: InternalUser, report) -> bool:
    if _is_administrator(request, current_user):
        return True
    if report.tenant_id is None:
        return current_user.role is InternalRole.MANAGER
    tenant_service = get_tenant_service(request)
    if tenant_service is None:
        return False
    membership = tenant_service.get_user_membership(report.tenant_id, current_user.id)
    return membership is not None and membership.role.can_triage


def _friendly_error(
    exc: Exception, fallback: str = "Please check the details and try again."
) -> str:
    if isinstance(exc, ValidationError):
        first = exc.errors()[0]
        return str(first.get("msg", fallback)).removeprefix("Value error, ")
    message = str(exc).strip()
    return message or fallback


def _client_address(request: Request) -> str:
    return request.client.host if request.client else "unknown"
