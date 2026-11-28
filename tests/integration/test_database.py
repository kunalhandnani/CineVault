from __future__ import annotations

from pathlib import Path

from sqlalchemy import text

from app.infrastructure.database.session import initialize_database


def test_sqlite_initialization_enforces_foreign_keys_and_wal(tmp_path: Path) -> None:
    database = initialize_database(f"sqlite:///{tmp_path / 'cinevault.db'}")
    try:
        with database.engine.connect() as connection:
            assert connection.execute(text("PRAGMA foreign_keys")).scalar_one() == 1
            assert connection.execute(text("PRAGMA journal_mode")).scalar_one() == "wal"
            assert connection.execute(text("PRAGMA busy_timeout")).scalar_one() == 5000
    finally:
        database.dispose()
