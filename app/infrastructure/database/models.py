"""Foundation metadata only; product tables arrive with their owning features."""

from __future__ import annotations

from sqlalchemy import String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Shared declarative base for Alembic metadata discovery."""


class ApplicationMetadata(Base):
    """A minimal durable table proving the migration and connection path."""

    __tablename__ = "application_metadata"
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(String(1000), nullable=False)
