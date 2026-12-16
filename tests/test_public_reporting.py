from __future__ import annotations

import re
from urllib.parse import urlparse

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services.attachments import InMemoryAttachmentStorage
from app.services.report_service import ReportService

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n" + (b"\x00" * 32)


def test_public_form_is_available_and_explains_the_required_field(
    client: TestClient,
) -> None:
    response = client.get("/report")

    assert response.status_code == 200
    assert "Tell us what you found." in response.text
    assert "Only your description is required." in response.text
    nonce_match = re.search(r'<script nonce="([^"]+)">', response.text)
    assert nonce_match
    assert (
        f"'nonce-{nonce_match.group(1)}'" in response.headers["content-security-policy"]
    )


def test_public_reporting_information_is_available_without_an_account(
    client: TestClient,
) -> None:
    response = client.get("/report/help")

    assert response.status_code == 200
    assert "How reporting works" in response.text
    assert "private to authorised internal reviewers" in response.text
    assert 'href="http://testserver/report"' in response.text


def test_invalid_report_shows_accessible_error_and_preserves_text(
    client: TestClient,
) -> None:
    response = client.post(
        "/report",
        data={"description": "   ", "additional_notes": "I was on the profile page."},
    )

    assert response.status_code == 200
    assert 'role="alert"' in response.text
    assert "Tell us what happened before sending your report." in response.text
    assert "I was on the profile page." in response.text


def test_valid_report_redirects_to_a_private_acknowledgement(
    client: TestClient,
) -> None:
    response = client.post(
        "/report",
        data={
            "description": "Save does not respond after I change my profile.",
            "report_type": "bug",
            "viewport_width": "390",
            "viewport_height": "844",
        },
        headers={"user-agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0) Safari/604.1"},
        follow_redirects=False,
    )

    assert response.status_code == 303
    location = response.headers["location"]
    assert re.fullmatch(
        r"/report/thanks/RPT-\d{8}-[A-Z0-9]{8}", urlparse(location).path
    )

    confirmation = client.get(location)
    assert confirmation.status_code == 200
    assert "Report received" in confirmation.text
    assert re.search(r"RPT-\d{8}-[A-Z0-9]{8}", confirmation.text)

    repository = client.app.state.report_repository
    stored_report = next(iter(repository.reports.values()))
    assert stored_report.reporter_context.browser_family == "Safari"
    assert stored_report.reporter_context.operating_system == "iOS/iPadOS"
    assert stored_report.reporter_context.viewport_width == 390


def test_empty_browser_file_part_is_ignored_on_submit(client: TestClient) -> None:
    boundary = "----ReportLogTestBoundary"
    body = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="description"\r\n\r\n'
        "Report sent from browser without attachments.\r\n"
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="attachments"; filename=""\r\n'
        "Content-Type: application/octet-stream\r\n\r\n"
        "\r\n"
        f"--{boundary}--\r\n"
    ).encode()

    response = client.post(
        "/report",
        content=body,
        headers={"content-type": f"multipart/form-data; boundary={boundary}"},
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert re.fullmatch(
        r"/report/thanks/RPT-\d{8}-[A-Z0-9]{8}",
        urlparse(response.headers["location"]).path,
    )
    assert len(client.app.state.report_repository.reports) == 1
    assert not client.app.state.report_repository.attachments


def test_valid_screenshot_is_stored_privately_with_report_metadata(
    client: TestClient,
) -> None:
    response = client.post(
        "/report",
        data={"description": "The heading overlaps the action button."},
        files={"attachments": ("screen.png", PNG_SIGNATURE, "image/png")},
        follow_redirects=False,
    )

    assert response.status_code == 303
    repository = client.app.state.report_repository
    storage = client.app.state.attachment_storage
    assert len(repository.reports) == 1
    assert len(repository.attachments) == 1
    assert len(repository.history) == 2
    assert len(storage.objects) == 1
    attachment = next(iter(repository.attachments.values()))
    assert attachment.storage_object_key.startswith("reports/")
    assert "screen.png" not in attachment.storage_object_key


def test_invalid_attachment_does_not_create_a_report(client: TestClient) -> None:
    response = client.post(
        "/report",
        data={"description": "This has an invalid file."},
        files={"attachments": ("screen.exe", PNG_SIGNATURE, "image/png")},
    )

    assert response.status_code == 200
    assert "does not match its detected file type" in response.text
    assert not client.app.state.report_repository.reports


def test_persistence_failure_removes_uploaded_files_and_keeps_form_text() -> None:
    storage = InMemoryAttachmentStorage()
    client = TestClient(
        create_app(
            Settings(app_environment="test", _env_file=None),
            report_service=ReportService(FailingReportRepository()),
            attachment_storage=storage,
        )
    )

    response = client.post(
        "/report",
        data={"description": "Keep this text if persistence fails."},
        files={"attachments": ("screen.png", PNG_SIGNATURE, "image/png")},
    )

    assert response.status_code == 503
    assert "Keep this text if persistence fails." in response.text
    assert not storage.objects


def test_rate_limit_returns_a_recoverable_form_response() -> None:
    client = TestClient(
        create_app(
            Settings(
                app_environment="test",
                public_submission_rate_limit=1,
                public_submission_rate_window_seconds=60,
                _env_file=None,
            )
        )
    )

    first = client.post("/report", data={"description": "First report."})
    second = client.post("/report", data={"description": "Second report."})

    assert first.status_code == 200
    assert second.status_code == 429
    assert second.headers["retry-after"]
    assert "Second report." in second.text


class FailingReportRepository:
    def create_report_with_history(self, *args: object) -> object:
        raise RuntimeError("Database unavailable")

    def create_report_submission(self, *args: object) -> object:
        raise RuntimeError("Database unavailable")


def test_landing_page_presents_the_product_and_open_source_links(
    client: TestClient,
) -> None:
    page = client.get("/")

    assert page.status_code == 200
    for anchor in ('id="workflow"', 'id="product"', 'id="features"'):
        assert anchor in page.text
    for anchor in ('id="security"', 'id="open-source"', 'id="faq"'):
        assert anchor in page.text
    assert "https://github.com/haneefojay/Report-Log-app" in page.text
    assert "/blob/master/LICENSE" in page.text
    assert '<meta name="description"' in page.text
    assert "/signup" in page.text
    assert "Up to 5 files per report" in page.text


def test_landing_page_hides_self_serve_signup_when_invite_only() -> None:
    settings = Settings(
        app_environment="test", app_signup_mode="invite_only", _env_file=None
    )
    page = TestClient(create_app(settings)).get("/")

    assert page.status_code == 200
    assert "/signup" not in page.text
    assert "Create your organization" not in page.text
    assert "Sign in to your workspace" in page.text
    assert "This deployment is invite-only" in page.text


def test_landing_page_has_a_large_link_preview_image(client: TestClient) -> None:
    page = client.get("/")

    assert (
        'property="og:image" content="http://127.0.0.1:8000/static/og-image.png"'
        in (page.text)
    )
    assert 'name="twitter:card" content="summary_large_image"' in page.text
    image = client.get("/static/og-image.png")
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/png"


def test_demo_banner_only_appears_in_demo_mode(client: TestClient) -> None:
    banner = "Public demo. Please don’t submit"
    assert banner not in client.get("/").text
    assert "Closed Testing" not in client.get("/report").text

    settings = Settings(app_environment="test", app_demo_mode=True, _env_file=None)
    demo = TestClient(create_app(settings))
    for path in ("/", "/report", "/manage/login"):
        assert banner in demo.get(path).text
