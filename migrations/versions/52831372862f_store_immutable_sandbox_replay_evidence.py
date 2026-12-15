"""store immutable sandbox replay evidence

Revision ID: 52831372862f
Revises: 48fd98c6cf69
Create Date: 2026-12-15 13:51:44.741757

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "52831372862f"
down_revision: str | Sequence[str] | None = "48fd98c6cf69"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "state_replays",
        sa.Column("project_id", sa.String(length=40), nullable=False),
        sa.Column("digest", sa.String(length=64), nullable=False),
        sa.Column("dataset_id", sa.String(length=40), nullable=False),
        sa.Column("case_id", sa.String(length=40), nullable=False),
        sa.Column("evidence", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id", "dataset_id", "case_id"],
            ["cases.project_id", "cases.dataset_id", "cases.id"],
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
        ),
        sa.PrimaryKeyConstraint("project_id", "digest"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("state_replays")
