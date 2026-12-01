from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ReportType(StrEnum):
    NOT_SURE = "not_sure"
    BUG = "bug"
    SUGGESTION = "suggestion"
    IMPROVEMENT = "improvement"
    USABILITY_FEEDBACK = "usability_feedback"
    GENERAL_FEEDBACK = "general_feedback"
    OTHER = "other"


class ReportStatus(StrEnum):
    NEW = "new"
    REVIEWING = "reviewing"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    CLOSED = "closed"
    DUPLICATE = "duplicate"
    CANNOT_REPRODUCE = "cannot_reproduce"
    WONT_FIX = "wont_fix"
    DEFERRED = "deferred"


class ReportSource(StrEnum):
    EXTERNAL = "external"
    INTERNAL = "internal"


class InternalRole(StrEnum):
    VIEWER = "viewer"
    MANAGER = "manager"


class HistoryEventType(StrEnum):
    CREATED = "created"
    STATUS_CHANGED = "status_changed"
    NOTE_ADDED = "note_added"
    DUPLICATE_LINKED = "duplicate_linked"
    ATTACHMENT_ADDED = "attachment_added"


class HistoryActorType(StrEnum):
    EXTERNAL = "external"
    INTERNAL = "internal"
    SYSTEM = "system"


class ReporterContext(BaseModel):
    """Permitted reproduction context; never a persistent device identifier."""

    model_config = ConfigDict(extra="forbid")

    browser_family: str | None = Field(default=None, max_length=80)
    operating_system: str | None = Field(default=None, max_length=80)
    user_agent: str | None = Field(default=None, max_length=1_024)
    viewport_width: int | None = Field(default=None, ge=1, le=10_000)
    viewport_height: int | None = Field(default=None, ge=1, le=10_000)
    app_context_schema_version: int | None = Field(default=None, ge=1)


class CreateReportCommand(BaseModel):
    """Validated report data accepted by the report service.

    This is intentionally before attachment handling.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    description: str = Field(min_length=1, max_length=10_000)
    report_type: ReportType = ReportType.NOT_SURE
    additional_notes: str | None = Field(default=None, max_length=10_000)
    reporter_name: str | None = Field(default=None, max_length=160)
    reporter_contact: str | None = Field(default=None, max_length=254)
    source: ReportSource = ReportSource.EXTERNAL
    reporter_context: ReporterContext = Field(default_factory=ReporterContext)
    tenant_id: UUID | None = None
    project_id: UUID | None = None

    @field_validator("description", mode="before")
    @classmethod
    def description_cannot_be_blank(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            raise ValueError("Description cannot be blank.")
        return value


class StoredReport(BaseModel):
    """The minimum persisted report representation used by application services."""

    id: UUID
    reference: str = Field(pattern=r"^RPT-\d{8}-[A-Z0-9]{8}$")
    description: str
    additional_notes: str | None = None
    report_type: ReportType
    status: ReportStatus
    source: ReportSource
    reporter_name: str | None = None
    reporter_contact: str | None = None
    reporter_context: ReporterContext = Field(default_factory=ReporterContext)
    tenant_id: UUID | None = None
    project_id: UUID | None = None
    submitted_at: datetime
    updated_at: datetime


class ReportHistoryEvent(BaseModel):
    id: UUID
    report_id: UUID
    event_type: HistoryEventType
    actor_type: HistoryActorType
    occurred_at: datetime
    prior_status: ReportStatus | None = None
    new_status: ReportStatus | None = None
    event_text: str | None = None
    actor_user_id: UUID | None = None


class StoredAttachment(BaseModel):
    """Metadata for an attachment stored in the private evidence bucket."""

    id: UUID
    report_id: UUID
    original_filename: str = Field(min_length=1, max_length=255)
    mime_type: str = Field(min_length=1, max_length=120)
    byte_size: int = Field(gt=0)
    storage_object_key: str = Field(min_length=1, max_length=1_024)
    uploaded_at: datetime


class PreparedReportSubmission(BaseModel):
    """A generated report and its initial immutable history event before persistence."""

    report: StoredReport
    created_event: ReportHistoryEvent
