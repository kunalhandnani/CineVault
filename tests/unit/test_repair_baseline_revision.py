from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from scripts.repair_baseline_revision import BASELINE, repair


def baseline_database(path: Path) -> None:
    with sqlite3.connect(path) as connection:
        connection.execute(
            "CREATE TABLE application_metadata (key VARCHAR(100) NOT NULL PRIMARY KEY, "
            "value VARCHAR(1000) NOT NULL)")
        connection.execute(
            "CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)")
        connection.execute(
            "INSERT INTO application_metadata (key, value) VALUES ('sample', 'preserve')")


def test_repair_backs_up_and_preserves_baseline_data(tmp_path: Path) -> None:
    database = tmp_path / "db.sqlite"
    baseline_database(database)
    backup = repair(database)
    assert backup.exists()
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == (
            BASELINE,)
        assert connection.execute("SELECT value FROM application_metadata").fetchone() == (
            "preserve",)
    with sqlite3.connect(backup) as connection:
        assert connection.execute("SELECT 1 FROM alembic_version").fetchone() is None
        assert connection.execute("SELECT value FROM application_metadata").fetchone() == (
            "preserve",)


def test_repair_rejects_unknown_schema(tmp_path: Path) -> None:
    database = tmp_path / "unknown.sqlite"
    baseline_database(database)
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE unexpected (id INTEGER)")
    with pytest.raises(ValueError, match="no change made"):
        repair(database)
    assert list(tmp_path.glob("*-pre-task3-*.db")) == []
