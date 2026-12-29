"""US-106 (2026-12-29): practice tests.

A logical question may be marked "Allowed in practice"; practice tests draw
their pool only from approved questions with this flag. The flag sits on the
question, not on a version, so setting it never creates a new version.

Revision ID: 0046_practice_tests
Revises: 0046_descriptive_questions
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0046_practice_tests"
down_revision = "0046_descriptive_questions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "questions",
        sa.Column("allowed_in_practice", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("questions", "allowed_in_practice")
