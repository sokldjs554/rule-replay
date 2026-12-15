"""Project-scoped immutable manifests, jobs and optimistic alias history."""

import sqlalchemy as sa
from alembic import op

revision = "b02a609fe765"
down_revision = "08aa166dcd03"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "registry_objects",
        sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id"), primary_key=True),
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("body", sa.JSON(), nullable=False),
        sa.Column("checksum", sa.String(64), nullable=False),
        sa.Column("created_ns", sa.BigInteger, nullable=False),
    )
    op.create_table(
        "registry_events",
        sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id"), primary_key=True),
        sa.Column("stream", sa.String(80), primary_key=True),
        sa.Column("revision", sa.Integer, primary_key=True),
        sa.Column("object_id", sa.String(64), nullable=False),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("created_ns", sa.BigInteger, nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id", "object_id"], ["registry_objects.project_id", "registry_objects.id"]
        ),
    )


def downgrade():
    op.drop_table("registry_events")
    op.drop_table("registry_objects")
