from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Header,
    Path,
    Query,
    Request,
    UploadFile,
)
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import ValidationError

from app.domain.reports import CreateReportCommand, ReporterContext, ReportSource
from app.domain.tenants import Organization, Project
from app.services.attachments import (
    AttachmentStorage,
    AttachmentStorageError,
    AttachmentUploadService,
    AttachmentValidationError,
    IncomingAttachment,
)
from app.services.rate_limit import FixedWindowRateLimiter
from app.services.report_service import ReportService
from app.services.tenant_service import TenantService
from app.web import templates

router = APIRouter(tags=["public reporting"])
logger = logging.getLogger(__name__)


def get_report_service(request: Request) -> ReportService:
    return request.app.state.report_service


def get_attachment_upload_service(request: Request) -> AttachmentUploadService:
    return request.app.state.attachment_upload_service


def get_attachment_storage(request: Request) -> AttachmentStorage:
    return request.app.state.attachment_storage


def get_public_rate_limiter(request: Request) -> FixedWindowRateLimiter:
    return request.app.state.public_rate_limiter


def get_tenant_service(request: Request) -> TenantService | None:
    return getattr(request.app.state, "tenant_service", None)


ReportServiceDep = Annotated[ReportService, Depends(get_report_service)]
AttachmentUploadServiceDep = Annotated[
    AttachmentUploadService, Depends(get_attachment_upload_service)
]
AttachmentStorageDep = Annotated[AttachmentStorage, Depends(get_attachment_storage)]
RateLimiterDep = Annotated[FixedWindowRateLimiter, Depends(get_public_rate_limiter)]


@router.get("/", response_class=HTMLResponse)
def show_landing(request: Request) -> HTMLResponse:
    settings = request.app.state.settings
    source_url = str(settings.app_source_url).rstrip("/")
    return templates.TemplateResponse(
        request=request,
        name="public/landing.html",
        context={
            "signup_mode": settings.app_signup_mode,
            "source_url": source_url,
            "license_url": f"{source_url}/blob/master/LICENSE",
            "canonical_url": str(settings.app_public_url).rstrip("/") + "/",
            "current_year": datetime.now(UTC).year,
            "max_attachments": settings.max_attachments_per_report,
            "max_attachment_megabytes": settings.max_attachment_bytes // (1024 * 1024),
            "max_total_megabytes": (
                settings.max_report_attachment_bytes // (1024 * 1024)
            ),
        },
    )


@router.get("/signup")
def show_signup(request: Request) -> RedirectResponse:
    return RedirectResponse(
        url=f"{request.url_for('show_login')}?mode=signup", status_code=303
    )


@router.get("/report", response_class=HTMLResponse)
def show_report_form(request: Request) -> HTMLResponse:
    return _report_form_response(request)


@router.get("/submit/{org_slug}/{project_slug}", response_class=HTMLResponse)
def show_project_report_form(
    request: Request,
    org_slug: Annotated[str, Path(max_length=64)],
    project_slug: Annotated[str, Path(max_length=64)],
) -> HTMLResponse:
    resolved = _resolve_or_unavailable(request, org_slug, project_slug)
    if isinstance(resolved, HTMLResponse):
        return resolved
    org, project = resolved
    return _report_form_response(
        request,
        organization=org,
        project=project,
        form_action=f"/submit/{org.slug}/{project.slug}",
    )


@router.get("/report/help", response_class=HTMLResponse)
def show_report_help(request: Request) -> HTMLResponse:
    """Explain the public reporting process without exposing internal workflow."""

    settings = request.app.state.settings
    return templates.TemplateResponse(
        request=request,
        name="report/help.html",
        context={
            "max_attachments": settings.max_attachments_per_report,
            "max_attachment_megabytes": settings.max_attachment_bytes // (1024 * 1024),
            "max_total_megabytes": (
                settings.max_report_attachment_bytes // (1024 * 1024)
            ),
        },
    )


