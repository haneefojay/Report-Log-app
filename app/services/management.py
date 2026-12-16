from __future__ import annotations

from typing import Any, Protocol
from uuid import UUID

from app.domain.management import (
    AccessDirectoryCommand,
    AccessDirectoryEntry,
    InternalUser,
    ReportActionCommand,
    ReportDetail,
    ReportSummary,
)
from app.domain.reports import InternalRole, ReportStatus, ReportType, StoredReport
from supabase import Client


class ManagementRepository(Protocol):
    def get_internal_user(self, user_id: UUID) -> InternalUser | None: ...

    def sync_internal_user(
        self, *, user_id: UUID, email: str, display_name: str, role: InternalRole
    ) -> InternalUser: ...

    def is_internal_email_allowed(self, email: str) -> bool: ...

    def get_internal_access_entry(self, email: str) -> AccessDirectoryEntry | None: ...

    def list_access_directory(self) -> list[AccessDirectoryEntry]: ...

    def save_access_entry(
        self,
        *,
        entry_id: UUID | None,
        command: AccessDirectoryCommand,
        actor_user_id: UUID,
    ) -> AccessDirectoryEntry: ...

    def deactivate_access_entry(
        self, *, entry_id: UUID, actor_user_id: UUID
    ) -> AccessDirectoryEntry: ...

    def list_reports(
        self,
        *,
        search: str | None,
        status: ReportStatus | None,
        report_type: ReportType | None,
        tenant_id: UUID | None = None,
        project_id: UUID | None = None,
        include_unscoped: bool = False,
    ) -> list[ReportSummary]: ...

    def count_reports(
        self,
        *,
        tenant_id: UUID | None = None,
        project_id: UUID | None = None,
        include_unscoped: bool = False,
    ) -> dict[ReportStatus, int]: ...

    def get_report_detail(self, reference: str) -> ReportDetail | None: ...

    def apply_action(
        self,
        *,
        reference: str,
        actor_user_id: UUID,
        action: ReportActionCommand,
    ) -> StoredReport: ...


class ManagementService:
    def __init__(self, repository: ManagementRepository) -> None:
        self._repository = repository

    def get_internal_user(self, user_id: UUID) -> InternalUser | None:
        return self._repository.get_internal_user(user_id)

    def sync_internal_user(
        self, *, user_id: UUID, email: str, display_name: str, role: InternalRole
    ) -> InternalUser:
        return self._repository.sync_internal_user(
            user_id=user_id, email=email, display_name=display_name, role=role
        )

    def is_internal_email_allowed(self, email: str) -> bool:
        return self._repository.is_internal_email_allowed(email)

    def get_internal_access_entry(self, email: str) -> AccessDirectoryEntry | None:
        return self._repository.get_internal_access_entry(email)

    def list_access_directory(self) -> list[AccessDirectoryEntry]:
        return self._repository.list_access_directory()

    def save_access_entry(
        self,
        *,
        entry_id: UUID | None,
        command: AccessDirectoryCommand,
        actor: InternalUser,
    ) -> AccessDirectoryEntry:
        return self._repository.save_access_entry(
            entry_id=entry_id, command=command, actor_user_id=actor.id
        )

    def deactivate_access_entry(
        self, *, entry_id: UUID, actor: InternalUser
    ) -> AccessDirectoryEntry:
        return self._repository.deactivate_access_entry(
            entry_id=entry_id, actor_user_id=actor.id
        )

    def list_reports(
        self,
        *,
        search: str | None = None,
        status: ReportStatus | None = None,
        report_type: ReportType | None = None,
        tenant_id: UUID | None = None,
        project_id: UUID | None = None,
        include_unscoped: bool = False,
    ) -> list[ReportSummary]:
        return self._repository.list_reports(
            search=search,
            status=status,
            report_type=report_type,
            tenant_id=tenant_id,
            project_id=project_id,
            include_unscoped=include_unscoped,
        )

    def count_reports(
        self,
        *,
        tenant_id: UUID | None = None,
        project_id: UUID | None = None,
        include_unscoped: bool = False,
    ) -> dict[ReportStatus, int]:
        counts = {report_status: 0 for report_status in ReportStatus}
        counts.update(
            self._repository.count_reports(
                tenant_id=tenant_id,
                project_id=project_id,
                include_unscoped=include_unscoped,
            )
        )
        return counts

    def get_report_detail(self, reference: str) -> ReportDetail | None:
        return self._repository.get_report_detail(reference)

    def apply_action(
        self,
        *,
        reference: str,
        actor: InternalUser,
        action: ReportActionCommand,
        tenant_scoped: bool = False,
    ) -> StoredReport:
        """Apply a triage action.

        Legacy reports (no organization) still require the global Manager role.
        For organization reports the caller has already checked the actor's
        organization role, and the database function re-checks it.
        """
        if not tenant_scoped and actor.role is not InternalRole.MANAGER:
            raise PermissionError("Only managers can update reports.")
        return self._repository.apply_action(
            reference=reference, actor_user_id=actor.id, action=action
        )


