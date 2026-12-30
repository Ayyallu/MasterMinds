"""US-119 and US-120 (2026-12-30): AI question requests wait in a queue
(ADR-0008).

Jobs that an old server is still working on while this is released have no
worker; they finish there, or `release_stale_reservations` fails them after an
hour as before.

Revision ID: 0049_generation_queue
Revises: 0048_exam_question_choice
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0049_generation_queue"
down_revision = "0048_exam_question_choice"
branch_labels = None
depends_on = None

COLUMNS = (
    sa.Column("request", sa.JSON(), nullable=True),
    sa.Column("done_count", sa.Integer(), nullable=False, server_default="0"),
    sa.Column("restarts", sa.Integer(), nullable=False, server_default="0"),
    sa.Column("worker", sa.String(32), nullable=True),
    sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("cancel_requested", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    sa.Column("seen_at", sa.DateTime(timezone=True), nullable=True),
)


def upgrade() -> None:
    for column in COLUMNS:
        op.add_column("generation_jobs", column.copy())
    # Finished before anybody could be told: not news.
    op.execute(
        "UPDATE generation_jobs SET seen_at = COALESCE(finished_at, created_at) "
        "WHERE status IN ('completed', 'failed')"
    )


def downgrade() -> None:
    # The older code has no queue: it fails these after an hour and gives the
    # budget back.
    op.execute("UPDATE generation_jobs SET status = 'running' WHERE status = 'pending'")
    op.execute("UPDATE generation_jobs SET status = 'failed' WHERE status = 'cancelled'")
    for column in reversed(COLUMNS):
        op.drop_column("generation_jobs", column.name)