@router.post("/report", response_class=HTMLResponse, response_model=None)
def submit_report(
    request: Request,
    report_service: ReportServiceDep,
    upload_service: AttachmentUploadServiceDep,
    attachment_storage: AttachmentStorageDep,
    rate_limiter: RateLimiterDep,
    description: Annotated[str | None, Form()] = None,
    report_type: Annotated[str | None, Form()] = None,
    additional_notes: Annotated[str | None, Form()] = None,
    reporter_name: Annotated[str | None, Form()] = None,
    reporter_contact: Annotated[str | None, Form()] = None,
    viewport_width: Annotated[str | None, Form()] = None,
    viewport_height: Annotated[str | None, Form()] = None,
    attachments: Annotated[list[UploadFile] | None, File()] = None,
    user_agent: Annotated[str | None, Header()] = None,
) -> HTMLResponse | RedirectResponse:
    return _handle_report_submission(
        request=request,
        report_service=report_service,
        upload_service=upload_service,
        attachment_storage=attachment_storage,
        rate_limiter=rate_limiter,
        description=description,
        report_type=report_type,
        additional_notes=additional_notes,
        reporter_name=reporter_name,
        reporter_contact=reporter_contact,
        viewport_width=viewport_width,
        viewport_height=viewport_height,
        attachments=attachments,
        user_agent=user_agent,
    )


@router.post(
    "/submit/{org_slug}/{project_slug}",
    response_class=HTMLResponse,
    response_model=None,
)
def submit_project_report(
    request: Request,
    org_slug: Annotated[str, Path(max_length=64)],
    project_slug: Annotated[str, Path(max_length=64)],
    report_service: ReportServiceDep,
    upload_service: AttachmentUploadServiceDep,
    attachment_storage: AttachmentStorageDep,
    rate_limiter: RateLimiterDep,
    description: Annotated[str | None, Form()] = None,
    report_type: Annotated[str | None, Form()] = None,
    additional_notes: Annotated[str | None, Form()] = None,
    reporter_name: Annotated[str | None, Form()] = None,
    reporter_contact: Annotated[str | None, Form()] = None,
    viewport_width: Annotated[str | None, Form()] = None,
    viewport_height: Annotated[str | None, Form()] = None,
    attachments: Annotated[list[UploadFile] | None, File()] = None,
    user_agent: Annotated[str | None, Header()] = None,
) -> HTMLResponse | RedirectResponse:
    resolved = _resolve_or_unavailable(request, org_slug, project_slug)
    if isinstance(resolved, HTMLResponse):
        return resolved
    org, project = resolved
    return _handle_report_submission(
        request=request,
        report_service=report_service,
        upload_service=upload_service,
        attachment_storage=attachment_storage,
        rate_limiter=rate_limiter,
        description=description,
        report_type=report_type,
        additional_notes=additional_notes,
        reporter_name=reporter_name,
        reporter_contact=reporter_contact,
        viewport_width=viewport_width,
        viewport_height=viewport_height,
        attachments=attachments,
        user_agent=user_agent,
        organization=org,
        project=project,
        form_action=f"/submit/{org.slug}/{project.slug}",
    )


@router.get("/report/thanks/{reference}", response_class=HTMLResponse)
def show_report_thanks(
    request: Request,
    reference: Annotated[str, Path(pattern=r"^RPT-\d{8}-[A-Z0-9]{8}$")],
    org: Annotated[str | None, Query(max_length=64)] = None,
    project: Annotated[str | None, Query(max_length=64)] = None,
) -> HTMLResponse:
    return_url = str(request.url_for("show_report_form"))
    if org and project:
        try:
            resolved = _resolve_public_project(request, org, project)
        except _TenantLookupError:
            resolved = None
        if resolved is not None:
            resolved_org, resolved_project = resolved
            return_url = str(
                request.url_for(
                    "show_project_report_form",
                    org_slug=resolved_org.slug,
                    project_slug=resolved_project.slug,
                )
            )
    return templates.TemplateResponse(
        request=request,
        name="report/thanks.html",
        context={"reference": reference, "return_url": return_url},
    )


