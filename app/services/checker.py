"""Performs a single HTTP health check against a monitor's URL."""

import time
from dataclasses import dataclass

import httpx


@dataclass(frozen=True, slots=True)
class CheckOutcome:
    is_up: bool
    status_code: int | None
    response_time_ms: float | None
    error: str | None


async def run_check(
    client: httpx.AsyncClient,
    *,
    url: str,
    method: str,
    expected_status: int,
    timeout: float,
) -> CheckOutcome:
    start = time.perf_counter()
    try:
        response = await client.request(method, url, timeout=timeout, follow_redirects=True)
    except httpx.TimeoutException:
        return CheckOutcome(False, None, None, f"Timed out after {timeout:g}s")
    except httpx.HTTPError as exc:
        return CheckOutcome(False, None, None, f"{type(exc).__name__}: {exc}")

    elapsed_ms = round((time.perf_counter() - start) * 1000, 2)
    is_up = response.status_code == expected_status
    error = None if is_up else f"Expected {expected_status}, got {response.status_code}"
    return CheckOutcome(is_up, response.status_code, elapsed_ms, error)
