"""AI idempotency keys are unique per requesting user, not platform-wide.

Revision ID: 0028_idempotency_per_user
Revises: 0027_stored_files
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0028_idempotency_per_user"
down_revision = "0027_stored_files"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("uq_generation_idempotency", "generation_jobs", type_="unique")
    op.drop_index("ix_generation_jobs_idem", table_name="generation_jobs")
    op.create_unique_constraint(
        "uq_generation_idempotency_user",
        "generation_jobs",
        ["requested_by_user_id", "idempotency_key"],
    )


def downgrade() -> None:
    conn = op.get_bind()
    dupes = conn.execute(sa.text(
        "select count(*) from (select idempotency_key from generation_jobs "
        "where idempotency_key is not null group by idempotency_key having count(*) > 1) d"
    )).scalar() or 0
    if dupes:
        raise RuntimeError(
            f"{dupes} idempotency key(s) are now used by more than one user; "
            "clear them before downgrading."
        )
    op.drop_constraint("uq_generation_idempotency_user", "generation_jobs", type_="unique")
    op.create_index("ix_generation_jobs_idem", "generation_jobs", ["idempotency_key"])
    op.create_unique_constraint("uq_generation_idempotency", "generation_jobs", ["idempotency_key"])
