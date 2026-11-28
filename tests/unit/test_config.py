from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.config import Settings


def test_optional_integrations_are_disabled_by_default() -> None:
    settings = Settings()
    assert settings.telegram_enabled is False
    assert settings.tmdb_enabled is False


def test_blank_optional_placeholder_values_are_accepted_when_disabled() -> None:
    settings = Settings(telegram_api_id="", telegram_owner_id="", vlc_path="")
    assert settings.telegram_api_id is None
    assert settings.telegram_owner_id is None
    assert settings.vlc_path is None


def test_telegram_requires_credentials_when_enabled() -> None:
    with pytest.raises(ValidationError, match="Telegram is enabled"):
        Settings(telegram_enabled=True)


def test_tmdb_requires_token_when_enabled() -> None:
    with pytest.raises(ValidationError, match="TMDB is enabled"):
        Settings(tmdb_enabled=True)


def test_rejects_non_sqlite_database_url() -> None:
    with pytest.raises(ValidationError, match="SQLite"):
        Settings(database_url="postgresql://localhost/cinevault")
