"""Exercise the release API and delivery worker against disposable databases."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_project_isolation import headers, keyring
from test_release import approve, send, start

from rule_replay import db, store
from rule_replay.api import create_app
from rule_replay.release import alerts, dispatch, service


def feed(client, **kwargs):
    response = client.get("/v1/alerts", **kwargs)
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    return response.json()


def test_emitted_only_at_commit_and_local_by_default(client, engine):
    assert feed(client) == []
    with engine.connect() as conn:
        service.verify(conn, service.Start(case_id="R10", fault="reject"))
        assert conn.scalar(select(db.release_alerts.c.kind)) == "blocked"
        conn.rollback()
    assert feed(client) == []
    release = start(client, "reject")
    assert send(client, release, "approve", transition="manual_review").status_code == 409
    assert feed(client) == [
        dict(
            release_id=release["id"],
            revision=1,
            at=release["history"][0]["at"],
            kind="blocked",
            delivery="local",
        )
    ]
    assert dispatch.once(engine, lambda _: pytest.fail("local events must stay local")) is None


def test_monitoring_and_automatic_recovery(client, monkeypatch):
    clock = [1000]
    monkeypatch.setattr(service, "now", lambda: clock[0])
    approved = approve(client, start(client))
    active = send(client, approved, "canary").json()
    assert feed(client) == []
    for mode in ("gap", "errors", "critical"):
        clock[0] += 300
        response = send(client, active, "observe", mode=mode)
        assert response.status_code == 200
        active = response.json()
    assert active["history"][-1]["action"] == "rollback"
    assert [a["kind"] for a in feed(client)] == ["incident", "degraded", "gap"]


def test_project_read_and_delivery_boundaries(engine):
    keys = keyring("alpha", "beta")
    for name in keys:
        with store.project(name), engine.begin() as conn:
            store.seed(conn)
    with TestClient(
        create_app(
            engine, settings={"RR_PROJECT_KEYS": json.dumps(keys), "RR_ALERT_PROJECTS": "alpha"}
        )
    ) as c:
        assert c.get("/v1/alerts").status_code == 403
        for name in keys:
            r = c.post(
                "/v1/releases",
                headers=headers(keys, name),
                json={"case_id": "R10", "fault": "reject"},
            )
            assert r.status_code == 201
            notices = feed(c, headers=headers(keys, name, "read"))
            assert len(notices) == 1 and notices[0]["release_id"] == r.json()["id"]
            assert notices[0]["delivery"] == ("queued" if name == "alpha" else "local")
    with store.project("beta"):
        assert dispatch.once(engine, lambda _: pytest.fail("wrong project")) is None


@pytest.fixture
def queued(engine):
    with TestClient(create_app(engine, settings={"RR_ALERT_PROJECTS": "commerce"})) as c:
        start(c, "reject")
        assert feed(c)[0]["delivery"] == "queued"
        yield c


def test_competing_workers_send_once_without_holding_transaction(queued, engine):
    entered, release = Event(), Event()

    def post(text):
        assert "sandbox" in text and "배포 차단" in text
        assert "R10" not in text and "{" not in text
        entered.set()
        assert release.wait(8)
        return 200, True

    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(dispatch.once, engine, post)
        try:
            assert entered.wait(8)
            assert feed(queued)[0]["delivery"] == "sending"
            assert dispatch.once(engine, lambda _: pytest.fail("duplicate")) is None
        finally:
            release.set()
        assert future.result() == "sent"
    assert feed(queued)[0]["delivery"] == "sent"
    assert dispatch.once(engine, post) is None


@pytest.mark.parametrize("status", [200, 302, 400, 429, 503, None])
def test_unconfirmed_delivery_is_never_silently_replayed(queued, engine, status):
    def post(_):
        if status is None:
            raise TimeoutError("do not disclose")
        return status, False

    outcome = dispatch.once(engine, post)
    assert outcome == ("unknown" if status is None else "paused")
    assert feed(queued)[0]["delivery"] == outcome
    assert dispatch.once(engine, post) is None


def test_expired_claim_is_visible_without_duplicate(queued, engine):
    with engine.begin() as conn:
        conn.execute(db.release_alerts.update().values(delivery="sending", claimed_at=1))
    assert dispatch.once(engine, lambda _: pytest.fail("duplicate")) is None
    assert feed(queued)[0]["delivery"] == "unknown"


@pytest.mark.parametrize(
    "url",
    [
        "http://hooks.slack.com/services/A/B/C",
        "https://hooks.slack.com.example/services/A/B/C",
        "https://hooks.slack.com/services/a/b/c?secret",
        "https://example.org",
        "https://hooks.slack.com/services/a/b/c\n",
    ],
)
def test_reject_untrusted_or_malformed_hook(url):
    with pytest.raises(ValueError) as exc:
        dispatch.webhook("alpha", json.dumps({"alpha": url}))
    assert url not in str(exc.value)


def test_wrong_destination_and_configuration_fail_closed():
    with pytest.raises(ValueError):
        dispatch.webhook("beta", json.dumps({"alpha": "https://hooks.slack.com/services/A/B/C"}))
    with pytest.raises(ValueError):
        alerts.enabled({"RR_ALERT_PROJECTS": "*"})


def test_webhook_over_loopback_only(monkeypatch, queued, engine):
    import http.client
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from threading import Thread

    calls = []

    class Receiver(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            length = int(self.headers["Content-Length"])
            calls.append(
                (self.path, self.headers["Content-Type"], json.loads(self.rfile.read(length)))
            )
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")

    with HTTPServer(("127.0.0.1", 0), Receiver) as server:

        def loopback(host, timeout):
            assert host == "hooks.slack.com"
            return http.client.HTTPConnection(*server.server_address, timeout=timeout)

        monkeypatch.setattr(http.client, "HTTPSConnection", loopback)
        server.timeout = 4
        thread = Thread(target=server.handle_request)
        thread.start()
        hook = dispatch.webhook(
            "commerce", json.dumps({"commerce": "https://hooks.slack.com/services/A/B/C"})
        )
        assert dispatch.once(engine, hook) == "sent"
        thread.join(5)

    notice = feed(queued)[0]
    assert calls == [
        (
            "/services/A/B/C",
            "application/json",
            {
                "text": f"[Rule Replay · sandbox] 배포 차단 · commerce · {notice['release_id']} / r1"
            },
        )
    ]
    assert notice["delivery"] == "sent"


def test_rollback_after_degradation_only_emits_one_recovery(client, monkeypatch):
    clock = [1000]
    monkeypatch.setattr(service, "now", lambda: clock[0])
    active = send(client, approve(client, start(client)), "canary").json()
    for _ in range(2):
        clock[0] += 300
        active = send(client, active, "observe", mode="errors").json()
    assert [r["kind"] for r in feed(client)] == ["incident", "degraded"]


def test_manual_restoration_is_distinct_from_incident(client):
    active = send(client, approve(client, start(client)), "canary").json()
    assert send(client, active, "rollback", reason="manual", restore="v7").status_code == 200
    assert [r["kind"] for r in feed(client)] == ["restored"]


@pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="requires migrated DB")
def test_simultaneous_claims_on_configured_database():
    from threading import Barrier
    from uuid import uuid4

    engine = db.make_engine()
    name = "alerts-" + uuid4().hex
    ready = Barrier(2, timeout=10)
    posts = []

    def record(text):
        posts.append(text)
        return 200, True

    def run():
        with store.project(name):
            ready.wait()
            return dispatch.once(engine, record)

    try:
        with store.project(name), engine.begin() as conn:
            store.seed(conn)
            service.verify(conn, service.Start(case_id="R10", fault="reject"), notify=True)
        with ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(run) for _ in range(2)]
            assert {f.result() for f in futures} == {"sent", None}
        assert len(posts) == 1 and name in posts[0]
    finally:
        with engine.begin() as conn:
            for table in reversed(db.metadata.sorted_tables):
                column = table.c.id if table is db.projects else table.c.project_id
                conn.execute(table.delete().where(column == name))
        engine.dispose()
