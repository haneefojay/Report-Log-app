from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from app.domain.management import InternalUser
from app.domain.reports import InternalRole
from app.services.management import ManagementService
from supabase import Client

_EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


class ManagementAuthenticationError(RuntimeError):
    """Raised when an internal session cannot be established safely."""


@dataclass(frozen=True)
class AuthenticatedUser:
    id: UUID
    email: str
    display_name: str


class ManagementAuthenticationService:
    """Server-owned magic-link authentication and allowlist enforcement."""

    def __init__(
        self,
        client: Client,
        management_service: ManagementService,
        *,
        administrator_email: str,
        public_url: str,
    ) -> None:
        self._client = client
        self._management_service = management_service
        self._administrator_email = normalise_email(administrator_email)
        self._public_url = public_url.rstrip("/")

    def request_magic_link(self, email: str) -> bool:
        normalised_email = normalise_email(email)
        if not self._is_email_allowed(normalised_email):
            return False

        self._client.auth.sign_in_with_otp(
            {
                "email": normalised_email,
                "options": {
                    "email_redirect_to": f"{self._public_url}/manage/auth/callback",
                    "should_create_user": True,
                },
            }
        )
        return True

    def establish_from_access_token(self, access_token: str) -> InternalUser:
        try:
            user_response = self._client.auth.get_user(access_token)
            auth_user = user_response.user
        except Exception as error:
            raise ManagementAuthenticationError(
                "The sign-in link is invalid or expired."
            ) from error
        return self._sync_authenticated_user(auth_user)

    def establish_from_token_hash(
        self, token_hash: str, token_type: str
    ) -> InternalUser:
        if token_type not in {"email", "magiclink"}:
            raise ManagementAuthenticationError(
                "The sign-in link is not valid for this app."
            )
        try:
            response = self._client.auth.verify_otp(
                {"token_hash": token_hash, "type": token_type}
            )
            if response.session is None:
                raise ManagementAuthenticationError(
                    "The sign-in link did not create a session."
                )
        except ManagementAuthenticationError:
            raise
        except Exception as error:
            raise ManagementAuthenticationError(
                "The sign-in link is invalid or expired."
            ) from error
        return self.establish_from_access_token(response.session.access_token)

    def _sync_authenticated_user(self, auth_user: Any) -> InternalUser:
        email_value = getattr(auth_user, "email", None)
        if not isinstance(email_value, str):
            raise ManagementAuthenticationError(
                "Your authenticated account does not have an email."
            )
        email = normalise_email(email_value)
        access_entry = self._management_service.get_internal_access_entry(email)
        if email != self._administrator_email and access_entry is None:
            raise ManagementAuthenticationError(
                "This account is not authorised for the management area."
            )

        user_id = UUID(str(auth_user.id))
        metadata = getattr(auth_user, "user_metadata", None)
        display_name = _display_name(metadata, email)
        role = (
            InternalRole.MANAGER
            if email == self._administrator_email
            else access_entry.internal_role
        )
        if role is None:
            raise ManagementAuthenticationError(
                "This account is not authorised for the management area."
            )
        return self._management_service.sync_internal_user(
            user_id=user_id,
            email=email,
            display_name=display_name,
            role=role,
        )

    def _is_email_allowed(self, email: str) -> bool:
        return (
            email == self._administrator_email
            or self._management_service.is_internal_email_allowed(email)
        )


def normalise_email(value: str) -> str:
    email = value.strip().lower()
    if not _EMAIL_PATTERN.fullmatch(email):
        raise ManagementAuthenticationError("Enter a valid email address.")
    return email


def _display_name(metadata: object, email: str) -> str:
    if isinstance(metadata, dict):
        for key in ("full_name", "name", "display_name"):
            value = metadata.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()[:160]
    return email