class SupabaseManagementRepository:
    """Server-only management adapter. All table access stays inside secure RPCs."""

    def __init__(self, client: Client) -> None:
        self._client = client

    def get_internal_user(self, user_id: UUID) -> InternalUser | None:
        data = (
            self._client.rpc(
                "manage_current_internal_user", {"p_user_id": str(user_id)}
            )
            .execute()
            .data
        )
        row = _optional_single_result(data)
        return InternalUser.model_validate(row) if row else None

    def sync_internal_user(
        self, *, user_id: UUID, email: str, display_name: str, role: InternalRole
    ) -> InternalUser:
        data = (
            self._client.rpc(
                "manage_sync_internal_user",
                {
                    "p_user_id": str(user_id),
                    "p_email": email,
                    "p_display_name": display_name,
                    "p_initial_role": role.value,
                },
            )
            .execute()
            .data
        )
        return InternalUser.model_validate(_single_result(data))

    def is_internal_email_allowed(self, email: str) -> bool:
        data = (
            self._client.rpc("manage_is_internal_email_allowed", {"p_email": email})
            .execute()
            .data
        )
        return bool(data)

    def get_internal_access_entry(self, email: str) -> AccessDirectoryEntry | None:
        data = (
            self._client.rpc("manage_get_internal_access_entry", {"p_email": email})
            .execute()
            .data
        )
        row = _optional_single_result(data)
        return AccessDirectoryEntry.model_validate(row) if row else None

    def list_access_directory(self) -> list[AccessDirectoryEntry]:
        data = self._client.rpc("manage_list_access_directory").execute().data
        return [AccessDirectoryEntry.model_validate(item) for item in data or []]

    def save_access_entry(
        self,
        *,
        entry_id: UUID | None,
        command: AccessDirectoryCommand,
        actor_user_id: UUID,
    ) -> AccessDirectoryEntry:
        data = (
            self._client.rpc(
                "manage_save_access_directory_entry",
                {
                    "p_entry_id": str(entry_id) if entry_id else None,
                    "p_email": command.email.lower(),
                    "p_display_name": command.display_name,
                    "p_subject_type": command.subject_type.value,
                    "p_internal_role": (
                        command.internal_role.value if command.internal_role else None
                    ),
                    "p_actor_user_id": str(actor_user_id),
                },
            )
            .execute()
            .data
        )
        return AccessDirectoryEntry.model_validate(_single_result(data))

    def deactivate_access_entry(
        self, *, entry_id: UUID, actor_user_id: UUID
    ) -> AccessDirectoryEntry:
        data = (
            self._client.rpc(
                "manage_deactivate_access_directory_entry",
                {"p_entry_id": str(entry_id), "p_actor_user_id": str(actor_user_id)},
            )
            .execute()
            .data
        )
        return AccessDirectoryEntry.model_validate(_single_result(data))

    def list_reports(
        self,
        *,
        search: str | None,
        status: ReportStatus | None,
        report_type: ReportType | None,
        tenant_id: UUID | None = None,
        project_id: UUID | None = None,
        include_unscoped: bool = False,
    ) -> list[ReportSummary]:
        data = (
            self._client.rpc(
                "manage_list_tenant_reports",
                {
                    "p_search": search or None,
                    "p_status": status.value if status else None,
                    "p_report_type": report_type.value if report_type else None,
                    "p_tenant_id": str(tenant_id) if tenant_id else None,
                    "p_project_id": str(project_id) if project_id else None,
                    "p_include_unscoped": include_unscoped,
                },
            )
            .execute()
            .data
        )
        return [ReportSummary.model_validate(item) for item in data or []]

    def count_reports(
        self,
        *,
        tenant_id: UUID | None = None,
        project_id: UUID | None = None,
        include_unscoped: bool = False,
    ) -> dict[ReportStatus, int]:
        data = (
            self._client.rpc(
                "manage_tenant_report_counts",
                {
                    "p_tenant_id": str(tenant_id) if tenant_id else None,
                    "p_project_id": str(project_id) if project_id else None,
                    "p_include_unscoped": include_unscoped,
                },
            )
            .execute()
            .data
        )
        return {
            ReportStatus(item["status"]): int(item["report_count"])
            for item in data or []
        }

    def get_report_detail(self, reference: str) -> ReportDetail | None:
        data = (
            self._client.rpc("manage_report_detail", {"p_reference": reference})
            .execute()
            .data
        )
        if data is None:
            return None
        return ReportDetail.model_validate(data)

    def apply_action(
        self,
        *,
        reference: str,
        actor_user_id: UUID,
        action: ReportActionCommand,
    ) -> StoredReport:
        data = (
            self._client.rpc(
                "manage_apply_report_action",
                {
                    "p_reference": reference,
                    "p_actor_user_id": str(actor_user_id),
                    "p_new_status": action.new_status.value
                    if action.new_status
                    else None,
                    "p_internal_note": action.internal_note or None,
                    "p_resolution_note": action.resolution_note or None,
                    "p_duplicate_reference": action.duplicate_reference or None,
                },
            )
            .execute()
            .data
        )
        return StoredReport.model_validate(_single_result(data))


def _single_result(data: Any) -> dict[str, Any]:
    if isinstance(data, list):
        if len(data) != 1:
            raise RuntimeError("Management request did not return exactly one record.")
        return data[0]
    if isinstance(data, dict):
        return data
    raise RuntimeError("Management request returned an unexpected response.")


def _optional_single_result(data: Any) -> dict[str, Any] | None:
    if data is None:
        return None
    if isinstance(data, list):
        if not data:
            return None
        if len(data) != 1:
            raise RuntimeError("Management identity lookup returned multiple records.")
        return data[0]
    if isinstance(data, dict):
        return data or None
    raise RuntimeError("Management identity lookup returned an unexpected response.")
