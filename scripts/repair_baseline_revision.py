"""Repair only the known baseline-table/empty-revision Alembic mismatch.

Run from the project environment after stopping the bot. This tool never
deletes a database or overwrites a backup. Upgrade to head separately.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

BASELINE = "20261128_0001"
TABLES = {"application_metadata", "alembic_version"}
METADATA_COLUMNS = [
    ("key", "VARCHAR(100)", 1, 1),
    ("value", "VARCHAR(1000)", 1, 0),
]


def verify_baseline(connection: sqlite3.Connection) -> None:
    tables = {row[0] for row in connection.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
    if tables != TABLES:
        raise ValueError("Database is not the known baseline-only layout; no change made")
    columns = [(row[1], row[2].upper(), row[3], row[5]) for row in
               connection.execute("PRAGMA table_info(application_metadata)")]
    if columns != METADATA_COLUMNS:
        raise ValueError("Baseline table layout differs; no change made")
    version_columns = [row[1] for row in connection.execute("PRAGMA table_info(alembic_version)")]
    if version_columns != ["version_num"]:
        raise ValueError("Revision table layout differs; no change made")
    if connection.execute("SELECT 1 FROM alembic_version LIMIT 1").fetchone():
        raise ValueError("Revision table is not empty; no change made")


def repair(database_file: Path) -> Path:
    if database_file.is_symlink():
        raise ValueError("Expected a regular SQLite database file")
    database_file = database_file.resolve(strict=True)
    if not database_file.is_file():
        raise ValueError("Expected a regular SQLite database file")
    with closing(sqlite3.connect(database_file, timeout=5)) as source:
        verify_baseline(source)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        backup = database_file.with_name(
            f"{database_file.stem}-pre-task3-{stamp}-{uuid4().hex[:8]}.db")
        with closing(sqlite3.connect(backup)) as destination:
            source.backup(destination)
            verify_baseline(destination)
        try:
            source.execute("BEGIN IMMEDIATE")
            verify_baseline(source)
            source.execute("INSERT INTO alembic_version (version_num) VALUES (?)", (BASELINE,))
            source.commit()
        except BaseException:
            source.rollback()
            raise
    return backup


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    backup_file = repair(root / "data" / "cinevault.db")
    print("Baseline revision repaired; a unique SQLite backup was saved in data/.")
    print(f"Backup filename: {backup_file.name}")
    print("Next: run .\\.venv\\Scripts\\alembic.exe upgrade head")
