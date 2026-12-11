"""End-to-end tests for the scheduler: due-monitor selection, the UP/DOWN state machine,
incidents and webhook alerts. All outbound HTTP is mocked with respx."""

import json
from datetime import UTC, datetime, timedelta

import httpx
import respx
from sqlalchemy import select

from app.models import Incident, Monitor, MonitorStatus, User
from app.services.scheduler import run_due_checks

TARGET = "https://shop.example.com/"
HOOK = "https://hooks.example.com/alert"


async def make_monitor(sessionmaker, **overrides) -> int:
    async with sessionmaker() as s:
        user = User(email="u@example.com", password_hash="x")
        s.add(user)
        await s.flush()
        m = Monitor(owner_id=user.id, name="Shop", url=TARGET, webhook_url=HOOK, **overrides)
        s.add(m)
        await s.commit()
        return m.id


async def tick(sessionmaker, now):
    async with httpx.AsyncClient() as http:
        return await run_due_checks(sessionmaker, http, now=now)


@respx.mock
async def test_goes_down_after_threshold_then_recovers(sessionmaker):
    target = respx.get(TARGET)
    hook = respx.post(HOOK).mock(return_value=httpx.Response(204))
    monitor_id = await make_monitor(sessionmaker)
    t = datetime.now(UTC)

    # First failure: still not DOWN (threshold is 2), no alert.
    target.mock(return_value=httpx.Response(503))
    assert await tick(sessionmaker, t) == 1
    assert hook.call_count == 0

    # Second failure: DOWN + incident + webhook.
    t += timedelta(seconds=61)
    await tick(sessionmaker, t)
    async with sessionmaker() as s:
        m = await s.get(Monitor, monitor_id)
        assert m.status == MonitorStatus.DOWN
        incidents = (await s.scalars(select(Incident))).all()
        assert len(incidents) == 1 and incidents[0].resolved_at is None
    assert hook.call_count == 1
    assert json.loads(hook.calls[0].request.content)["event"] == "monitor.down"

    # Recovery: UP, incident resolved, "recovered" webhook.
    target.mock(return_value=httpx.Response(200))
    t += timedelta(seconds=61)
    await tick(sessionmaker, t)
    async with sessionmaker() as s:
        m = await s.get(Monitor, monitor_id)
        assert m.status == MonitorStatus.UP
        assert m.consecutive_failures == 0
        incident = (await s.scalars(select(Incident))).one()
        assert incident.resolved_at is not None
    assert hook.call_count == 2
    assert json.loads(hook.calls[1].request.content)["event"] == "monitor.recovered"


@respx.mock
async def test_only_due_and_active_monitors_are_checked(sessionmaker):
    respx.get(TARGET).mock(return_value=httpx.Response(200))
    future = datetime.now(UTC) + timedelta(hours=1)
    await make_monitor(sessionmaker, next_check_at=future)
    assert await tick(sessionmaker, datetime.now(UTC)) == 0


@respx.mock
async def test_timeouts_count_as_failures(sessionmaker):
    respx.get(TARGET).mock(side_effect=httpx.ConnectTimeout("boom"))
    respx.post(HOOK).mock(return_value=httpx.Response(204))
    monitor_id = await make_monitor(sessionmaker)
    await tick(sessionmaker, datetime.now(UTC))
    async with sessionmaker() as s:
        m = await s.get(Monitor, monitor_id)
        assert m.consecutive_failures == 1


@respx.mock
async def test_webhook_failure_does_not_break_checks(sessionmaker):
    respx.get(TARGET).mock(return_value=httpx.Response(500))
    respx.post(HOOK).mock(side_effect=httpx.ConnectError("hook down"))
    monitor_id = await make_monitor(sessionmaker)
    t = datetime.now(UTC)
    await tick(sessionmaker, t)
    await tick(sessionmaker, t + timedelta(seconds=61))
    async with sessionmaker() as s:
        assert (await s.get(Monitor, monitor_id)).status == MonitorStatus.DOWN
