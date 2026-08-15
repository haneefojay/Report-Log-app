from datetime import UTC, datetime

import pytest

from app.domain.reports import (
    CreateReportCommand,
    HistoryActorType,
    HistoryEventType,
    ReportSource,
    ReportStatus,
)
from app.services.report_service import (
    InMemoryReportRepository,
    ReportService,
)


class FixedReferenceGenerator:
    def generate(self, submitted_at: datetime) -> str:
        return "RPT-20260814-ABC12345"


def test_create_report_persists_new_report_and_created_history() -> None:
    repository = InMemoryReportRepository()
    now = datetime(2026, 8, 14, 12, 0, tzinfo=UTC)
    service = ReportService(
        repository,
        reference_generator=FixedReferenceGenerator(),
        clock=lambda: now,
    )

    report = service.create_report(
        CreateReportCommand(description="The save button does not respond.")
    )

    assert report.reference == "RPT-20260814-ABC12345"
    assert report.status is ReportStatus.NEW
    assert report.source is ReportSource.EXTERNAL
    assert repository.reports[report.id] == report
    assert len(repository.history) == 1
    assert repository.history[0].event_type is HistoryEventType.CREATED
    assert repository.history[0].actor_type is HistoryActorType.EXTERNAL
    assert repository.history[0].new_status is ReportStatus.NEW


def test_internal_report_records_internal_actor() -> None:
    repository = InMemoryReportRepository()
    service = ReportService(repository, reference_generator=FixedReferenceGenerator())

    service.create_report(
        CreateReportCommand(
            description="Internal reproduction report.", source=ReportSource.INTERNAL
        )
    )

    assert repository.history[0].actor_type is HistoryActorType.INTERNAL


def test_blank_description_is_rejected() -> None:
    with pytest.raises(ValueError, match="Description cannot be blank"):
        CreateReportCommand(description="   ")
