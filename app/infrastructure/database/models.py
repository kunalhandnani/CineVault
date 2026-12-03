"""Foundation metadata only; product tables arrive with their owning features."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Shared declarative base for Alembic metadata discovery."""


class ApplicationMetadata(Base):
    """A minimal durable table proving the migration and connection path."""

    __tablename__ = "application_metadata"
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(String(1000), nullable=False)


class DownloadJob(Base):
    __tablename__ = "download_jobs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    owner_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    chat_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    message_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    media_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    source_generation: Mapped[int] = mapped_column(default=0, nullable=False)
    filename: Mapped[str] = mapped_column(String(180), nullable=False)
    expected_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    mime_hint: Mapped[str | None] = mapped_column(String(255))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    state: Mapped[str] = mapped_column(String(20), nullable=False)
    control: Mapped[str | None] = mapped_column(String(10))
    bytes_done: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    speed_bps: Mapped[float | None]
    eta_seconds: Mapped[float | None]
    attempt: Mapped[int] = mapped_column(default=0, nullable=False)
    next_eligible_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(String(40))
    sha256: Mapped[str | None] = mapped_column(String(64))
    worker_id: Mapped[str | None] = mapped_column(String(64))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        CheckConstraint("expected_bytes > 0 AND bytes_done >= 0 AND attempt >= 0"),
        Index(
            "uq_download_source_generation",
            "chat_id",
            "message_id",
            "source_generation",
            unique=True,
        ),
        Index("ix_download_eligible", "state", "next_eligible_at"),
    )


class DownloadEvent(Base):
    __tablename__ = "download_events"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("download_jobs.id"), nullable=False)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    old_state: Mapped[str | None] = mapped_column(String(20))
    new_state: Mapped[str] = mapped_column(String(20), nullable=False)
    code: Mapped[str | None] = mapped_column(String(40))


class PublicationJournal(Base):
    __tablename__ = "publication_journal"
    job_id: Mapped[str] = mapped_column(ForeignKey("download_jobs.id"), primary_key=True)
    target_name: Mapped[str] = mapped_column(String(220), nullable=False, unique=True)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    expected_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(Text)


class Movie(Base):
    __tablename__ = "movies"
    id: Mapped[int] = mapped_column(primary_key=True)
    tmdb_id: Mapped[int | None] = mapped_column(unique=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    year: Mapped[int | None]
    genres: Mapped[str | None] = mapped_column(Text)
    overview: Mapped[str | None] = mapped_column(Text)
    poster: Mapped[str | None] = mapped_column(String(500))
    rating: Mapped[float | None]
    metadata_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (Index("ix_movies_title_year", "title", "year"),)


class LibraryRoot(Base):
    __tablename__ = "library_roots"
    id: Mapped[int] = mapped_column(primary_key=True)
    path: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_path: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    enabled: Mapped[bool] = mapped_column(default=True, nullable=False)
    last_successful_scan: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ScanRun(Base):
    __tablename__ = "scan_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    root_id: Mapped[int] = mapped_column(ForeignKey("library_roots.id"), nullable=False)
    state: Mapped[str] = mapped_column(String(20), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(String(50))
    __table_args__ = (
        CheckConstraint("state IN ('running', 'completed', 'unavailable', 'failed')"),
    )


class MovieFile(Base):
    __tablename__ = "movie_files"
    id: Mapped[int] = mapped_column(primary_key=True)
    movie_id: Mapped[int | None] = mapped_column(ForeignKey("movies.id"))
    root_id: Mapped[int] = mapped_column(ForeignKey("library_roots.id"), nullable=False)
    download_id: Mapped[str | None] = mapped_column(ForeignKey("download_jobs.id"), unique=True)
    path: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_path: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    original_filename: Mapped[str] = mapped_column(Text, nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    mtime_ns: Mapped[int | None] = mapped_column(BigInteger)
    sha256: Mapped[str | None] = mapped_column(String(64))
    width: Mapped[int | None]
    height: Mapped[int | None]
    duration: Mapped[float | None]
    video_codec: Mapped[str | None] = mapped_column(String(100))
    availability: Mapped[str] = mapped_column(String(20), nullable=False)
    last_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    hint_title: Mapped[str | None] = mapped_column(Text)
    hint_year: Mapped[int | None]
    hint_edition: Mapped[str | None] = mapped_column(Text)
    hint_quality: Mapped[str | None] = mapped_column(Text)
    match_state: Mapped[str] = mapped_column(String(20), nullable=False, default="unmatched")
    manual_override: Mapped[bool] = mapped_column(default=False, nullable=False)
    probe_error: Mapped[str | None] = mapped_column(String(50))
    __table_args__ = (
        CheckConstraint("size_bytes >= 0"),
        CheckConstraint("availability IN ('present', 'missing', 'unavailable')"),
        CheckConstraint("match_state IN ('unmatched', 'review', 'matched')"),
        Index("ix_movie_files_movie_id", "movie_id"),
        Index("ix_movie_files_availability", "availability"),
    )


class MediaStream(Base):
    __tablename__ = "media_streams"
    id: Mapped[int] = mapped_column(primary_key=True)
    file_id: Mapped[int] = mapped_column(
        ForeignKey("movie_files.id", ondelete="CASCADE"), nullable=False
    )
    stream_index: Mapped[int] = mapped_column(nullable=False)
    type: Mapped[str] = mapped_column(String(20), nullable=False)
    codec: Mapped[str | None] = mapped_column(String(100))
    language: Mapped[str | None] = mapped_column(String(40))
    __table_args__ = (Index("uq_media_stream_file_index", "file_id", "stream_index", unique=True),)


class WatchState(Base):
    __tablename__ = "watch_state"
    movie_id: Mapped[int] = mapped_column(ForeignKey("movies.id"), primary_key=True)
    watched: Mapped[bool] = mapped_column(default=False, nullable=False)
    favourite: Mapped[bool] = mapped_column(default=False, nullable=False)
    watchlist: Mapped[bool] = mapped_column(default=False, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
