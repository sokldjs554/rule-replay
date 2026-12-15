"""Pin review inputs and enforce one vote per case and seat."""

import sqlalchemy as sa
from alembic import op

revision = "08aa166dcd03"
down_revision = "79b4fb562258"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "review_rounds",
        sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id"), primary_key=True),
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("body", sa.JSON(), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
    )
    op.create_table(
        "review_votes",
        sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id"), primary_key=True),
        sa.Column("round_id", sa.String(40), primary_key=True),
        sa.Column("case_id", sa.String(40), primary_key=True),
        sa.Column("seat", sa.String(40), primary_key=True),
        sa.Column("body", sa.JSON(), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id", "round_id"], ["review_rounds.project_id", "review_rounds.id"]
        ),
    )


def downgrade() -> None:
    op.drop_table("review_votes")
    op.drop_table("review_rounds")
