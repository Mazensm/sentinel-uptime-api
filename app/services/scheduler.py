"""Background loop that finds monitors that are due and checks them concurrently."""

import asyncio
import contextlib
import logging
from datetime import UTC, datetime

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.config import get_settings
from app.models import Monitor
from app.services.checker import run_check
from app.services.runner import apply_outcome

log = logging.getLogger("sentinel.scheduler")


async def run_due_checks(
    sessionmaker: async_sessionmaker, http: httpx.AsyncClient, now: datetime | None = None
) -> int:
    """Run one scheduler tick. Returns how many monitors were checked."""
    settings = get_settings()
    now = now or datetime.now(UTC)

    async with sessionmaker() as session:
        stmt = (
            select(Monitor.id)
            .where(Monitor.is_active.is_(True), Monitor.next_check_at <= now)
            .order_by(Monitor.next_check_at)
            .limit(500)
        )
        due_ids = list(await session.scalars(stmt))

    semaphore = asyncio.Semaphore(settings.max_concurrent_checks)

    async def check_one(monitor_id: int) -> None:
        async with semaphore, sessionmaker() as session:
            monitor = await session.get(Monitor, monitor_id)
            if monitor is None or not monitor.is_active:
                return
            outcome = await run_check(
                http,
                url=monitor.url,
                method=monitor.method,
                expected_status=monitor.expected_status,
                timeout=settings.check_timeout_seconds,
            )
            await apply_outcome(session, monitor, outcome, http=http)

    results = await asyncio.gather(*(check_one(i) for i in due_ids), return_exceptions=True)
    for monitor_id, result in zip(due_ids, results, strict=True):
        if isinstance(result, Exception):
            log.exception("Check failed for monitor %s", monitor_id, exc_info=result)
    return len(due_ids)


async def scheduler_loop(sessionmaker: async_sessionmaker, stop: asyncio.Event) -> None:
    settings = get_settings()
    headers = {"User-Agent": "SentinelUptime/1.0 (+https://github.com/Mazensm/sentinel-uptime-api)"}
    async with httpx.AsyncClient(headers=headers) as http:
        log.info("Scheduler started (tick=%ss)", settings.scheduler_tick_seconds)
        while not stop.is_set():
            try:
                await run_due_checks(sessionmaker, http)
            except Exception:
                log.exception("Scheduler tick failed")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=settings.scheduler_tick_seconds)
    log.info("Scheduler stopped")
