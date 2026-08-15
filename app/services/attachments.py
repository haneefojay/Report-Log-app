from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol
from uuid import UUID, uuid4

import filetype

from app.domain.reports import StoredAttachment
from supabase import Client

PRIVATE_ATTACHMENT_BUCKET = "report-attachments"

_ALLOWED_MIME_TYPES = {
    "image/jpeg": {".jpg", ".jpeg"},
    "image/png": {".png"},
    "image/webp": {".webp"},
    "video/mp4": {".mp4"},
    "video/quicktime": {".mov"},
    "application/pdf": {".pdf"},
}


class AttachmentValidationError(ValueError):
    """Raised when a submitted file is unsafe or outside the agreed upload policy."""


class AttachmentStorageError(RuntimeError):
    """Raised when evidence cannot be stored privately and recoverably."""


@dataclass(frozen=True)
class IncomingAttachment:
    original_filename: str
    declared_mime_type: str | None
    content: bytes


@dataclass(frozen=True)
class ValidatedAttachment:
    original_filename: str
    mime_type: str
    content: bytes
    extension: str


class AttachmentStorage(Protocol):
    def upload_all(
        self, report_id: UUID, attachments: list[ValidatedAttachment]
    ) -> list[StoredAttachment]: ...

    def delete_all(self, attachments: list[StoredAttachment]) -> None: ...

    def create_signed_url(
        self, attachment: StoredAttachment, expires_in: int, *, download: bool = False
    ) -> str: ...


class AttachmentUploadService:
    def __init__(
        self,
        max_attachments: int,
        max_attachment_bytes: int,
        max_total_bytes: int,
    ) -> None:
        self._max_attachments = max_attachments
        self._max_attachment_bytes = max_attachment_bytes
        self._max_total_bytes = max_total_bytes

    @property
    def max_attachments(self) -> int:
        return self._max_attachments

    @property
    def max_attachment_bytes(self) -> int:
        return self._max_attachment_bytes

    def validate(self, incoming: list[IncomingAttachment]) -> list[ValidatedAttachment]:
        if len(incoming) > self._max_attachments:
            raise AttachmentValidationError(
                f"You can attach up to {self._max_attachments} files."
            )

        total_size = sum(len(attachment.content) for attachment in incoming)
        if total_size > self._max_total_bytes:
            raise AttachmentValidationError(
                "Your attachments are larger than the allowed total size."
            )

        validated: list[ValidatedAttachment] = []
        for attachment in incoming:
            if not attachment.original_filename.strip():
                raise AttachmentValidationError(
                    "One attachment does not have a file name."
                )
            if not attachment.content:
                raise AttachmentValidationError(
                    f"{attachment.original_filename} is empty."
                )
            if len(attachment.content) > self._max_attachment_bytes:
                raise AttachmentValidationError(
                    f"{attachment.original_filename} is larger than the allowed "
                    "file size."
                )

            kind = filetype.guess(attachment.content)
            if kind is None or kind.mime not in _ALLOWED_MIME_TYPES:
                raise AttachmentValidationError(
                    f"{attachment.original_filename} is not a supported image, "
                    "video, or PDF."
                )

            extension = Path(attachment.original_filename).suffix.lower()
            if extension not in _ALLOWED_MIME_TYPES[kind.mime]:
                raise AttachmentValidationError(
                    f"{attachment.original_filename} does not match its detected "
                    "file type."
                )

            declared_type = (attachment.declared_mime_type or "").lower()
            if declared_type not in {"", "application/octet-stream", kind.mime}:
                raise AttachmentValidationError(
                    f"{attachment.original_filename} does not match its declared "
                    "file type."
                )

            validated.append(
                ValidatedAttachment(
                    original_filename=attachment.original_filename,
                    mime_type=kind.mime,
                    content=attachment.content,
                    extension=extension,
                )
            )
        return validated


class InMemoryAttachmentStorage:
    """Development/test-only private storage stand-in.

    It is never selected in production.
    """

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def upload_all(
        self, report_id: UUID, attachments: list[ValidatedAttachment]
    ) -> list[StoredAttachment]:
        stored: list[StoredAttachment] = []
        for attachment in attachments:
            attachment_id = uuid4()
            object_key = f"reports/{report_id}/{attachment_id}{attachment.extension}"
            self.objects[object_key] = attachment.content
            stored.append(
                StoredAttachment(
                    id=attachment_id,
                    report_id=report_id,
                    original_filename=attachment.original_filename,
                    mime_type=attachment.mime_type,
                    byte_size=len(attachment.content),
                    storage_object_key=object_key,
                    uploaded_at=datetime.now(UTC),
                )
            )
        return stored

    def delete_all(self, attachments: list[StoredAttachment]) -> None:
        for attachment in attachments:
            self.objects.pop(attachment.storage_object_key, None)

    def create_signed_url(
        self, attachment: StoredAttachment, expires_in: int, *, download: bool = False
    ) -> str:
        if attachment.storage_object_key not in self.objects:
            raise AttachmentStorageError("The attachment is no longer available.")
        action = "download" if download else "view"
        return f"/manage/testing-attachments/{attachment.id}?action={action}"


class SupabaseAttachmentStorage:
    def __init__(self, client: Client) -> None:
        self._bucket = client.storage.from_(PRIVATE_ATTACHMENT_BUCKET)

    def upload_all(
        self, report_id: UUID, attachments: list[ValidatedAttachment]
    ) -> list[StoredAttachment]:
        stored: list[StoredAttachment] = []
        try:
            for attachment in attachments:
                attachment_id = uuid4()
                object_key = (
                    f"reports/{report_id}/{attachment_id}{attachment.extension}"
                )
                self._bucket.upload(
                    path=object_key,
                    file=attachment.content,
                    file_options={
                        "content-type": attachment.mime_type,
                        "upsert": "false",
                    },
                )
                stored.append(
                    StoredAttachment(
                        id=attachment_id,
                        report_id=report_id,
                        original_filename=attachment.original_filename,
                        mime_type=attachment.mime_type,
                        byte_size=len(attachment.content),
                        storage_object_key=object_key,
                        uploaded_at=datetime.now(UTC),
                    )
                )
        except Exception as error:
            self.delete_all(stored)
            raise AttachmentStorageError(
                "We could not store your attachments. Please try again or submit "
                "without them."
            ) from error
        return stored

    def delete_all(self, attachments: list[StoredAttachment]) -> None:
        if attachments:
            self._bucket.remove([item.storage_object_key for item in attachments])

    def create_signed_url(
        self, attachment: StoredAttachment, expires_in: int, *, download: bool = False
    ) -> str:
        try:
            options = {"download": attachment.original_filename} if download else None
            response = self._bucket.create_signed_url(
                attachment.storage_object_key, expires_in, options
            )
            signed_url = response.get("signedURL") or response.get("signedUrl")
        except Exception as error:
            raise AttachmentStorageError(
                "We could not open this attachment."
            ) from error
        if not signed_url:
            raise AttachmentStorageError("We could not open this attachment.")
        return signed_url
