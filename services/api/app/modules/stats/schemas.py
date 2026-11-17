"""Dashboard statistics (E12-1)."""

from __future__ import annotations

from datetime import datetime

from app.core.schemas import ApiModel
from app.modules.visits.queries import UserBrief, VisitRow


class OverviewStats(ApiModel):
    consoles: int  # in service (not retired)
    by_status: dict[str, int]  # PENDING_VERIFICATION / VERIFIED / NEEDS_REVIEW / EXCEPTION
    verified_recently: int  # verified within the overdue period
    verified_recently_pct: float  # of consoles in service
    overdue: int  # no visit within the overdue period
    overdue_after_days: int
    visits_7d: int  # verification visits
    visits_30d: int
    outcomes_30d: dict[str, int]  # VERIFIED / NEEDS_REVIEW / EXCEPTION
    without_tag_30d: int  # label scans + nearby picks
    without_tag_pct_30d: float
    registrations_30d: int
    recent_visits: list[VisitRow]


class EngineerActivity(ApiModel):
    engineer: UserBrief
    region: str | None
    visits: int
    verified: int
    needs_review: int
    exceptions: int
    without_tag: int
    last_visit_at: datetime | None
