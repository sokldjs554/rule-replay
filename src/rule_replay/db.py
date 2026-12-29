import os

import sqlalchemy as sa
from sqlalchemy import Column as C
from sqlalchemy import ForeignKeyConstraint as FK

metadata = sa.MetaData()
json_type = sa.JSON()
key = sa.String(40)
sha = sa.String(64)


def scoped(name, *columns):
    return sa.Table(
        name,
        metadata,
        C("project_id", key, sa.ForeignKey("projects.id"), primary_key=True),
        *columns,
    )


projects = sa.Table(
    "projects",
    metadata,
    C("id", key, primary_key=True),
    C("require_auth", sa.Boolean, nullable=False, server_default=sa.false()),
)
agents = scoped("agents", C("id", key, primary_key=True), C("adapter", key, nullable=False))
policies = scoped(
    "policies",
    C("version", key, primary_key=True),
    C("digest", sha, nullable=False),
    C("effective_from", sa.Date, nullable=False),
    C("transition", key, nullable=False),
    C("body", sa.Text, nullable=False),
    sa.UniqueConstraint("project_id", "digest"),
)
clauses = scoped(
    "clauses",
    C("version", key, primary_key=True),
    C("key", key, primary_key=True),
    C("source_line", sa.Integer, nullable=False),
    C("terms", json_type, nullable=False),
    FK(["project_id", "version"], ["policies.project_id", "policies.version"]),
)
datasets = scoped(
    "datasets",
    C("id", key, primary_key=True),
    C("agent_id", key, nullable=False),
    C("digest", sha, nullable=False),
    C("split", key, nullable=False),
    FK(["project_id", "agent_id"], ["agents.project_id", "agents.id"]),
)
cases = scoped(
    "cases",
    C("dataset_id", key, primary_key=True),
    C("id", key, primary_key=True),
    C("family_id", key, nullable=False),
    C("position", sa.Integer, nullable=False),
    C("scenario", json_type, nullable=False),
    FK(["project_id", "dataset_id"], ["datasets.project_id", "datasets.id"]),
    sa.UniqueConstraint("project_id", "dataset_id", "position"),
)
oracles = scoped(
    "oracles",
    C("dataset_id", key, primary_key=True),
    C("revision", key, primary_key=True),
    C("status", key, nullable=False),
    C("before_digest", sha, nullable=False),
    C("after_digest", sha, nullable=False),
    C("dataset_digest", sha, nullable=False),
    FK(["project_id", "dataset_id"], ["datasets.project_id", "datasets.id"]),
    FK(["project_id", "before_digest"], ["policies.project_id", "policies.digest"]),
    FK(["project_id", "after_digest"], ["policies.project_id", "policies.digest"]),
)
expectations = scoped(
    "expectations",
    C("dataset_id", key, primary_key=True),
    C("revision", key, primary_key=True),
    C("case_id", key, primary_key=True),
    C("spec", json_type, nullable=False),
    FK(
        ["project_id", "dataset_id", "revision"],
        ["oracles.project_id", "oracles.dataset_id", "oracles.revision"],
    ),
    FK(
        ["project_id", "dataset_id", "case_id"],
        ["cases.project_id", "cases.dataset_id", "cases.id"],
    ),
)


def db_url() -> str:
    return os.getenv("DATABASE_URL", "sqlite:///./rule-replay.db")


def make_engine(url: str | None = None) -> sa.Engine:
    uri = url or db_url()
    engine = sa.create_engine(uri, pool_pre_ping=True, hide_parameters=True)
    if engine.dialect.name == "sqlite":

        @sa.event.listens_for(engine, "connect")
        def foreign_keys(conn, _record):
            conn.execute("PRAGMA foreign_keys=ON")

    return engine


state_replays = scoped(
    "state_replays",
    C("digest", sha, primary_key=True),
    C("dataset_id", key, nullable=False),
    C("case_id", key, nullable=False),
    C("evidence", json_type, nullable=False),
    FK(
        ["project_id", "dataset_id", "case_id"],
        ["cases.project_id", "cases.dataset_id", "cases.id"],
    ),
)

release_events = scoped(
    "release_events",
    C("release_id", key, primary_key=True),
    C("revision", sa.Integer, primary_key=True),
    C("body", json_type, nullable=False),
    C("digest", sha, nullable=False),
)

review_rounds = scoped(
    "review_rounds",
    C("id", key, primary_key=True),
    C("body", json_type, nullable=False),
    C("digest", sha, nullable=False),
)

review_votes = scoped(
    "review_votes",
    C("round_id", key, primary_key=True),
    C("case_id", key, primary_key=True),
    C("seat", key, primary_key=True),
    C("body", json_type, nullable=False),
    C("digest", sha, nullable=False),
    FK(["project_id", "round_id"], ["review_rounds.project_id", "review_rounds.id"]),
)

registry_objects = scoped(
    "registry_objects",
    C("id", sha, primary_key=True),
    C("kind", key, nullable=False),
    C("body", json_type, nullable=False),
    C("checksum", sha, nullable=False),
    C("created_ns", sa.BigInteger, nullable=False),
)
registry_events = scoped(
    "registry_events",
    C("stream", sa.String(80), primary_key=True),
    C("revision", sa.Integer, primary_key=True),
    C("object_id", sha, nullable=False),
    C("action", key, nullable=False),
    C("created_ns", sa.BigInteger, nullable=False),
    FK(["project_id", "object_id"], ["registry_objects.project_id", "registry_objects.id"]),
)

evaluation_queue = scoped(
    "evaluation_queue",
    C("job_id", sha, primary_key=True),
    C("state", key, nullable=False),
    C("attempt", sa.Integer, nullable=False),
    C("due", sa.BigInteger, nullable=False),
    C("error", key),
    FK(["project_id", "job_id"], ["registry_objects.project_id", "registry_objects.id"]),
    sa.Index("ix_evaluation_ready", "project_id", "state", "due"),
)

release_alerts = scoped(
    "release_alerts",
    C("release_id", key, primary_key=True),
    C("revision", sa.Integer, primary_key=True),
    C("created_ns", sa.BigInteger, nullable=False),
    C("at", sa.BigInteger, nullable=False),
    C("kind", key, nullable=False),
    C("delivery", key, nullable=False),
    C("claimed_at", sa.BigInteger),
    C("http_status", sa.Integer),
    C("attempts", sa.Integer, nullable=False, server_default="0"),
    C("retry_at_ns", sa.BigInteger),
    FK(
        ["project_id", "release_id", "revision"],
        ["release_events.project_id", "release_events.release_id", "release_events.revision"],
    ),
    sa.Index("ix_alert_recent", "project_id", "created_ns"),
    sa.Index("ix_alert_dispatch", "project_id", "delivery", "created_ns"),
)
