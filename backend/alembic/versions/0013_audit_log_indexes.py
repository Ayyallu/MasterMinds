"""audit log viewer indexes: newest-first listing per institution (US-08)

Revision ID: 0013_audit_log_indexes
Revises: 0012_rate_limit_store
Create Date: 2026-12-13

Additive: indexes only. The audit log is listed newest first, per
institution or platform-wide, so both orders need an index on created_at.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0013_audit_log_indexes"
down_revision: Union[str, None] = "0012_rate_limit_store"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        "ix_audit_events_institution_created", "audit_events", ["institution_id", "created_at"]
    )
    op.create_index("ix_audit_events_created_at", "audit_events", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_audit_events_created_at", table_name="audit_events")
    op.drop_index("ix_audit_events_institution_created", table_name="audit_events")