def _handle_report_submission(
    *,
    request: Request,
    report_service: ReportService,
    upload_service: AttachmentUploadService,
    attachment_storage: AttachmentStorage,
    rate_limiter: FixedWindowRateLimiter,
    description: str | None,
    report_type: str | None,
    additional_notes: str | None,
    reporter_name: str | None,
    reporter_contact: str | None,
    viewport_width: str | None,
    viewport_height: str | None,
    attachments: list[UploadFile] | None,
    user_agent: str | None,
    organization: Organization | None = None,
    project: Project | None = None,
    form_action: str | None = None,
) -> HTMLResponse | RedirectResponse:
    form_values = {
        "description": description or "",
        "report_type": report_type or "not_sure",
        "additional_notes": additional_notes or "",
        "reporter_name": reporter_name or "",
        "reporter_contact": reporter_contact or "",
    }
    command = _validate_command(
        form_values,
        user_agent=user_agent,
        viewport_width=viewport_width,
        viewport_height=viewport_height,
        organization=organization,
        project=project,
    )
    if isinstance(command, dict):
        return _report_form_response(
            request,
            form_values=form_values,
            errors=command,
            organization=organization,
            project=project,
            form_action=form_action,
        )

    retry_after = rate_limiter.try_acquire(_client_address(request))
    if retry_after is not None:
        return _report_form_response(
            request,
            form_values=form_values,
            errors={"form": "Please wait a few minutes before sending another report."},
            status_code=429,
            retry_after=retry_after,
            organization=organization,
            project=project,
            form_action=form_action,
        )

    try:
        incoming_attachments = _read_attachments(attachments or [], upload_service)
        validated_attachments = upload_service.validate(incoming_attachments)
    except AttachmentValidationError as error:
        return _report_form_response(
            request,
            form_values=form_values,
            errors={"attachments": str(error)},
            organization=organization,
            project=project,
            form_action=form_action,
        )

    submission = report_service.prepare_report(command)
    stored_attachments = []
    try:
        stored_attachments = attachment_storage.upload_all(
            submission.report.id, validated_attachments
        )
        report = report_service.create_report_submission(submission, stored_attachments)
    except AttachmentStorageError as error:
        return _report_form_response(
            request,
            form_values=form_values,
            errors={"attachments": str(error)},
            organization=organization,
            project=project,
            form_action=form_action,
        )
    except Exception:
        attachment_storage.delete_all(stored_attachments)
        logger.exception("Unable to persist public report submission.")
        return _report_form_response(
            request,
            form_values=form_values,
            errors={
                "form": (
                    "We could not save your report. Your information is still here—"
                    "please try again."
                )
            },
            status_code=503,
            organization=organization,
            project=project,
            form_action=form_action,
        )

    thanks_url = str(request.url_for("show_report_thanks", reference=report.reference))
    if organization and project:
        thanks_url = f"{thanks_url}?org={organization.slug}&project={project.slug}"
    return RedirectResponse(url=thanks_url, status_code=303)


class _TenantLookupError(RuntimeError):
    """The tenant store could not be reached (distinct from "not found")."""


def _resolve_public_project(
    request: Request, org_slug: str, project_slug: str
) -> tuple[Organization, Project] | None:
    tenant_service = get_tenant_service(request)
    if tenant_service is None:
        return None
    try:
        org = tenant_service.get_organization_by_slug(org_slug)
        if org is None:
            return None
        project = tenant_service.get_project_by_slug(org.id, project_slug)
    except Exception as error:
        logger.warning(
            "Failed to resolve public project %s/%s.", org_slug, project_slug
        )
        raise _TenantLookupError from error
    if project is None or not project.is_public:
        return None
    return org, project


def _resolve_or_unavailable(
    request: Request, org_slug: str, project_slug: str
) -> tuple[Organization, Project] | HTMLResponse:
    try:
        resolved = _resolve_public_project(request, org_slug, project_slug)
    except _TenantLookupError:
        return _unavailable_project_response(
            request, org_slug, project_slug, temporarily=True
        )
    if resolved is None:
        return _unavailable_project_response(request, org_slug, project_slug)
    return resolved


def _unavailable_project_response(
    request: Request, org_slug: str, project_slug: str, *, temporarily: bool = False
) -> HTMLResponse:
    response = templates.TemplateResponse(
        request=request,
        name="report/unavailable.html",
        context={
            "org_slug": org_slug,
            "project_slug": project_slug,
            "temporarily_unavailable": temporarily,
        },
        status_code=503 if temporarily else 404,
    )
    if temporarily:
        response.headers["Retry-After"] = "120"
    return response


