"""Remember that a project requires authentication without storing its keys."""

import sqlalchemy as sa
from alembic import op

revision = "a6c03481d3a2"
down_revision = "150d807ef235"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "projects",
        sa.Column("require_auth", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade():
    op.drop_column("projects", "require_auth")
