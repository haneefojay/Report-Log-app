from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from secrets import token_hex
from typing import Protocol
from uuid import UUID, uuid4

from app.domain.reports import (
    CreateReportCommand,
    HistoryActorType,
    HistoryEventType,
    PreparedReportSubmission,
    ReportHistoryEvent,
    ReportStatus,
    StoredAttachment,
    StoredReport,
)


class ReportRepository(Protocol):
    """Persistence boundary for an atomic report and history write."""

    def create_report_with_history(
        self, report: StoredReport, history_event: ReportHistoryEvent
    ) -> StoredReport: ...

    def create_report_submission(
        self,
        report: StoredReport,
        history_event: ReportHistoryEvent,
        attachments: list[StoredAttachment],
    ) -> StoredReport: ...


class ReportReferenceGenerator(Protocol):
    def generate(self, submitted_at: datetime) -> str: ...


class RandomReportReferenceGenerator:
    """Create an opaque human-readable reference without exposing report volume."""

    def generate(self, submitted_at: datetime) -> str:
        suffix = token_hex(4).upper()
        return f"RPT-{submitted_at:%Y%m%d}-{suffix}"


class ReportService:
    def __init__(
        self,
        repository: ReportRepository,
        reference_generator: ReportReferenceGenerator | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._repository = repository
        self._reference_generator = (
            reference_generator or RandomReportReferenceGenerator()
        )
        self._clock = clock or (lambda: datetime.now(UTC))

    def prepare_report(self, command: CreateReportCommand) -> PreparedReportSubmission:
        submitted_at = self._clock()
        report = StoredReport(
            id=uuid4(),
            reference=self._reference_generator.generate(submitted_at),
            description=command.description,
            additional_notes=command.additional_notes,
            report_type=command.report_type,
            status=ReportStatus.NEW,
            source=command.source,
            reporter_name=command.reporter_name,
            reporter_contact=command.reporter_contact,
            reporter_context=command.reporter_context,
            tenant_id=command.tenant_id,
            project_id=command.project_id,
            submitted_at=submitted_at,
            updated_at=submitted_at,
        )
        history_event = ReportHistoryEvent(
            id=uuid4(),
            report_id=report.id,
            event_type=HistoryEventType.CREATED,
            actor_type=(
                HistoryActorType.INTERNAL
                if command.source.value == "internal"
                else HistoryActorType.EXTERNAL
            ),
            occurred_at=submitted_at,
            new_status=ReportStatus.NEW,
            event_text="Report created.",
        )
        return PreparedReportSubmission(report=report, created_event=history_event)

    def create_report(self, command: CreateReportCommand) -> StoredReport:
        submission = self.prepare_report(command)
        return self._repository.create_report_with_history(
            submission.report, submission.created_event
        )

    def create_report_submission(
        self,
        submission: PreparedReportSubmission,
        attachments: list[StoredAttachment],
    ) -> StoredReport:
        return self._repository.create_report_submission(
            submission.report, submission.created_event, attachments
        )


class InMemoryReportRepository:
    """Small deterministic repository used by service tests; never use in production."""

    def __init__(self) -> None:
        self.reports: dict[UUID, StoredReport] = {}
        self.attachments: dict[UUID, StoredAttachment] = {}
        self.history: list[ReportHistoryEvent] = []

    def create_report_with_history(
        self, report: StoredReport, history_event: ReportHistoryEvent
    ) -> StoredReport:
        if any(
            existing.reference == report.reference for existing in self.reports.values()
        ):
            raise ValueError("Report reference must be unique.")
        self.reports[report.id] = report
        self.history.append(history_event)
        return report

    def create_report_submission(
        self,
        report: StoredReport,
        history_event: ReportHistoryEvent,
        attachments: list[StoredAttachment],
    ) -> StoredReport:
        stored_report = self.create_report_with_history(report, history_event)
        for attachment in attachments:
            self.attachments[attachment.id] = attachment
            self.history.append(
                ReportHistoryEvent(
                    id=uuid4(),
                    report_id=report.id,
                    event_type=HistoryEventType.ATTACHMENT_ADDED,
                    actor_type=history_event.actor_type,
                    occurred_at=attachment.uploaded_at,
                    event_text="Attachment added.",
                )
            )
        return stored_report
