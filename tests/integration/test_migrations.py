from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


def test_migration_creates_download_tables(tmp_path: Path) -> None:
    database_url = f"sqlite:///{tmp_path / 'migrated.db'}"
    config = Config("alembic.ini")
    config.attributes["database_url"] = database_url
    command.upgrade(config, "head")

    engine = create_engine(database_url)
    try:
        assert {"application_metadata", "download_jobs", "download_events",
                "publication_journal"} <= set(inspect(engine).get_table_names())
    finally:
        engine.dispose()
