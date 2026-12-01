from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Header, Path, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import ValidationError

from app.domain.reports import CreateReportCommand, ReporterContext, ReportSource
from app.services.attachments import (
    AttachmentStorage,
    AttachmentStorageError,
    AttachmentUploadService,
    AttachmentValidationError,
    IncomingAttachment,
)
from app.services.rate_limit import FixedWindowRateLimiter
from app.services.report_service import ReportService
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


ReportServiceDep = Annotated[ReportService, Depends(get_report_service)]
AttachmentUploadServiceDep = Annotated[
    AttachmentUploadService, Depends(get_attachment_upload_service)
]
AttachmentStorageDep = Annotated[AttachmentStorage, Depends(get_attachment_storage)]
RateLimiterDep = Annotated[FixedWindowRateLimiter, Depends(get_public_rate_limiter)]


@router.get("/report", response_class=HTMLResponse)
def show_report_form(request: Request) -> HTMLResponse:
    return _report_form_response(request)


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
    )
    if isinstance(command, dict):
        return _report_form_response(request, form_values=form_values, errors=command)

    retry_after = rate_limiter.try_acquire(_client_address(request))
    if retry_after is not None:
        return _report_form_response(
            request,
            form_values=form_values,
            errors={"form": "Please wait a few minutes before sending another report."},
            status_code=429,
            retry_after=retry_after,
        )

    try:
        incoming_attachments = _read_attachments(attachments or [], upload_service)
        validated_attachments = upload_service.validate(incoming_attachments)
    except AttachmentValidationError as error:
        return _report_form_response(
            request, form_values=form_values, errors={"attachments": str(error)}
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
            request, form_values=form_values, errors={"attachments": str(error)}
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
        )

    return RedirectResponse(
        url=request.url_for("show_report_thanks", reference=report.reference),
        status_code=303,
    )


@router.get("/report/thanks/{reference}", response_class=HTMLResponse)
def show_report_thanks(
    request: Request,
    reference: Annotated[str, Path(pattern=r"^RPT-\d{8}-[A-Z0-9]{8}$")],
) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="report/thanks.html",
        context={"reference": reference},
    )


def _report_form_response(
    request: Request,
    *,
    form_values: dict[str, str] | None = None,
    errors: dict[str, str] | None = None,
    status_code: int = 200,
    retry_after: int | None = None,
) -> HTMLResponse:
    response = templates.TemplateResponse(
        request=request,
        name="report/form.html",
        context={
            "form_values": form_values or _empty_form_values(),
            "errors": errors or {},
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
