"""Typed data models and constants for ClipForge multi-platform analytics."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

AnalyticsDateRange = Literal["24h", "7d", "28d", "90d", "365d", "since_published"]
PlatformKey = Literal["youtube", "instagram", "facebook"]

RANGE_DAYS_MAP: dict[str, int] = {
    "24h": 1,
    "7d": 7,
    "28d": 28,
    "90d": 90,
    "365d": 365,
    "since_published": 180,
}


def resolve_range_days(date_range: str | int) -> tuple[AnalyticsDateRange, int]:
    """Normalize a date range label ('24h'|'7d'|'28d'|'90d'|'365d'|'since_published') or day count."""
    if isinstance(date_range, int):
        if date_range <= 1:
            return "24h", 1
        if date_range <= 7:
            return "7d", 7
        if date_range <= 28:
            return "28d", 28
        if date_range <= 90:
            return "90d", 90
        return "365d", 365

    clean = str(date_range).strip().lower()
    if clean in RANGE_DAYS_MAP:
        return clean, RANGE_DAYS_MAP[clean]  # type: ignore[return-value]
    if clean.isdigit():
        return resolve_range_days(int(clean))
    return "28d", 28


@dataclass(frozen=True)
class ConnectedSourceStatus:
    """Connection and sync status for one analytics provider."""

    connected: bool
    status: str
    account_name: str | None = None
    account_id: str | None = None
    scopes: list[str] = field(default_factory=list)
    error: str | None = None
    note: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class SchedulerTelemetrySummary:
    """Summary parsed from local temp/scheduler_state.json if present."""

    found: bool
    total_logged_uploads: int
    last_upload_date: str | None = None
    platforms_active: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
