"""Deliver explicitly queued sandbox alerts to a project-bound Slack incoming webhook."""

import argparse
import http.client
import json
import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from email.utils import format_datetime, parsedate_to_datetime

from sqlalchemy import Engine, and_, or_

from rule_replay import db, projects, store
from rule_replay.release.alert_inputs import Failure
from rule_replay.release.alert_policy import decide
from rule_replay.release.alerts import Delivery

table = db.release_alerts
c = table.c
TITLES = {
    "blocked": "배포 차단",
    "gap": "관측 공백",
    "degraded": "성능 저하",
    "incident": "이상 감지 · v7 복구",
    "restored": "v7 복구",
}
SECOND = 1_000_000_000


@dataclass(frozen=True)
class Reply:
    status: int
    confirmed: bool
    retry_after: str | None = None


Post = Callable[[str], Reply]


def clock_ns() -> int:
    return time.time_ns()


def retry_seconds(raw: str | None, received: int) -> int | None:
    """Accept delay-seconds or a GMT HTTP date. Never retry early on invalid input."""
    if raw is None:
        return None
    value = raw.strip(" \t")
    if value.isascii() and value.isdecimal():
        digits = value.lstrip("0") or "0"
        # All values of three or more significant digits exceed the policy limit.
        return int(digits) if len(digits) <= 2 else 100
    if not re.fullmatch(
        r"[A-Za-z]{3}, [0-9]{2} [A-Za-z]{3} [0-9]{4} [0-9]{2}:[0-9]{2}:[0-9]{2} GMT", value
    ):
        raise ValueError("Invalid Retry-After")
    parsed = parsedate_to_datetime(value)
    if format_datetime(parsed, usegmt=True) != value:
        raise ValueError("Inconsistent HTTP date")
    target = int(parsed.timestamp()) * SECOND
    return max(0, (target - received + SECOND - 1) // SECOND)


def resolve(attempt: int, reply: Reply | None, received: int) -> tuple[Delivery, int | None]:
    if reply and reply.status == 200 and reply.confirmed:
        return "sent", None
    status = reply.status if reply else None
    delay = None
    if reply and status in (429, 503):
        try:
            delay = retry_seconds(reply.retry_after, received)
        except (ValueError, OverflowError, OSError):
            # Malformed or repeated headers must not be treated as permission to retry.
            return "paused", None
    plan = decide(Failure(attempt, status, delay))
    if plan.action == "review":
        return "unknown", None
    if plan.action == "stop":
        return "stopped", None
    assert plan.delay is not None
    return "retry", received + plan.delay * SECOND


def webhook(project: str, raw: str) -> Post:
    """Accept a server-side secret only. Never put the webhook path in an exception or log."""

    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError
        return dict(pairs)

    try:
        hooks = json.loads(raw, object_pairs_hook=unique)
        url = hooks[project]
        match = re.fullmatch(
            r"https://hooks\.slack\.com(/services/[\w-]+/[\w-]+/[\w-]+)", url, re.ASCII
        )
        if not match:
            raise ValueError
    except (ValueError, TypeError, KeyError, RecursionError):
        raise ValueError("Check RR_SLACK_WEBHOOKS for this project") from None

    def post(text: str):
        # Fixed TLS origin, no redirects, no HTTP request logging, bounded response.
        conn = http.client.HTTPSConnection("hooks.slack.com", timeout=5)
        try:
            conn.request(
                "POST",
                match[1],
                body=json.dumps({"text": text}).encode(),
                headers={"Content-Type": "application/json"},
            )
            response = conn.getresponse()
            # Read one byte beyond the bound to avoid accepting a truncated prefix.
            body = response.read(17) if response.status == 200 else b""
            confirmed = response.length in (None, 0) and len(body) <= 16 and body.strip() == b"ok"
            return Reply(response.status, confirmed, response.getheader("Retry-After"))
        finally:
            conn.close()

    return post


def once(engine: Engine, post: Post) -> Delivery | None:
    project = store.project_id()
    instant = clock_ns()
    now = instant // SECOND
    with engine.begin() as conn:
        # A crash after the request may mean it was already delivered.
        conn.execute(
            table.update()
            .where(c.project_id == project, c.delivery == "sending", c.claimed_at <= now - 60)
            .values(delivery="unknown")
        )
        eligible = or_(
            and_(c.delivery == "queued", c.attempts == 0),
            and_(c.delivery == "retry", c.attempts.between(1, 3), c.retry_at_ns <= instant),
        )
        row = conn.execute(
            store.selected(table)
            .where(eligible)
            .order_by(c.created_ns, c.release_id, c.revision)
            .limit(1)
        ).first()
        if row is None:
            return None
        identity = and_(
            c.project_id == project, c.release_id == row.release_id, c.revision == row.revision
        )
        attempt = row.attempts + 1
        result = conn.execute(
            table.update()
            .where(identity, eligible, c.attempts == row.attempts)
            .values(
                delivery="sending",
                claimed_at=now,
                attempts=attempt,
                retry_at_ns=None,
                http_status=None,
            )
        )
        if result.rowcount != 1:
            return None

    text = f"[Rule Replay · sandbox] {TITLES[row.kind]} · {project} · {row.release_id} / r{row.revision}"
    try:
        reply = post(text)
    except (OSError, http.client.HTTPException):
        reply = None
    if reply and not 100 <= reply.status <= 599:
        reply = None
    delivery, retry_at = resolve(attempt, reply, clock_ns())
    status = reply.status if reply else None
    with engine.begin() as conn:
        result = conn.execute(
            table.update()
            .where(identity, c.delivery == "sending", c.claimed_at == now, c.attempts == attempt)
            .values(delivery=delivery, http_status=status, retry_at_ns=retry_at)
        )
        return delivery if result.rowcount == 1 else "unknown"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    if not projects.valid(args.project):
        parser.error("Invalid project")
    try:
        post = webhook(args.project, os.getenv("RR_SLACK_WEBHOOKS", ""))
    except ValueError as exc:
        parser.error(str(exc))
    engine = db.make_engine()
    try:
        with store.project(args.project):
            while True:
                result = once(engine, post)
                if result or args.once:
                    print(result or "idle", flush=True)
                if args.once:
                    return
                time.sleep(1)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
