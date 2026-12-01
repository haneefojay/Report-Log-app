from __future__ import annotations

import re
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.domain.reports import (
    InternalRole,
    ReportHistoryEvent,
    ReportStatus,
    ReportType,
    StoredAttachment,
    StoredReport,
)

_EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


class InternalUser(BaseModel):
    id: UUID
    display_name: str = Field(min_length=1, max_length=160)
    email: str = Field(min_length=3, max_length=254)
    role: InternalRole
    active: bool
    created_at: datetime


class AccessSubjectType(StrEnum):
    INTERNAL = "internal"
    TESTER = "tester"


class AccessDirectoryEntry(BaseModel):
    id: UUID
    email: str = Field(min_length=3, max_length=254)
    display_name: str | None = Field(default=None, max_length=160)
    subject_type: AccessSubjectType
    internal_role: InternalRole | None = None
    active: bool
    created_at: datetime
    updated_at: datetime


class AccessDirectoryCommand(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    email: str = Field(min_length=3, max_length=254)
    display_name: str | None = Field(default=None, max_length=160)
    subject_type: AccessSubjectType
    internal_role: InternalRole | None = None

    @field_validator("email")
    @classmethod
    def email_must_be_valid(cls, value: str) -> str:
        normalised = value.strip().lower()
        if not _EMAIL_PATTERN.fullmatch(normalised):
            raise ValueError("Enter a valid email address.")
        return normalised

    @model_validator(mode="after")
    def role_matches_subject_type(self) -> AccessDirectoryCommand:
        if (
            self.subject_type is AccessSubjectType.INTERNAL
            and self.internal_role is None
        ):
            raise ValueError("Choose Viewer or Manager for an internal team member.")
        if (
            self.subject_type is AccessSubjectType.TESTER
            and self.internal_role is not None
        ):
            raise ValueError("Tester records cannot have an internal access role.")
        return self


class ReportSummary(BaseModel):
    id: UUID
    reference: str = Field(pattern=r"^RPT-\d{8}-[A-Z0-9]{8}$")
    description: str
    report_type: ReportType
    status: ReportStatus
    source: str
    reporter_name: str | None = None
    submitted_at: datetime
    updated_at: datetime
    attachment_count: int = Field(ge=0)
    tenant_id: UUID | None = None
    project_id: UUID | None = None


class ReportHistoryItem(ReportHistoryEvent):
    model_config = ConfigDict(extra="ignore")

    actor_display_name: str | None = None


class ReportDetail(BaseModel):
    report: StoredReport
    attachments: list[StoredAttachment]
    history: list[ReportHistoryItem]


class ReportActionCommand(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    new_status: ReportStatus | None = None
    internal_note: str | None = Field(default=None, max_length=10_000)
    resolution_note: str | None = Field(default=None, max_length=10_000)
    duplicate_reference: str | None = Field(
        default=None, pattern=r"^RPT-\d{8}-[A-Z0-9]{8}$"
    )

    @model_validator(mode="after")
    def action_changes_something(self) -> ReportActionCommand:
        if not any(
            (
                self.new_status is not None,
                self.internal_note,
                self.resolution_note,
                self.duplicate_reference,
            )
        ):
            raise ValueError("Make a status change, add a note, or link a duplicate.")
        if (
            self.new_status in {ReportStatus.RESOLVED, ReportStatus.CLOSED}
            and not self.resolution_note
        ):
            raise ValueError(
                "Add a short resolution note before resolving or closing this report."
            )
        if self.duplicate_reference and self.new_status not in {
            None,
            ReportStatus.DUPLICATE,
        }:
            raise ValueError("A duplicate link sets the report status to Duplicate.")
        return self
