"""Retain previous delivery outcomes and schedule only newly authorized retries."""

import sqlalchemy as sa
from alembic import op

revision = "e7a82d4f3702"
down_revision = "d3f281a782ad"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "release_alerts", sa.Column("attempts", sa.Integer(), nullable=False, server_default="0")
    )
    op.add_column("release_alerts", sa.Column("retry_at_ns", sa.BigInteger()))
    # The previous dispatcher could claim an alert at most once.
    op.execute(
        "UPDATE release_alerts SET attempts = 1 "
        "WHERE delivery IN ('sending', 'sent', 'paused', 'unknown')"
    )


def downgrade():
    # Older workers have no due-time guard. Do not make pending retries immediately eligible.
    op.execute(
        "UPDATE release_alerts SET delivery = 'paused' WHERE delivery IN ('retry','stopped')"
    )
    op.drop_column("release_alerts", "retry_at_ns")
    op.drop_column("release_alerts", "attempts")
