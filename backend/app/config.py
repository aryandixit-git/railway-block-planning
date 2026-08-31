"""
Central configuration loaded from environment / .env (Pydantic Settings).
Every secret and tunable lives here — nothing hardcoded in the code paths.
"""
from functools import lru_cache
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    # Database — the app connects as the least-privilege app_user (DML only).
    DATABASE_URL: str = "postgresql+psycopg2://app_user:change_me_app_pw@localhost:5432/blockplanning"

    # Schema migrations need DDL rights, which app_user deliberately does NOT have
    # (Master Plan §11). Alembic uses this URL instead; blank falls back to
    # DATABASE_URL so a single-role dev setup still works.
    ALEMBIC_DATABASE_URL: str = ""

    @property
    def migration_url(self) -> str:
        """DDL-capable URL for Alembic only. Never used by request handlers."""
        return self.ALEMBIC_DATABASE_URL or self.DATABASE_URL

    # Redis / queue
    REDIS_URL: str = "redis://:change_me_redis_pw@localhost:6379/0"

    # Auth
    JWT_SECRET_KEY: str = "dev-only-insecure-change-me"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # App
    APP_ENV: str = "development"
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000"
    SOLVER_MAX_SECONDS: int = 30

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
