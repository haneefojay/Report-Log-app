from __future__ import annotations

import logging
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
from app.services.attachments import AttachmentStorage, AttachmentStorageError
from app.services.management import ManagementService
from app.services.management_auth import (
    ManagementAuthenticationError,
    ManagementAuthenticationService,
)
from app.web import templates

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


@router.get("/login", response_class=HTMLResponse, response_model=None)
def show_login(request: Request) -> HTMLResponse | RedirectResponse:
    if _current_user(request) is not None:
        return RedirectResponse(url=request.url_for("manage_reports"), status_code=303)
    return _login_response(request)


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
) -> HTMLResponse | RedirectResponse:
    current_user = _require_current_user_or_redirect(request)
    if isinstance(current_user, RedirectResponse):
        return current_user
    management_service = _management_service_or_error(request)
    if management_service is None:
        return _login_response(
            request, status_code=503, error="Internal access is unavailable."
        )

    selected_status = _parse_filter(status, ReportStatus)
    selected_type = _parse_filter(report_type, ReportType)
    reports = management_service.list_reports(
        search=search, status=selected_status, report_type=selected_type
    )
    counts = management_service.count_reports()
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
            "statuses": list(ReportStatus),
            "report_types": list(ReportType),
            "csrf_token": ensure_csrf_token(request),
            "is_administrator": _is_administrator(request, current_user),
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
    if detail is None:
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
        },
    )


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
    if current_user.role is not InternalRole.MANAGER:
        return _detail_redirect(reference, "Only managers can update reports.")
    if not csrf_token_is_valid(request, csrf_token):
        return _detail_redirect(
            reference, "Your session expired. Reload the report and try again."
        )
    management_service = _management_service_or_error(request)
    if management_service is None:
        return _detail_redirect(reference, "Internal access is unavailable.")
    try:
        action = ReportActionCommand(
            new_status=new_status or None,
            internal_note=internal_note or None,
            resolution_note=resolution_note or None,
            duplicate_reference=duplicate_reference or None,
        )
        management_service.apply_action(
            reference=reference, actor=current_user, action=action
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
    current_user = _require_current_user_or_redirect(request)
    if isinstance(current_user, RedirectResponse):
        return current_user
    management_service = _management_service_or_error(request)
    if management_service is None:
        return _login_response(
            request, status_code=503, error="Internal access is unavailable."
        )
    detail = management_service.get_report_detail(reference)
    attachment = _find_attachment(detail.attachments, attachment_id) if detail else None
    if attachment is None:
        return templates.TemplateResponse(
            request=request,
            name="manage/not_found.html",
            context={"current_user": current_user, "reference": reference},
            status_code=404,
        )
    try:
        signed_url = get_attachment_storage(request).create_signed_url(
            attachment, 300, download=False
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
            },
            status_code=503,
        )
    return RedirectResponse(url=signed_url, status_code=303)


@router.get(
    "/reports/{reference}/attachments/{attachment_id}/download", response_model=None
)
@router.get("/reports/{reference}/attachments/{attachment_id}", response_model=None)
def download_attachment(
    request: Request,
    reference: Annotated[str, Path(pattern=r"^RPT-\d{8}-[A-Z0-9]{8}$")],
    attachment_id: UUID,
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
    attachment = _find_attachment(detail.attachments, attachment_id) if detail else None
    if attachment is None:
        return templates.TemplateResponse(
            request=request,
            name="manage/not_found.html",
            context={"current_user": current_user, "reference": reference},
            status_code=404,
        )
    try:
        signed_url = get_attachment_storage(request).create_signed_url(
            attachment, 300, download=True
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
) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="manage/login.html",
        context={"email": email, "error": error, "sent": sent},
        status_code=status_code,
    )


def _start_session(request: Request, user: InternalUser) -> None:
    request.session.clear()
    request.session["internal_user_id"] = str(user.id)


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
    from urllib.parse import urlencode

    query = urlencode(
        {
            key: value
            for key, value in {"error": error, "notice": notice}.items()
            if value
        }
    )
    suffix = f"?{query}" if query else ""
    return RedirectResponse(url=f"/manage/access{suffix}", status_code=303)


def _client_address(request: Request) -> str:
    return request.client.host if request.client else "unknown"
