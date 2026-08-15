from __future__ import annotations

from app.core.config import Settings
from supabase import Client, create_client


def create_server_supabase_client(settings: Settings) -> Client:
    """Create a server-only Supabase client after validating required secrets exist."""

    if not settings.has_supabase_configuration:
        raise RuntimeError("Supabase is not configured for this environment.")

    assert settings.supabase_url is not None
    assert settings.supabase_service_role_key is not None
    return create_client(
        str(settings.supabase_url),
        settings.supabase_service_role_key.get_secret_value(),
    )
