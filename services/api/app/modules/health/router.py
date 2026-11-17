"""Liveness and readiness probes for the orchestrator / load balancer."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Response, status

from app.core import db
from app.core.logging import get_logger

router = APIRouter(tags=["health"])
logger = get_logger("health")


@router.get("/healthz", summary="Liveness: the process is up")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/readyz", summary="Readiness: dependencies are reachable")
async def readyz(response: Response) -> dict[str, str]:
    try:
        await asyncio.wait_for(db.ping(), timeout=2)
    except Exception:
        logger.warning("readiness check failed: database unreachable", exc_info=True)
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unavailable", "database": "down"}
    return {"status": "ok", "database": "up"}