def _report_form_response(
    request: Request,
    *,
    form_values: dict[str, str] | None = None,
    errors: dict[str, str] | None = None,
    status_code: int = 200,
    retry_after: int | None = None,
    organization: Organization | None = None,
    project: Project | None = None,
    form_action: str | None = None,
) -> HTMLResponse:
    response = templates.TemplateResponse(
        request=request,
        name="report/form.html",
        context={
            "form_values": form_values or _empty_form_values(),
            "errors": errors or {},
            "organization": organization,
            "project": project,
            "form_action": form_action,
            "max_attachments": request.app.state.settings.max_attachments_per_report,
            "max_attachment_megabytes": (
                request.app.state.settings.max_attachment_bytes // (1024 * 1024)
            ),
            "max_total_megabytes": (
                request.app.state.settings.max_report_attachment_bytes // (1024 * 1024)
            ),
        },
        status_code=status_code,
    )
    if retry_after is not None:
        response.headers["Retry-After"] = str(retry_after)
    return response


def _empty_form_values() -> dict[str, str]:
    return {
        "description": "",
        "report_type": "not_sure",
        "additional_notes": "",
        "reporter_name": "",
        "reporter_contact": "",
    }


def _validate_command(
    form_values: dict[str, str],
    *,
    user_agent: str | None,
    viewport_width: str | None,
    viewport_height: str | None,
    organization: Organization | None = None,
    project: Project | None = None,
) -> CreateReportCommand | dict[str, str]:
    browser_family, operating_system = _derive_client_platform(user_agent or "")
    try:
        return CreateReportCommand(
            description=form_values["description"],
            report_type=form_values["report_type"],
            additional_notes=form_values["additional_notes"] or None,
            reporter_name=form_values["reporter_name"] or None,
            reporter_contact=form_values["reporter_contact"] or None,
            source=ReportSource.EXTERNAL,
            tenant_id=organization.id if organization else None,
            project_id=project.id if project else None,
            reporter_context=ReporterContext(
                browser_family=browser_family,
                operating_system=operating_system,
                user_agent=(user_agent[:1_024] if user_agent else None),
                viewport_width=_optional_viewport(viewport_width),
                viewport_height=_optional_viewport(viewport_height),
            ),
        )
    except ValidationError as error:
        errors: dict[str, str] = {}
        for item in error.errors():
            field = str(item["loc"][0])
            if field == "description":
                errors[field] = "Tell us what happened before sending your report."
            elif field == "report_type":
                errors[field] = "Choose one of the available report types."
            else:
                errors[field] = "Please check this field and try again."
        return errors


def _read_attachments(
    uploads: list[UploadFile], upload_service: AttachmentUploadService
) -> list[IncomingAttachment]:
    if len(uploads) > upload_service.max_attachments:
        raise AttachmentValidationError(
            f"You can attach up to {upload_service.max_attachments} files."
        )

    incoming: list[IncomingAttachment] = []
    for upload in uploads:
        try:
            content = upload.file.read(upload_service.max_attachment_bytes + 1)
        finally:
            upload.file.close()
        # Browsers send an empty file part when no file is selected.
        if not (upload.filename or "").strip() and not content:
            continue
        incoming.append(
            IncomingAttachment(
                original_filename=upload.filename or "",
                declared_mime_type=upload.content_type,
                content=content,
            )
        )
    return incoming


def _derive_client_platform(user_agent: str) -> tuple[str | None, str | None]:
    user_agent_lower = user_agent.lower()
    browser = None
    if "edg/" in user_agent_lower:
        browser = "Microsoft Edge"
    elif "firefox/" in user_agent_lower:
        browser = "Firefox"
    elif "chrome/" in user_agent_lower and "chromium" not in user_agent_lower:
        browser = "Chrome"
    elif "safari/" in user_agent_lower and "chrome/" not in user_agent_lower:
        browser = "Safari"

    operating_system = None
    if "android" in user_agent_lower:
        operating_system = "Android"
    elif "iphone" in user_agent_lower or "ipad" in user_agent_lower:
        operating_system = "iOS/iPadOS"
    elif "windows" in user_agent_lower:
        operating_system = "Windows"
    elif "mac os" in user_agent_lower:
        operating_system = "macOS"
    elif "linux" in user_agent_lower:
        operating_system = "Linux"
    return browser, operating_system


def _optional_viewport(value: str | None) -> int | None:
    try:
        parsed = int(value) if value else None
    except ValueError:
        return None
    if parsed is None or not 1 <= parsed <= 10_000:
        return None
    return parsed


def _client_address(request: Request) -> str:
    return request.client.host if request.client else "unknown"
