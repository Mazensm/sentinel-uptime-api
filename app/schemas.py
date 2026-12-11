from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, HttpUrl

from app.models import MonitorStatus


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: EmailStr
    created_at: datetime


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class MonitorBase(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    url: HttpUrl
    method: Literal["GET", "HEAD", "POST"] = "GET"
    expected_status: int = Field(default=200, ge=100, le=599)
    interval_seconds: int = Field(default=60, ge=30, le=86_400)
    webhook_url: HttpUrl | None = None


class MonitorCreate(MonitorBase):
    pass


class MonitorUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    url: HttpUrl | None = None
    method: Literal["GET", "HEAD", "POST"] | None = None
    expected_status: int | None = Field(default=None, ge=100, le=599)
    interval_seconds: int | None = Field(default=None, ge=30, le=86_400)
    webhook_url: HttpUrl | None = None
    is_active: bool | None = None


class MonitorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    url: str
    method: str
    expected_status: int
    interval_seconds: int
    webhook_url: str | None
    is_active: bool
    status: MonitorStatus
    consecutive_failures: int
    last_checked_at: datetime | None
    next_check_at: datetime
    created_at: datetime


class CheckOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    checked_at: datetime
    is_up: bool
    status_code: int | None
    response_time_ms: float | None
    error: str | None


class IncidentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    started_at: datetime
    resolved_at: datetime | None
    cause: str | None
    duration_seconds: float | None = None


class UptimeStats(BaseModel):
    monitor_id: int
    window_hours: int
    total_checks: int
    successful_checks: int
    uptime_percent: float | None
    avg_response_ms: float | None
    p95_response_ms: float | None


class Page[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int
