"""Project-scoped release alerts. Historical events are never dispatched."""

import sqlalchemy as sa
from alembic import op

revision = "d3f281a782ad"
down_revision = "a6c03481d3a2"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "release_alerts",
        sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id"), primary_key=True),
        sa.Column("release_id", sa.String(40), primary_key=True),
        sa.Column("revision", sa.Integer(), primary_key=True),
        sa.Column("created_ns", sa.BigInteger(), nullable=False),
        sa.Column("at", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("delivery", sa.String(40), nullable=False),
        sa.Column("claimed_at", sa.BigInteger()),
        sa.Column("http_status", sa.Integer()),
        sa.ForeignKeyConstraint(
            ["project_id", "release_id", "revision"],
            ["release_events.project_id", "release_events.release_id", "release_events.revision"],
        ),
    )
    op.create_index("ix_alert_recent", "release_alerts", ["project_id", "created_ns"])
    op.create_index(
        "ix_alert_dispatch", "release_alerts", ["project_id", "delivery", "created_ns"]
    )


def downgrade():
    op.drop_table("release_alerts")
