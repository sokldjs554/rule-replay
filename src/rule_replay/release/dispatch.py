"""Deliver explicitly queued sandbox alerts to a project-bound Slack incoming webhook."""

import argparse
import http.client
import json
import os
import re
import time
from collections.abc import Callable

from sqlalchemy import Engine, and_

from rule_replay import db, projects, store

table = db.release_alerts
c = table.c
TITLES = {
    "blocked": "배포 차단",
    "gap": "관측 공백",
    "degraded": "성능 저하",
    "incident": "이상 감지 · v7 복구",
    "restored": "v7 복구",
}
Post = Callable[[str], tuple[int, bool]]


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
            return response.status, response.read(16).strip() == b"ok"
        finally:
            conn.close()

    return post


def once(engine: Engine, post: Post) -> str | None:
    project = store.project_id()
    now = int(time.time())
    with engine.begin() as conn:
        # A crash after the request may mean it was already delivered.
        conn.execute(
            table.update()
            .where(c.project_id == project, c.delivery == "sending", c.claimed_at <= now - 60)
            .values(delivery="unknown")
        )
        row = conn.execute(
            store.selected(table, delivery="queued")
            .order_by(c.created_ns, c.release_id, c.revision)
            .limit(1)
        ).first()
        if row is None:
            return None
        identity = and_(
            c.project_id == project, c.release_id == row.release_id, c.revision == row.revision
        )
        result = conn.execute(
            table.update()
            .where(identity, c.delivery == "queued")
            .values(delivery="sending", claimed_at=now)
        )
        if result.rowcount != 1:
            return None

    text = f"[Rule Replay · sandbox] {TITLES[row.kind]} · {project} · {row.release_id} / r{row.revision}"
    try:
        status, confirmed = post(text)
    except (OSError, http.client.HTTPException):
        status, delivery = None, "unknown"
    else:
        # Hold failures for the lab 82 policy. Do not infer receipt from HTTP alone.
        delivery = "sent" if status == 200 and confirmed else "paused"
    with engine.begin() as conn:
        result = conn.execute(
            table.update()
            .where(identity, c.delivery == "sending", c.claimed_at == now)
            .values(delivery=delivery, http_status=status)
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
