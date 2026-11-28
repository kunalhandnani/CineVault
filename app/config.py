"""Application settings loaded from environment variables or a local .env file."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Validated runtime configuration; secret values are never logged."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = Field(default="development", min_length=1)
    app_host: str = "127.0.0.1"
    app_port: int = Field(default=8000, ge=1, le=65535)
    database_url: str = "sqlite:///./data/cinevault.db"
    telegram_enabled: bool = False
    telegram_api_id: int | None = Field(default=None, gt=0)
    telegram_api_hash: str | None = None
    telegram_bot_token: str | None = None
    telegram_owner_id: int | None = Field(default=None, gt=0)
    tmdb_enabled: bool = False
    tmdb_api_token: str | None = None
    media_root: Path = Path("./media/Movies")
    staging_root: Path = Path("./data/staging")
    max_active_downloads: int = Field(default=1, ge=1, le=16)
    chunk_workers: int = Field(default=1, ge=1, le=16)
    min_free_bytes: int = Field(default=5 * 1024**3, ge=0)
    max_retry_attempts: int = Field(default=3, ge=0, le=20)
    ffprobe_path: str = "ffprobe"
    vlc_path: Path | None = None

    @field_validator(
        "telegram_api_id",
        "telegram_api_hash",
        "telegram_bot_token",
        "telegram_owner_id",
        "tmdb_api_token",
        "vlc_path",
        mode="before",
    )
    @classmethod
    def empty_optional_values_are_none(cls, value: object) -> object:
        """Permit placeholder blanks in .env.example without treating them as credentials."""
        return None if isinstance(value, str) and not value.strip() else value

    @model_validator(mode="after")
    def validate_enabled_integrations(self) -> Settings:
        if not self.database_url.startswith("sqlite:///"):
            raise ValueError("DATABASE_URL must be a local SQLite URL during the foundation phase")
        if self.telegram_enabled:
            telegram_settings = {
                "TELEGRAM_API_ID": self.telegram_api_id,
                "TELEGRAM_API_HASH": self.telegram_api_hash,
                "TELEGRAM_BOT_TOKEN": self.telegram_bot_token,
                "TELEGRAM_OWNER_ID": self.telegram_owner_id,
            }
            missing = [name for name, value in telegram_settings.items() if not value]
            if missing:
                raise ValueError(
                    "Telegram is enabled but required settings are missing: " + ", ".join(missing)
                )
        if self.tmdb_enabled and not self.tmdb_api_token:
            raise ValueError("TMDB is enabled but TMDB_API_TOKEN is missing")
        return self

    @property
    def database_file(self) -> Path | None:
        path = self.database_url.removeprefix("sqlite:///")
        return None if path == ":memory:" else Path(path)


@lru_cache
def get_settings() -> Settings:
    return Settings()
