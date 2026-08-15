import pytest

from app.services.attachments import (
    AttachmentUploadService,
    AttachmentValidationError,
    IncomingAttachment,
)

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n" + (b"\x00" * 32)


@pytest.fixture
def upload_service() -> AttachmentUploadService:
    return AttachmentUploadService(
        max_attachments=2,
        max_attachment_bytes=64,
        max_total_bytes=96,
    )


def test_validates_file_signature_and_matching_extension(
    upload_service: AttachmentUploadService,
) -> None:
    validated = upload_service.validate(
        [
            IncomingAttachment(
                original_filename="screen.png",
                declared_mime_type="image/png",
                content=PNG_SIGNATURE,
            )
        ]
    )

    assert validated[0].mime_type == "image/png"
    assert validated[0].extension == ".png"


def test_rejects_mismatched_file_extension(
    upload_service: AttachmentUploadService,
) -> None:
    with pytest.raises(AttachmentValidationError, match="does not match"):
        upload_service.validate(
            [
                IncomingAttachment(
                    original_filename="screen.exe",
                    declared_mime_type="image/png",
                    content=PNG_SIGNATURE,
                )
            ]
        )


def test_rejects_files_larger_than_the_individual_limit(
    upload_service: AttachmentUploadService,
) -> None:
    with pytest.raises(AttachmentValidationError, match="larger"):
        upload_service.validate(
            [
                IncomingAttachment(
                    original_filename="large.png",
                    declared_mime_type="image/png",
                    content=PNG_SIGNATURE + (b"0" * 25),
                )
            ]
        )
