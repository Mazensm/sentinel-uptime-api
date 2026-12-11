from datetime import UTC, datetime, timedelta

import httpx
from fastapi import APIRouter, Query, Response, status
from sqlalchemy import func, select

from app.config import get_settings
from app.deps import CurrentUser, OwnedMonitor, SessionDep
from app.models import CheckResult, Incident, Monitor, MonitorStatus
from app.schemas import (
    CheckOut,
    IncidentOut,
    MonitorCreate,
    MonitorOut,
    MonitorUpdate,
    Page,
    UptimeStats,
)
from app.services import stats
from app.services.checker import run_check
from app.services.runner import apply_outcome

router = APIRouter(prefix="/monitors", tags=["monitors"])


@router.post("", response_model=MonitorOut, status_code=status.HTTP_201_CREATED)
async def create_monitor(body: MonitorCreate, session: SessionDep, user: CurrentUser) -> Monitor:
    data = body.model_dump(mode="json")
    monitor = Monitor(owner_id=user.id, **data)
    session.add(monitor)
    await session.commit()
    await session.refresh(monitor)
    return monitor


@router.get("", response_model=Page[MonitorOut])
async def list_monitors(
    session: SessionDep,
    user: CurrentUser,
    status_filter: MonitorStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> Page[MonitorOut]:
    base = select(Monitor).where(Monitor.owner_id == user.id)
    if status_filter:
        base = base.where(Monitor.status == status_filter)
    total = await session.scalar(select(func.count()).select_from(base.subquery()))
    rows = await session.scalars(base.order_by(Monitor.id).limit(limit).offset(offset))
    return Page(
        items=[MonitorOut.model_validate(m) for m in rows],
        total=total or 0,
        limit=limit,
        offset=offset,
    )


@router.get("/{monitor_id}", response_model=MonitorOut)
async def get_monitor(monitor: OwnedMonitor) -> Monitor:
    return monitor


@router.patch("/{monitor_id}", response_model=MonitorOut)
async def update_monitor(
    body: MonitorUpdate, monitor: OwnedMonitor, session: SessionDep
) -> Monitor:
    changes = body.model_dump(mode="json", exclude_unset=True)
    for field, value in changes.items():
        setattr(monitor, field, value)
    if changes.get("is_active") is False:
        monitor.status = MonitorStatus.PAUSED
    elif changes.get("is_active") is True and monitor.status == MonitorStatus.PAUSED:
        monitor.status = MonitorStatus.PENDING
        monitor.next_check_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(monitor)
    return monitor


@router.delete("/{monitor_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_monitor(monitor: OwnedMonitor, session: SessionDep) -> Response:
    await session.delete(monitor)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{monitor_id}/check", response_model=CheckOut)
async def check_now(monitor: OwnedMonitor, session: SessionDep) -> CheckResult:
    """Run a check immediately instead of waiting for the scheduler."""
    settings = get_settings()
    async with httpx.AsyncClient() as http:
        outcome = await run_check(
            http,
            url=monitor.url,
            method=monitor.method,
            expected_status=monitor.expected_status,
            timeout=settings.check_timeout_seconds,
        )
        await apply_outcome(session, monitor, outcome, http=http)
    latest = await session.scalar(
        select(CheckResult)
        .where(CheckResult.monitor_id == monitor.id)
        .order_by(CheckResult.id.desc())
        .limit(1)
    )
    return latest


@router.get("/{monitor_id}/checks", response_model=Page[CheckOut])
async def list_checks(
    monitor: OwnedMonitor,
    session: SessionDep,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> Page[CheckOut]:
    base = select(CheckResult).where(CheckResult.monitor_id == monitor.id)
    total = await session.scalar(select(func.count()).select_from(base.subquery()))
    rows = await session.scalars(
        base.order_by(CheckResult.checked_at.desc()).limit(limit).offset(offset)
    )
    return Page(
        items=[CheckOut.model_validate(c) for c in rows],
        total=total or 0,
        limit=limit,
        offset=offset,
    )


@router.get("/{monitor_id}/incidents", response_model=list[IncidentOut])
async def list_incidents(monitor: OwnedMonitor, session: SessionDep) -> list[IncidentOut]:
    rows = await session.scalars(
        select(Incident)
        .where(Incident.monitor_id == monitor.id)
        .order_by(Incident.started_at.desc())
        .limit(100)
    )
    out = []
    for incident in rows:
        item = IncidentOut.model_validate(incident)
        if incident.resolved_at:
            delta = stats.as_utc(incident.resolved_at) - stats.as_utc(incident.started_at)
            item.duration_seconds = delta.total_seconds()
        out.append(item)
    return out


@router.get("/{monitor_id}/stats", response_model=UptimeStats)
async def monitor_stats(
    monitor: OwnedMonitor,
    session: SessionDep,
    window_hours: int = Query(default=24, ge=1, le=24 * 90),
) -> UptimeStats:
    since = datetime.now(UTC) - timedelta(hours=window_hours)
    rows = (
        await session.execute(
            select(CheckResult.is_up, CheckResult.response_time_ms).where(
                CheckResult.monitor_id == monitor.id, CheckResult.checked_at >= since
            )
        )
    ).all()
    ups = [r.is_up for r in rows]
    times = [r.response_time_ms for r in rows if r.response_time_ms is not None]
    return UptimeStats(
        monitor_id=monitor.id,
        window_hours=window_hours,
        total_checks=len(ups),
        successful_checks=sum(ups),
        uptime_percent=stats.uptime_percent(ups),
        avg_response_ms=stats.mean(times),
        p95_response_ms=stats.percentile(times, 95),
    )
