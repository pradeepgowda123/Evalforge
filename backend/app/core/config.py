"""Application configuration loaded exclusively from environment variables."""

from __future__ import annotations

from functools import lru_cache
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "EvalForge Backend"
    app_env: str = "development"
    log_level: str = "INFO"

    # Database & Celery
    database_url: str = "postgresql+asyncpg://evalforge:evalforge@localhost:5432/evalforge"
    redis_url: str = "redis://localhost:6379/0"
    celery_task_always_eager: bool = False

    # Security (set strong values in production env; no hardcoded real secrets)
    jwt_secret_key: str = Field(default="dev-only-change-me-jwt-secret-key-min-32-bytes")
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60
    encryption_key: str = Field(default="")

    # CORS
    cors_origins: str = "http://localhost:3000,http://localhost:5173,http://127.0.0.1:3000,http://127.0.0.1:5173"

    # Upload limits
    max_upload_bytes: int = 10 * 1024 * 1024  # 10 MB
    max_dataset_rows: int = 5000

    # Budget guard defaults (Learning 4: essential for slow CPU judges & API cost)
    budget_max_cases: int = 20
    budget_max_estimated_judge_seconds: float = 1800.0  # 30 minutes
    budget_max_estimated_cost_usd: float = 2.0
    demo_max_cases: int = 5

    # Default judge host (Ollama)
    ollama_host: str = "http://localhost:11434"

    # Seed settings
    seed_demo_email: str = "demo@evalforge.local"
    seed_demo_password: str = "demo-password-change-me"
    seed_demo_org_name: str = "EvalForge Demo Org"

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
