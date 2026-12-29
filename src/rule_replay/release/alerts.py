"""A minimal outbox row shares the release transaction. No destination or payload is stored."""

import time
from collections.abc import Mapping
from typing import TYPE_CHECKING, Literal

from sqlalchemy import Connection

from rule_replay import db, projects, store
from rule_replay.models import Contract

if TYPE_CHECKING:
    from .service import Event

Kind = Literal["blocked", "gap", "degraded", "incident", "restored"]
Delivery = Literal["local", "queued", "sending", "sent", "paused", "unknown", "retry", "stopped"]


class Alert(Contract):
    release_id: str
    revision: int
    at: int
    kind: Kind
    delivery: Delivery
    attempts: int
    retry_at_ms: int | None
    http_status: int | None


def enabled(settings: Mapping[str, str]) -> frozenset[str]:
    config = settings.get("RR_ALERT_PROJECTS", "")
    if not config:
        return frozenset()
    names = frozenset(item.strip() for item in config.split(","))
    if not all(projects.valid(name) for name in names):
        raise ValueError("Invalid RR_ALERT_PROJECTS")
    return names


def classify(event: "Event") -> Kind | None:
    if event.action == "rollback":
        return "incident" if event.reason == "incident" else "restored"
    if event.action == "verify" and event.decision.status == "block":
        return "blocked"
    if event.action == "observe" and event.window:
        if not event.window.candidate or not event.window.baseline:
            return "gap"
        if event.window.degraded:
            return "degraded"
    return None


def record(conn: Connection, key: str, revision: int, event: "Event", notify: bool):
    kind = classify(event)
    if kind:
        conn.execute(
            db.release_alerts.insert().values(
                project_id=store.project_id(),
                release_id=key,
                revision=revision,
                created_ns=time.time_ns(),
                at=event.at,
                kind=kind,
                delivery="queued" if notify else "local",
            )
        )


def recent(conn: Connection) -> list[Alert]:
    c = db.release_alerts.c
    rows = conn.execute(
        store.selected(db.release_alerts)
        .order_by(c.created_ns.desc(), c.release_id.desc(), c.revision.desc())
        .limit(10)
    )
    return [
        Alert(
            release_id=row.release_id,
            revision=row.revision,
            at=row.at,
            kind=row.kind,
            delivery=row.delivery,
            attempts=row.attempts,
            retry_at_ms=(row.retry_at_ns + 999_999) // 1_000_000
            if row.retry_at_ns is not None
            else None,
            http_status=row.http_status,
        )
        for row in rows
    ]
