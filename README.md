# Sentinel Uptime API

[![CI](https://github.com/Mazensm/sentinel-uptime-api/actions/workflows/ci.yml/badge.svg)](https://github.com/Mazensm/sentinel-uptime-api/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12+-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-async-009688)
![License](https://img.shields.io/badge/license-MIT-green)

A self-hostable uptime monitoring service, kind of a mini UptimeRobot / Better Stack. You register endpoints, Sentinel checks them on a schedule, tracks uptime and latency, opens incidents when something goes down, and fires a webhook (Slack and Discord compatible) when it goes down and when it recovers.

## Features

* **JWT auth** with bcrypt password hashing and per-user data isolation (other users' monitors return 404, so IDs can't be probed)
* **Async scheduler** that runs inside the API process, picks up monitors that are due, and checks them concurrently with a bounded semaphore
* **Status state machine** (`pending → up → down → up`) with a configurable failure threshold so one flaky request doesn't page you
* **Incidents** that open on the transition to DOWN and resolve on recovery, with duration
* **Webhook alerts** on transitions only (no alert spam), and a failed webhook never crashes the scheduler
* **Analytics**: uptime %, average and p95 latency over any window up to 90 days
* **"Check now"** endpoint, pagination, filtering, pause and resume
* **OpenAPI docs** generated automatically at `/docs`
* **Docker + Postgres** via Compose, **GitHub Actions** CI with lint (ruff) and 18 tests

## Architecture

```
                ┌──────────────────────── FastAPI process ───────────────────────┐
  client ──JWT──▶  routers (auth, monitors)  ──▶  SQLAlchemy 2.0 (async) ──▶ Postgres
                │                                        ▲                       │
                │  scheduler loop (every N s)            │                       │
                │    └─ select due monitors ─▶ httpx checks (concurrent)         │
                │         └─ runner: record check, update state, incidents ─────┘│
                │              └─ on transition ─▶ webhook (Slack/Discord/any)   │
                └────────────────────────────────────────────────────────────────┘
```

```
app/
├── main.py            # app factory + lifespan (starts/stops the scheduler)
├── config.py          # typed settings from env (pydantic-settings)
├── db.py / models.py  # async engine, ORM models: User, Monitor, CheckResult, Incident
├── schemas.py         # request/response models, generic Page[T]
├── security.py        # bcrypt + JWT
├── deps.py            # auth + ownership dependencies
├── routers/           # /auth, /monitors
└── services/
    ├── checker.py     # one HTTP check -> CheckOutcome
    ├── runner.py      # state machine, incidents, webhooks
    ├── scheduler.py   # background loop
    └── stats.py       # pure functions: uptime %, mean, p95
```

## Quick start

### With Docker (recommended)

```bash
git clone https://github.com/Mazensm/sentinel-uptime-api.git
cd sentinel-uptime-api
docker compose up --build
```

Open http://localhost:8000/docs for the interactive API docs.

### Locally

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
uvicorn app.main:app --reload   # uses SQLite by default
```

## Using the API

```bash
# 1. Create an account and get a token
curl -X POST localhost:8000/auth/register -H "Content-Type: application/json" \
  -d '{"email":"me@example.com","password":"supersecret123"}'

TOKEN=$(curl -s -X POST localhost:8000/auth/token \
  -d "username=me@example.com&password=supersecret123" | jq -r .access_token)

# 2. Add a monitor with a Slack or Discord webhook
curl -X POST localhost:8000/monitors -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"name":"My site","url":"https://example.com","interval_seconds":60,
       "webhook_url":"https://hooks.slack.com/services/..."}'

# 3. See how it's doing
curl localhost:8000/monitors/1/stats?window_hours=24 -H "Authorization: Bearer $TOKEN"
```

| Method | Endpoint | Description |
| --- | --- | --- |
| POST | `/auth/register` | Create an account |
| POST | `/auth/token` | Log in (OAuth2 password flow), returns a JWT |
| GET | `/auth/me` | Current user |
| GET / POST | `/monitors` | List (paginated, filter by `status`) / create |
| GET / PATCH / DELETE | `/monitors/{id}` | Read / update (incl. pause) / delete |
| POST | `/monitors/{id}/check` | Run a check right now |
| GET | `/monitors/{id}/checks` | Check history (paginated) |
| GET | `/monitors/{id}/incidents` | Downtime incidents with duration |
| GET | `/monitors/{id}/stats` | Uptime %, avg and p95 latency |

## Configuration

| Variable | Default | Description |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite+aiosqlite:///./sentinel.db` | Any async SQLAlchemy URL |
| `JWT_SECRET` | dev value | **Set this in production** (32+ chars) |
| `JWT_EXPIRE_MINUTES` | `60` | Token lifetime |
| `SCHEDULER_ENABLED` | `true` | Turn off to run API-only replicas |
| `SCHEDULER_TICK_SECONDS` | `5` | How often to look for due monitors |
| `FAILURE_THRESHOLD` | `2` | Consecutive failures before DOWN |

## Testing

```bash
pytest -q        # 18 tests: auth, CRUD, authorization, scheduler state machine, stats
ruff check .     # lint
```

The scheduler tests mock all outbound HTTP with [respx](https://lundberg.github.io/respx/) and walk a monitor through fail → fail → DOWN (incident + alert) → recover (incident resolved + alert).

## Design decisions

* **Scheduler in process.** Simple to run and enough for thousands of monitors. If this needed to scale horizontally I'd move checks to a queue (Redis + arq/Celery) and use `SELECT ... FOR UPDATE SKIP LOCKED` so multiple workers never grab the same monitor.
* **Alert on transitions, not on every failure.** Same idea as real on-call tools: one page when it breaks, one when it's fixed.
* **Pure stats functions.** Uptime and percentile math live in `services/stats.py` with no DB dependency so they're trivial to unit test.

## Roadmap

* Alembic migrations
* Public status page per user
* Data retention job to roll up old check results
* Keyword / JSON body assertions

## License

MIT
