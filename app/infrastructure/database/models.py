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
        Index("uq_download_source_generation", "chat_id", "message_id",
              "source_generation", unique=True),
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
