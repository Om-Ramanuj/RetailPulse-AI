from __future__ import annotations

import secrets
from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "RetailPulse AI"
    APP_ENV: str = "development"
    DEBUG: bool = False
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    # If unset in development, generate a process-local random key (never hardcode a weak secret).
    SECRET_KEY: str = ""
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480

    DATABASE_URL: str = "sqlite:///./retailpulse.db"

    @property
    def effective_database_url(self) -> str:
        url = self.DATABASE_URL.strip()
        if url.startswith("postgres://"):
            url = "postgresql+psycopg2://" + url[len("postgres://") :]
        elif url.startswith("postgresql://"):
            url = "postgresql+psycopg2://" + url[len("postgresql://") :]
        return url

    UPLOAD_DIR: str = "./storage/uploads"
    BACKUP_DIR: str = "./storage/backups"
    MAX_UPLOAD_SIZE_MB: int = 50

    INITIAL_OWNER_EMAIL: str = "owner@example.com"
    INITIAL_OWNER_PASSWORD: str = ""
    INITIAL_OWNER_NAME: str = "Store Owner"

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def effective_secret_key(self) -> str:
        if self.SECRET_KEY and "CHANGE_ME" not in self.SECRET_KEY:
            return self.SECRET_KEY
        if self.APP_ENV.lower() == "production":
            raise RuntimeError(
                "SECRET_KEY must be set to a strong random value in production."
            )
        # Dev-only fallback persisted in memory for the running process.
        return _DEV_SECRET_KEY

    @property
    def upload_path(self) -> Path:
        p = Path(self.UPLOAD_DIR)
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def backup_path(self) -> Path:
        p = Path(self.BACKUP_DIR)
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def max_upload_bytes(self) -> int:
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024


_DEV_SECRET_KEY = secrets.token_urlsafe(48)


@lru_cache
def get_settings() -> Settings:
    return Settings()
