import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI

from app.config import get_settings
from app.db import SessionLocal, init_db
from app.routers import auth, monitors
from app.services.scheduler import scheduler_loop

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    await init_db()

    stop = asyncio.Event()
    task = None
    if settings.scheduler_enabled:
        task = asyncio.create_task(scheduler_loop(SessionLocal, stop))
    yield
    stop.set()
    if task:
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(
    title="Sentinel Uptime API",
    version="1.0.0",
    description=(
        "Monitor HTTP endpoints on a schedule, track uptime and latency, "
        "and get webhook alerts when something goes down."
    ),
    lifespan=lifespan,
)
app.include_router(auth.router)
app.include_router(monitors.router)


@app.get("/health", tags=["meta"])
async def health() -> dict[str, str]:
    return {"status": "ok"}
