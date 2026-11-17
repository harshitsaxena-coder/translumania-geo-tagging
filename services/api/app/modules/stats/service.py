"""Dashboard statistics (E12-1): SQL aggregates, no row-by-row work."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rules import verification_rules
from app.models import Asset, User, Visit
from app.models.enums import AssetStatus, EntryMethod, Role, VisitStatus, VisitType
from app.modules.stats.schemas import EngineerActivity, OverviewStats
from app.modules.visits.queries import UserBrief, visit_rows

RECENT_VISITS = 8


def _pct(part: int, whole: int) -> float:
    return round(100 * part / whole, 1) if whole else 0.0


async def overview(db: AsyncSession, now: datetime | None = None) -> OverviewStats:
    now = now or datetime.now(UTC)
    rules = await verification_rules(db)
    cutoff = now - timedelta(days=rules.overdue_after_days)
    in_service = Asset.status != AssetStatus.RETIRED

    by_status = {
        status.value: int(count)
        for status, count in (
            await db.execute(
                select(Asset.status, func.count()).where(in_service).group_by(Asset.status)
            )
        ).all()
    }
    consoles = sum(by_status.values())
    verified_recently = int(
        await db.scalar(select(func.count()).where(in_service, Asset.last_verified_at >= cutoff))
        or 0
    )
    overdue = int(
        await db.scalar(
            select(func.count()).where(
                in_service, func.coalesce(Asset.last_visit_at, Asset.created_at) < cutoff
            )
        )
        or 0
    )

    verification = Visit.type == VisitType.VERIFICATION
    since_30, since_7 = now - timedelta(days=30), now - timedelta(days=7)
    outcomes = {
        status.value: int(count)
        for status, count in (
            await db.execute(
                select(Visit.status, func.count())
                .where(verification, Visit.created_at >= since_30)
                .group_by(Visit.status)
            )
        ).all()
    }
    visits_30d = sum(outcomes.values())
    visits_7d = int(
        await db.scalar(select(func.count()).where(verification, Visit.created_at >= since_7)) or 0
    )
    without_tag = int(
        await db.scalar(
            select(func.count()).where(
                verification, Visit.created_at >= since_30, Visit.entry_method != EntryMethod.NFC
            )
        )
        or 0
    )
    registrations = int(
        await db.scalar(
            select(func.count()).where(
                Visit.type == VisitType.REGISTRATION, Visit.created_at >= since_30
            )
        )
        or 0
    )
    recent = list(
        (
            await db.execute(select(Visit).order_by(Visit.created_at.desc()).limit(RECENT_VISITS))
        ).scalars()
    )
    return OverviewStats(
        consoles=consoles,
        by_status=by_status,
        verified_recently=verified_recently,
        verified_recently_pct=_pct(verified_recently, consoles),
        overdue=overdue,
        overdue_after_days=rules.overdue_after_days,
        visits_7d=visits_7d,
        visits_30d=visits_30d,
        outcomes_30d=outcomes,
        without_tag_30d=without_tag,
        without_tag_pct_30d=_pct(without_tag, visits_30d),
        registrations_30d=registrations,
        recent_visits=await visit_rows(db, recent),
    )


async def engineers(
    db: AsyncSession, days: int = 30, now: datetime | None = None
) -> list[EngineerActivity]:
    """Verification activity per active engineer over the last ``days`` (busiest first)."""
    since = (now or datetime.now(UTC)) - timedelta(days=days)

    joined = (
        (Visit.user_id == User.id)
        & (Visit.type == VisitType.VERIFICATION)
        & (Visit.created_at >= since)
    )
    rows = (
        await db.execute(
            select(
                User,
                func.count(Visit.id),
                func.count(Visit.id).filter(Visit.status == VisitStatus.VERIFIED),
                func.count(Visit.id).filter(Visit.status == VisitStatus.NEEDS_REVIEW),
                func.count(Visit.id).filter(Visit.status == VisitStatus.EXCEPTION),
                func.count(Visit.id).filter(Visit.entry_method != EntryMethod.NFC),
                func.max(Visit.created_at),
            )
            .outerjoin(Visit, joined)
            .where(User.role == Role.ENGINEER, User.is_active.is_(True))
            .group_by(User.id)
            .order_by(func.count(Visit.id).desc(), User.full_name)
        )
    ).all()
    return [
        EngineerActivity(
            engineer=UserBrief.model_validate(user),
            region=user.region,
            visits=total,
            verified=verified,
            needs_review=review,
            exceptions=exceptions,
            without_tag=no_tag,
            last_visit_at=last,
        )
        for user, total, verified, review, exceptions, no_tag, last in rows
    ]
