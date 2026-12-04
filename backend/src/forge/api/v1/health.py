"""Liveness, readiness and version endpoints."""

import asyncio

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import text

from forge.core.logging import get_logger

router = APIRouter(tags=["health"])
log = get_logger("forge.health")


class HealthStatus(BaseModel):
    status: str


class ReadyStatus(BaseModel):
    status: str
    database: str


class VersionInfo(BaseModel):
    version: str
    git_sha: str


@router.get("/health/live", response_model=HealthStatus, operation_id="getLiveness")
async def live() -> HealthStatus:
    return HealthStatus(status="ok")


@router.get(
    "/health/ready",
    response_model=ReadyStatus,
    responses={503: {"model": ReadyStatus}},
    operation_id="getReadiness",
)
async def ready(request: Request) -> ReadyStatus | JSONResponse:
    engine = request.app.state.engine
    try:
        async with asyncio.timeout(2):
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
    except Exception as exc:  # any failure means "not ready"; details only in logs
        log.warning("readiness_check_failed", error_type=type(exc).__name__)
        return JSONResponse({"status": "unavailable", "database": "unavailable"}, status_code=503)
    return ReadyStatus(status="ok", database="ok")


@router.get("/version", response_model=VersionInfo, operation_id="getVersion")
async def version(request: Request) -> VersionInfo:
    settings = request.app.state.settings
    return VersionInfo(version=settings.app_version, git_sha=settings.git_sha)
