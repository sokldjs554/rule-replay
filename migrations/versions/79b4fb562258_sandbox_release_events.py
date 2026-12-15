"""Append-only history for isolated sandbox release decisions."""

import sqlalchemy as sa
from alembic import op

revision = "79b4fb562258"
down_revision = "52831372862f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "release_events",
        sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id"), primary_key=True),
        sa.Column("release_id", sa.String(40), primary_key=True),
        sa.Column("revision", sa.Integer, primary_key=True),
        sa.Column("body", sa.JSON(), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("release_events")
