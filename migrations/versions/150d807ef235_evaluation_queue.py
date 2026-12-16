"""Durable scheduling and fencing for evaluations."""

import hashlib
import json

import sqlalchemy as sa
from alembic import op

revision = "150d807ef235"
down_revision = "b02a609fe765"
branch_labels = None
depends_on = None


def upgrade():
    queue = op.create_table(
        "evaluation_queue",
        sa.Column("project_id", sa.String(40), sa.ForeignKey("projects.id"), primary_key=True),
        sa.Column("job_id", sa.String(64), primary_key=True),
        sa.Column("state", sa.String(40), nullable=False),
        sa.Column("attempt", sa.Integer, nullable=False),
        sa.Column("due", sa.BigInteger, nullable=False),
        sa.Column("error", sa.String(40)),
        sa.ForeignKeyConstraint(
            ["project_id", "job_id"], ["registry_objects.project_id", "registry_objects.id"]
        ),
    )
    op.create_index("ix_evaluation_ready", "evaluation_queue", ["project_id", "state", "due"])

    # Pre-queue jobs are append-only. Recover only those with no result key.
    conn = op.get_bind()
    registry = sa.table(
        "registry_objects", sa.column("project_id"), sa.column("id"), sa.column("kind")
    )
    ids = sa.select(registry.c.project_id, registry.c.id)
    done = set(conn.execute(ids.where(registry.c.kind == "result")))
    for project, job in conn.execute(ids.where(registry.c.kind == "job")):
        payload = json.dumps([project, "result", job], ensure_ascii=False, separators=(",", ":"))
        if (project, hashlib.sha256(payload.encode()).hexdigest()) not in done:
            conn.execute(
                queue.insert().values(
                    project_id=project, job_id=job, state="queued", attempt=0, due=0
                )
            )


def downgrade():
    op.drop_table("evaluation_queue")
