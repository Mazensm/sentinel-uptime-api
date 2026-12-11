"""Applies a check outcome to a monitor: records it, moves the status state machine,
opens/resolves incidents and fires webhooks on transitions.

State machine:
    PENDING/UP --(failures >= threshold)--> DOWN   (opens incident, fires "down" webhook)
    DOWN       --(one success)------------> UP     (resolves incident, fires "recovered" webhook)
"""

import logging
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import CheckResult, Incident, Monitor, MonitorStatus
from app.services.checker import CheckOutcome

log = logging.getLogger("sentinel.runner")


async def apply_outcome(
    session: AsyncSession,
    monitor: Monitor,
    outcome: CheckOutcome,
    *,
    http: httpx.AsyncClient | None = None,
    now: datetime | None = None,
) -> str | None:
    """Persist the outcome and return the transition event ("down", "recovered") if any."""
    now = now or datetime.now(UTC)
    threshold = get_settings().failure_threshold

    session.add(
        CheckResult(
            monitor_id=monitor.id,
            checked_at=now,
            is_up=outcome.is_up,
            status_code=outcome.status_code,
            response_time_ms=outcome.response_time_ms,
            error=outcome.error,
        )
    )
    monitor.last_checked_at = now
    monitor.next_check_at = now + timedelta(seconds=monitor.interval_seconds)

    event: str | None = None
    if outcome.is_up:
        monitor.consecutive_failures = 0
        if monitor.status == MonitorStatus.DOWN:
            event = "recovered"
            open_incident = await _open_incident(session, monitor.id)
            if open_incident:
                open_incident.resolved_at = now
        monitor.status = MonitorStatus.UP
    else:
        monitor.consecutive_failures += 1
        if monitor.status != MonitorStatus.DOWN and monitor.consecutive_failures >= threshold:
            monitor.status = MonitorStatus.DOWN
            event = "down"
            session.add(Incident(monitor_id=monitor.id, started_at=now, cause=outcome.error))

    await session.commit()

    if event and monitor.webhook_url and http is not None:
        await send_webhook(http, monitor, event, outcome, now)
    return event


async def _open_incident(session: AsyncSession, monitor_id: int) -> Incident | None:
    stmt = (
        select(Incident)
        .where(Incident.monitor_id == monitor_id, Incident.resolved_at.is_(None))
        .order_by(Incident.started_at.desc())
        .limit(1)
    )
    return (await session.scalars(stmt)).first()


async def send_webhook(
    http: httpx.AsyncClient,
    monitor: Monitor,
    event: str,
    outcome: CheckOutcome,
    at: datetime,
) -> None:
    payload = {
        "event": f"monitor.{event}",
        "monitor": {"id": monitor.id, "name": monitor.name, "url": monitor.url},
        "status_code": outcome.status_code,
        "error": outcome.error,
        "at": at.isoformat(),
        # Slack/Discord-compatible text field so the webhook works out of the box with both.
        "text": (
            f":red_circle: {monitor.name} is DOWN ({outcome.error})"
            if event == "down"
            else f":large_green_circle: {monitor.name} has recovered"
        ),
    }
    try:
        await http.post(monitor.webhook_url, json=payload, timeout=5)
    except httpx.HTTPError as exc:
        # Alert delivery must never crash the scheduler.
        log.warning("Webhook delivery failed for monitor %s: %s", monitor.id, exc)
