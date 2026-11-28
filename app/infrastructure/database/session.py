"""SQLite engine and session lifecycle with local-disk safety pragmas."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import Engine, event, text
from sqlalchemy.engine import create_engine
from sqlalchemy.orm import Session, sessionmaker


@dataclass(frozen=True)
class Database:
    engine: Engine
    session_factory: sessionmaker[Session]

    def dispose(self) -> None:
        self.engine.dispose()


def _ensure_sqlite_parent(database_url: str) -> None:
    path = database_url.removeprefix("sqlite:///")
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)


def initialize_database(database_url: str) -> Database:
    """Create a local SQLite engine with foreign keys, WAL, and bounded lock waits.

    WAL improves concurrent local access. SQLite database files on network shares are not
    supported because their filesystem locking guarantees can differ.
    """
    if not database_url.startswith("sqlite:///"):
        raise ValueError("Only SQLite URLs are supported")
    _ensure_sqlite_parent(database_url)
    engine = create_engine(database_url, future=True, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def configure_sqlite(dbapi_connection: object, _connection_record: object) -> None:
        cursor = dbapi_connection.cursor()  # type: ignore[union-attr]
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()

    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return Database(engine=engine, session_factory=sessionmaker(engine, expire_on_commit=False))
