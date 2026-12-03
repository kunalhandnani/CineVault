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
        assert {
            "application_metadata",
            "download_jobs",
            "download_events",
            "publication_journal",
        } <= set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def test_inventory_migration_has_constraints(tmp_path: Path) -> None:
    database_url = f"sqlite:///{tmp_path / 'inventory.db'}"
    config = Config("alembic.ini")
    config.attributes["database_url"] = database_url
    command.upgrade(config, "head")
    engine = create_engine(database_url)
    try:
        inspector = inspect(engine)
        assert {
            "movies",
            "movie_files",
            "media_streams",
            "watch_state",
            "library_roots",
            "scan_runs",
        } <= set(inspector.get_table_names())
        assert {
            tuple(item["column_names"]) for item in inspector.get_unique_constraints("movie_files")
        } >= {("normalized_path",), ("download_id",)}
        assert ("tmdb_id",) in {
            tuple(item["column_names"]) for item in inspector.get_unique_constraints("movies")
        }
        assert {item["name"] for item in inspector.get_indexes("movie_files")} >= {
            "ix_movie_files_movie_id",
            "ix_movie_files_availability",
        }
        command.downgrade(config, "20261201_0002")
        assert "movie_files" not in inspect(engine).get_table_names()
    finally:
        engine.dispose()
