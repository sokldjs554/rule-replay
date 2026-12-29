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
            attempts=0,
            retry_at_ms=None,
            http_status=None,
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
        return dispatch.Reply(200, True)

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


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (200, "unknown"),
        (204, "unknown"),
        (302, "stopped"),
        (400, "stopped"),
        (500, "stopped"),
        (429, "retry"),
        (503, "retry"),
        (None, "unknown"),
    ],
)
def test_unconfirmed_delivery_is_never_silently_replayed(queued, engine, status, expected):
    def post(_):
        if status is None:
            raise TimeoutError("do not disclose")
        return dispatch.Reply(status, False)

    outcome = dispatch.once(engine, post)
    assert outcome == expected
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


@pytest.mark.parametrize(
    "scenario", ["ok", "retry", "truncated", "long", "invalid_status", "duplicate_header"]
)
def test_webhook_over_loopback_only(monkeypatch, queued, engine, now_ns, scenario):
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
            if len(calls) == 1 and scenario in ("retry", "duplicate_header"):
                self.send_response(429)
                self.send_header("Retry-After", "5")
                if scenario == "duplicate_header":
                    self.send_header("Retry-After", "10")
                self.end_headers()
                return
            self.send_response(600 if scenario == "invalid_status" else 200)
            if scenario == "truncated":
                self.send_header("Content-Length", "5")
            self.end_headers()
            self.wfile.write(b"ok" + b" " * 14 + b"suffix" if scenario == "long" else b"ok")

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
        expected = {
            "duplicate_header": "paused",
            "truncated": "unknown",
            "long": "unknown",
            "invalid_status": "unknown",
        }.get(scenario, "sent")
        if scenario == "retry":
            assert dispatch.once(engine, hook) == "retry"
            thread.join(5)
            now_ns[0] += 5 * 10**9 - 1
            assert dispatch.once(engine, lambda _: pytest.fail("early")) is None
            now_ns[0] += 1
            thread = Thread(target=server.handle_request)
            thread.start()
        assert dispatch.once(engine, hook) == expected
        thread.join(5)

    notice = feed(queued)[0]
    assert notice["attempts"] == (2 if scenario == "retry" else 1)
    assert (
        calls
        == [
            (
                "/services/A/B/C",
                "application/json",
                {
                    "text": f"[Rule Replay · sandbox] 배포 차단 · commerce · {notice['release_id']} / r1"
                },
            )
        ]
        * notice["attempts"]
    )
    assert notice["delivery"] == expected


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
@pytest.mark.parametrize("retry", [False, True])
def test_simultaneous_claims_on_configured_database(retry, monkeypatch):
    from threading import Barrier
    from uuid import uuid4

    engine = db.make_engine()
    name = "alerts-" + uuid4().hex
    ready = Barrier(2, timeout=10)
    posts = []

    def record(text):
        posts.append(text)
        return dispatch.Reply(200, True)

    def run():
        with store.project(name):
            ready.wait()
            return dispatch.once(engine, record)

    try:
        with store.project(name), engine.begin() as conn:
            store.seed(conn)
            service.verify(conn, service.Start(case_id="R10", fault="reject"), notify=True)
        if retry:
            monkeypatch.setattr(dispatch, "clock_ns", lambda: 100_000_000_000)
            with store.project(name):
                assert dispatch.once(engine, lambda _: dispatch.Reply(503, False)) == "retry"
            monkeypatch.setattr(dispatch, "clock_ns", lambda: 102_000_000_000)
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


@pytest.fixture
def now_ns(monkeypatch):
    current = [1_700_000_000_999_001_000]
    monkeypatch.setattr(dispatch, "clock_ns", lambda: current[0])
    return current


def test_due_time_survives_reconnect_and_is_measured_after_response(queued, engine, now_ns):
    def slow(_):
        now_ns[0] += 4_000_000_000
        return dispatch.Reply(429, False, "7")

    assert dispatch.once(engine, slow) == "retry"
    alert = feed(queued)[0]
    assert alert["attempts"] == 1 and alert["http_status"] == 429
    assert alert["retry_at_ms"] == 1_700_000_012_000
    restarted = db.make_engine(str(engine.url))
    try:
        now_ns[0] += 6_999_999_999
        assert dispatch.once(restarted, lambda _: pytest.fail("early")) is None
        now_ns[0] += 1
        assert dispatch.once(restarted, lambda _: dispatch.Reply(200, True)) == "sent"
        assert dispatch.once(restarted, lambda _: pytest.fail("duplicate")) is None
    finally:
        restarted.dispose()
    final = feed(queued)[0]
    assert final["attempts"] == 2 and final["retry_at_ms"] is None and final["http_status"] == 200


@pytest.mark.parametrize("lost", [False, True])
def test_fourth_attempt_cannot_requeue(queued, engine, now_ns, lost):
    for n, delay in enumerate((2, 4, 8), 1):
        assert dispatch.once(engine, lambda _: dispatch.Reply(503, False, "1")) == "retry"
        assert feed(queued)[0]["attempts"] == n
        now_ns[0] += delay * 10**9 - 1
        assert dispatch.once(engine, lambda _: pytest.fail("early")) is None
        now_ns[0] += 1

    def last(_):
        if lost:
            raise TimeoutError
        return dispatch.Reply(429, False, "2")

    assert dispatch.once(engine, last) == ("unknown" if lost else "stopped")
    now_ns[0] += 120 * 10**9
    assert dispatch.once(engine, lambda _: pytest.fail("fifth attempt")) is None
    final = feed(queued)[0]
    assert final["attempts"] == 4 and final["retry_at_ms"] is None
    assert final["http_status"] == (None if lost else 429)


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("60", "retry"),
        ("61", "stopped"),
        ("9" * 5000, "stopped"),
        ("-1", "paused"),
        ("2, 7", "paused"),
        ("invalid", "paused"),
        ("Tue, 14 Nov 2023 22:13:32 GMT", "retry"),
    ],
)
def test_server_deadline_is_respected(queued, engine, now_ns, header, expected):
    assert dispatch.once(engine, lambda _: dispatch.Reply(503, False, header)) == expected
    notice = feed(queued)[0]
    if expected == "retry":
        delay = 60 if header == "60" else 12
        assert notice["retry_at_ms"] == 1_700_000_001_000 + delay * 1000
    else:
        assert notice["retry_at_ms"] is None
    assert "retry_after" not in notice


def test_waiting_retry_does_not_block_another_alert(queued, engine, now_ns):
    assert dispatch.once(engine, lambda _: dispatch.Reply(429, False, "60")) == "retry"
    key = start(queued, "missing")["id"]
    assert dispatch.once(engine, lambda _: dispatch.Reply(200, True)) == "sent"
    items = feed(queued)
    assert items[0]["release_id"] == key
    assert [row["delivery"] for row in items] == ["sent", "retry"]


def test_worker_returning_after_expired_claim_cannot_requeue(queued, engine, now_ns):
    def stale(_):
        now_ns[0] += 61 * 10**9
        assert dispatch.once(engine, lambda _: pytest.fail("duplicate")) is None
        return dispatch.Reply(503, False)

    assert dispatch.once(engine, stale) == "unknown"
    assert feed(queued)[0]["delivery"] == "unknown"
    assert dispatch.once(engine, lambda _: pytest.fail("expired")) is None
