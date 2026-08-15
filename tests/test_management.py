import pytest
from fastapi.testclient import TestClient

from app.domain.management import (
    AccessDirectoryCommand,
    AccessSubjectType,
    ReportActionCommand,
)
from app.domain.reports import InternalRole, ReportStatus


def test_management_queue_redirects_to_internal_sign_in(client: TestClient) -> None:
    response = client.get("/manage/reports", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"].endswith("/manage/login")


def test_management_login_is_clear_when_not_configured(client: TestClient) -> None:
    response = client.post("/manage/login", data={"email": "manager@example.com"})

    assert response.status_code == 503
    assert "Internal access has not been configured yet." in response.text


def test_resolving_requires_a_resolution_note() -> None:
    with pytest.raises(ValueError, match="resolution note"):
        ReportActionCommand(new_status=ReportStatus.RESOLVED)


def test_duplicate_link_cannot_be_combined_with_another_status() -> None:
    with pytest.raises(ValueError, match="Duplicate"):
        ReportActionCommand(
            new_status=ReportStatus.IN_PROGRESS,
            duplicate_reference="RPT-20260815-ABC12345",
        )


def test_internal_directory_entry_requires_an_internal_role() -> None:
    with pytest.raises(ValueError, match="Viewer or Manager"):
        AccessDirectoryCommand(
            email="viewer@example.com", subject_type=AccessSubjectType.INTERNAL
        )


def test_tester_directory_entry_cannot_receive_internal_permissions() -> None:
    with pytest.raises(ValueError, match="Tester records"):
        AccessDirectoryCommand(
            email="tester@example.com",
            subject_type=AccessSubjectType.TESTER,
            internal_role=InternalRole.MANAGER,
        )
