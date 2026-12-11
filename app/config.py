from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Sentinel Uptime API"
    database_url: str = "sqlite+aiosqlite:///./sentinel.db"

    jwt_secret: str = "dev-secret-change-me"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60

    scheduler_enabled: bool = True
    scheduler_tick_seconds: float = 5.0
    check_timeout_seconds: float = 10.0
    max_concurrent_checks: int = 20

    # How many consecutive failures before a monitor is considered DOWN and alerts fire.
    failure_threshold: int = 2


@lru_cache
def get_settings() -> Settings:
    return Settings()
