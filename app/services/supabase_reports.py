from __future__ import annotations

from typing import Any

from app.domain.reports import ReportHistoryEvent, StoredAttachment, StoredReport
from supabase import Client


class SupabaseReportRepository:
    """Production persistence adapter backed by the migration's transaction RPC."""

    def __init__(self, client: Client) -> None:
        self._client = client

    def create_report_with_history(
        self, report: StoredReport, history_event: ReportHistoryEvent
    ) -> StoredReport:
        return self.create_report_submission(report, history_event, [])

    def create_report_submission(
        self,
        report: StoredReport,
        history_event: ReportHistoryEvent,
        attachments: list[StoredAttachment],
    ) -> StoredReport:
        response = self._client.rpc(
            "create_report_submission",
            {
                "p_report": report.model_dump(mode="json"),
                "p_created_event": history_event.model_dump(mode="json"),
                "p_attachments": [item.model_dump(mode="json") for item in attachments],
            },
        ).execute()
        return StoredReport.model_validate(_single_result(response.data))


def _single_result(data: Any) -> dict[str, Any]:
    if isinstance(data, list):
        if len(data) != 1:
            raise RuntimeError("Report persistence did not return exactly one report.")
        return data[0]
    if isinstance(data, dict):
        return data
    raise RuntimeError("Report persistence returned an unexpected response.")
