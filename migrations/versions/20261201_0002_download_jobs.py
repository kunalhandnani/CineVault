"""Durable downloads and publication journal.

Revision ID: 20261201_0002
Revises: 20261128_0001
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261201_0002"
down_revision: str | None = "20261128_0001"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "download_jobs",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("owner_id", sa.BigInteger(), nullable=False),
        sa.Column("chat_id", sa.BigInteger(), nullable=False),
        sa.Column("message_id", sa.BigInteger(), nullable=False),
        sa.Column("media_id", sa.BigInteger(), nullable=False),
        sa.Column("source_generation", sa.Integer(), nullable=False),
        sa.Column("filename", sa.String(180), nullable=False),
        sa.Column("expected_bytes", sa.BigInteger(), nullable=False),
        sa.Column("mime_hint", sa.String(255)),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("state", sa.String(20), nullable=False),
        sa.Column("control", sa.String(10)),
        sa.Column("bytes_done", sa.BigInteger(), nullable=False),
        sa.Column("speed_bps", sa.Float()),
        sa.Column("eta_seconds", sa.Float()),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("next_eligible_at", sa.DateTime(timezone=True)),
        sa.Column("error_code", sa.String(40)),
        sa.Column("sha256", sa.String(64)),
        sa.Column("worker_id", sa.String(64)),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("expected_bytes > 0 AND bytes_done >= 0 AND attempt >= 0"),
    )
    op.create_index("uq_download_source_generation", "download_jobs",
                    ["chat_id", "message_id", "source_generation"], unique=True)
    op.create_index("ix_download_eligible", "download_jobs", ["state", "next_eligible_at"])
    op.create_table(
        "download_events",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("job_id", sa.String(32), sa.ForeignKey("download_jobs.id"), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("old_state", sa.String(20)),
        sa.Column("new_state", sa.String(20), nullable=False),
        sa.Column("code", sa.String(40)),
    )
    op.create_table(
        "publication_journal",
        sa.Column("job_id", sa.String(32), sa.ForeignKey("download_jobs.id"), primary_key=True),
        sa.Column("target_name", sa.String(220), nullable=False, unique=True),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("expected_bytes", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("error_code", sa.Text()),
    )


def downgrade() -> None:
    op.drop_table("publication_journal")
    op.drop_table("download_events")
    op.drop_index("ix_download_eligible", table_name="download_jobs")
    op.drop_index("uq_download_source_generation", table_name="download_jobs")
    op.drop_table("download_jobs")
