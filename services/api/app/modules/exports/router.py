"""CSV download endpoints (E12-4): the rows the matching list shows, for admins and viewers.

Each export is recorded in the audit trail (who, which list, which filters, how many rows) and
logged without any row data. The file is streamed; the browser downloads it with the normal
sign-in header, so no token ever appears in a link.
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse

from app.core.deps import SessionDep, require_roles
from app.core.logging import get_logger
from app.core.request_info import client_ip
from app.models import User
from app.models.enums import (
    AlertSeverity,
    AlertStatus,
    AlertType,
    AssetStatus,
    EntryMethod,
    Role,
    VisitStatus,
    VisitType,
)
from app.modules.alerts.service import AlertFilters
from app.modules.assets.service import AssetFilters
from app.modules.audit import service as audit
from app.modules.exports import service
from app.modules.visits.queries import VisitFilters

router = APIRouter(prefix="/exports", tags=["exports"])
logger = get_logger("exports")

ReaderUser = Annotated[User, Depends(require_roles(Role.ADMIN, Role.VIEWER))]

_CSV = {200: {"content": {"text/csv": {"schema": {"type": "string", "format": "binary"}}}}}


async def _download(
    export: service.Export, filters: dict[str, Any], user: User, request: Request, db: SessionDep
) -> StreamingResponse:
    used = {k: str(v) for k, v in filters.items() if v is not None}
    audit.record(
        db, action=f"export.{export.name}", entity_type="export", entity_id=None,
        actor_id=user.id, ip=client_ip(request), after={"rows": export.rows, "filters": used},
    )  # fmt: skip
    await db.commit()
    logger.info(
        "export started",
        extra={"export": export.name, "rows": export.rows, "filters": sorted(used),
               "user_id": str(user.id)},
    )  # fmt: skip
    return StreamingResponse(
        export.stream,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{export.filename}"',
            "Cache-Control": "no-store",
            "X-Export-Rows": str(export.rows),
        },
    )


@router.get(
    "/consoles.csv",
    response_class=StreamingResponse,
    responses=_CSV,  # type: ignore[arg-type]
    summary="Consoles as CSV (same filters and sort as the list)",
)
async def export_consoles(
    request: Request,
    user: ReaderUser,
    db: SessionDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    status: AssetStatus | None = None,
    hospital_id: uuid.UUID | None = None,
    region: Annotated[str | None, Query(max_length=60)] = None,
    overdue: bool | None = None,
    tagged: Annotated[
        bool | None, Query(description="false: consoles waiting for a tag to be fitted")
    ] = None,
    sort: Annotated[str | None, Query(max_length=40)] = None,
) -> StreamingResponse:
    filters = AssetFilters(
        q=q,
        status=status,
        hospital_id=hospital_id,
        region=region,
        overdue=overdue,
        tagged=tagged,
    )
    export = await service.consoles(db, filters, sort)
    used = {"q": q, "status": status, "hospital_id": hospital_id, "region": region,
            "overdue": overdue, "sort": sort}  # fmt: skip
    return await _download(export, used, user, request, db)


@router.get(
    "/visits.csv",
    response_class=StreamingResponse,
    responses=_CSV,  # type: ignore[arg-type]
    summary="Visits as CSV (same filters and sort as the list)",
)
async def export_visits(
    request: Request,
    user: ReaderUser,
    db: SessionDep,
    status: VisitStatus | None = None,
    type: VisitType | None = None,
    entry_method: EntryMethod | None = None,
    user_id: uuid.UUID | None = None,
    asset_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    sort: Annotated[str | None, Query(max_length=40)] = None,
) -> StreamingResponse:
    filters = VisitFilters(
        status=status, type_=type, entry_method=entry_method, user_id=user_id,
        asset_id=asset_id, date_from=date_from, date_to=date_to,
    )  # fmt: skip
    export = await service.visit_export(db, filters, sort)
    used = {"status": status, "type": type, "entry_method": entry_method, "user_id": user_id,
            "asset_id": asset_id, "date_from": date_from, "date_to": date_to, "sort": sort}  # fmt: skip
    return await _download(export, used, user, request, db)


@router.get(
    "/alerts.csv",
    response_class=StreamingResponse,
    responses=_CSV,  # type: ignore[arg-type]
    summary="Alerts as CSV (same filters and order as the inbox)",
)
async def export_alerts(
    request: Request,
    user: ReaderUser,
    db: SessionDep,
    status: AlertStatus | None = None,
    open_only: bool = True,
    type: AlertType | None = None,
    severity: AlertSeverity | None = None,
    asset_id: uuid.UUID | None = None,
    assignee_id: uuid.UUID | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> StreamingResponse:
    filters = AlertFilters(
        status=status, open_only=open_only, type_=type, severity=severity, asset_id=asset_id,
        assignee_id=assignee_id, q=q,
    )  # fmt: skip
    export = await service.alert_export(db, filters)
    used = {"status": status, "open_only": None if open_only else False, "type": type,
            "severity": severity, "asset_id": asset_id, "assignee_id": assignee_id, "q": q}  # fmt: skip
    return await _download(export, used, user, request, db)
