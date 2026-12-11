"""Pure functions for uptime analytics, kept separate from the DB so they're easy to unit test."""

import math
from collections.abc import Sequence
from datetime import UTC, datetime


def as_utc(value: datetime) -> datetime:
    """SQLite drops tzinfo; treat naive datetimes as UTC so math works on every backend."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def uptime_percent(results: Sequence[bool]) -> float | None:
    if not results:
        return None
    return round(100 * sum(results) / len(results), 3)


def percentile(values: Sequence[float], pct: float) -> float | None:
    """Nearest-rank percentile (the method most monitoring dashboards use)."""
    if not values:
        return None
    if not 0 < pct <= 100:
        raise ValueError("pct must be in (0, 100]")
    ordered = sorted(values)
    rank = math.ceil(pct / 100 * len(ordered))
    return round(ordered[rank - 1], 2)


def mean(values: Sequence[float]) -> float | None:
    return round(sum(values) / len(values), 2) if values else None
