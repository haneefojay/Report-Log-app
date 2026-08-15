from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.core.config import Settings

router = APIRouter(tags=["system"])


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


SettingsDep = Annotated[Settings, Depends(get_app_settings)]


class HealthResponse(BaseModel):
    status: str
    environment: str
    supabase_configured: bool


class ReadinessResponse(BaseModel):
    status: str
    supabase_configured: bool
    management_configured: bool


@router.get("/health")
def get_health(settings: SettingsDep) -> HealthResponse:
    """Liveness endpoint that intentionally exposes no credentials or report data."""

    return HealthResponse(
        status="ok",
        environment=settings.app_environment,
        supabase_configured=settings.has_supabase_configuration,
    )


@router.get("/ready", response_model=None)
def get_readiness(settings: SettingsDep) -> JSONResponse:
    """Configuration readiness for hosts without credentials or report data."""

    ready = (
        settings.app_environment != "production" or settings.management_is_configured
    )
    body = ReadinessResponse(
        status="ready" if ready else "not_ready",
        supabase_configured=settings.has_supabase_configuration,
        management_configured=settings.management_is_configured,
    )
    return JSONResponse(content=body.model_dump(), status_code=200 if ready else 503)
