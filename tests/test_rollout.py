"""Synthetic test ballots and a controlled clock are confined to this module."""

import json
import sys
from itertools import count

import pytest
from fastapi import HTTPException
from test_release import URL, approve, probe, review_pair, send, start

from rule_replay import db
from rule_replay.holdout import freeze, packet
from rule_replay.registry.storage import get
from rule_replay.release import evidence, monitor, service


@pytest.fixture
def clock(monkeypatch):
    times = [1000]
    monkeypatch.setattr(service, "now", lambda: times[0])
    ticks = count(1)
    monkeypatch.setattr(monitor, "perf_counter_ns", lambda: next(ticks))
    return times


@pytest.fixture
def draft(engine):
    def matches(rows, known):
        return [packet.Match(case_id=x.case.id, other="R10", cosine=0.8) for x in rows]

    items = packet.generate(142)
    with engine.begin() as c:
        p = packet.build(c, items, matches)
        key = packet.register(c, p)
    # Test doubles only. No labels are written to the private reviewer directory.
    votes = {}
    for row in items:
        case = row.case
        age = (case.requested.date() - case.purchase.date()).days
        votes[case.id] = dict(
            old="승인" if age <= 7 else "거절",
            new="검토" if case.purchase.month == 11 else "거절" if age > 14 else "승인",
            clause="standard",
            basis="테스트용 합성 의견",
            neighbor="independent",
        )
    return p, *(
        freeze.Sheet(draft=key, seat=s, reviewer="fixture-" + s, votes=votes) for s in ("a", "b")
    )


def test_blind_review_constraints(draft):
    p, a, b = draft
    assert len(p.inputs) == 40 and len(p.matches) == 40
    assert {x.case.title for x in p.inputs if x.split == "locked"}.isdisjoint(
        x.case.title for x in p.inputs if x.split == "calibration"
    )
    for changes in (
        {"reviewer": a.reviewer.upper()},
        {"draft": "0" * 64},
        {"votes": {}},
        {"seat": "a"},
    ):
        with pytest.raises(ValueError):
            freeze.reconcile(p, a, b.model_copy(update=changes), None)
    vote = next(iter(b.votes.values()))
    vote_id = next(iter(b.votes))
    b.votes[vote_id] = vote.model_copy(update={"neighbor": "uncertain"})
    with pytest.raises(ValueError, match="related"):
        freeze.reconcile(p, a, b, None)
    b.votes[vote_id] = vote.model_copy(update={"new": "거절" if vote.new != "거절" else "승인"})
    with pytest.raises(ValueError, match="Arbiter"):
        freeze.reconcile(p, a, b, None)
    arb = freeze.Sheet(draft=a.draft, seat="arbiter", reviewer="third", votes={vote_id: vote})
    assert freeze.reconcile(p, a, b, arb)[1] == 1


def test_agreement_preserves_dispute_after_freeze(engine, draft):
    p, a, b = draft
    key = next(x.case.id for x in p.inputs if x.split == "locked")
    vote = a.votes[key]
    b.votes[key] = vote.model_copy(update={"new": "거절" if vote.new != "거절" else "승인"})
    before = freeze.agreement_report(p, a, b)
    assert before["calibration"]["new"]["paired"] == 15
    assert before["calibration"]["new"]["observed"] == 1
    assert before["locked"]["old"]["dispute_count"] == 0
    assert before["locked"]["new"]["dispute_count"] == 1
    assert before["locked"]["new"]["observed"] == 24 / 25
    assert key not in str(before)
    arb = freeze.Sheet(draft=a.draft, seat="arbiter", reviewer="third", votes={key: vote})
    with engine.begin() as c:
        result = freeze.freeze(c, p, a, b, arb)
        assert result["locked"]["passed"] == 25
        assert result["agreement"] == get(c, "holdout", result["id"])["agreement"] == before


def test_agreement_only_reports_incomplete_pairs_without_writes(
    engine, draft, tmp_path, monkeypatch, capsys
):
    p, a, b = draft
    calibration = next(x.case.id for x in p.inputs if x.split == "calibration")
    locked = next(x.case.id for x in p.inputs if x.split == "locked")
    packet.write(tmp_path / "packet.json", p.model_dump(mode="json"))
    for sheet in (a, b):
        data = sheet.model_dump(mode="json")
        data["votes"][locked] = None
        if sheet.seat == "b":
            data["votes"][calibration] = None
        packet.write(tmp_path / f"{sheet.seat}.json", data)
    monkeypatch.setenv("DATABASE_URL", str(engine.url))
    monkeypatch.setattr(freeze, "score", lambda *_: pytest.fail("preview must not run scenarios"))

    def records():
        with engine.connect() as conn:
            return [
                conn.execute(table.select()).all()
                for table in (db.registry_objects, db.registry_events)
            ]

    initial = records()
    args = ["freeze", str(tmp_path)]
    monkeypatch.setattr(sys, "argv", [*args, "--agreement-only"])
    assert freeze.main() == 0
    report = json.loads(capsys.readouterr().out)["agreement"]
    for split, n in (("calibration", 14), ("locked", 24)):
        for version in ("old", "new"):
            row = report[split][version]
            assert set(row) == {
                "paired",
                "missing",
                "observed",
                "expected",
                "kappa",
                "dispute_count",
            }
            assert (row["paired"], row["missing"], row["dispute_count"]) == (n, 1, 0)
    monkeypatch.setattr(sys, "argv", args)
    assert freeze.main() == 2
    assert records() == initial


def test_draft_tamper_and_failed_calibration(engine, draft, client):
    p, a, b = draft
    with engine.begin() as c:
        with pytest.raises(ValueError, match="Packet"):
            freeze.freeze(c, p.model_copy(update={"matches": []}), a, b)
        for sheet in (a, b):
            k = next(
                x.case.id
                for x in p.inputs
                if x.split == "calibration" and sheet.votes[x.case.id].new == "승인"
            )
            sheet.votes[k] = sheet.votes[k].model_copy(update={"new": "거절"})
        result = freeze.freeze(c, p, a, b)
        assert result["locked"] is None and result["calibration"]["passed"] == 14
    body = client.post(
        URL, json={"case_id": "R10", "review_id": review_pair(client), "holdout_id": result["id"]}
    ).json()
    assert body["evidence"]["holdout_passed"] is False
    assert send(client, body, "approve", transition="manual_review").status_code == 409


def canary(client, holdout):
    response = client.post(
        URL, json={"case_id": "R10", "review_id": review_pair(client), "holdout_id": holdout}
    )
    assert response.status_code == 201, response.text
    return send(client, approve(client, response.json()), "canary").json()


def sample(client, d, clock, mode="normal"):
    clock[0] += 300
    response = send(client, d, "observe", mode=mode)
    assert response.status_code == 200, response.text
    return response.json()


def test_bound_rollout_and_restore(engine, client, clock, draft):
    with engine.begin() as c:
        frozen = freeze.freeze(c, *draft)
        assert frozen["locked"]["passed"] == 25
        assert "question" not in str(get(c, "holdout", frozen["id"]))
    with pytest.raises(HTTPException):
        with engine.begin() as c:
            freeze.freeze(c, *draft)
    d = canary(client, frozen["id"])
    assert d["evidence"]["holdout_passed"]
    assert send(client, d, "observe", mode="normal").status_code == 409
    assert send(client, d, "observe", mode="normal", candidate=200).status_code == 422
    assert send(client, d, "advance").status_code == 409
    for target in (25, 100):
        for _ in range(6):
            assert not d["progress"]["ready"]
            d = sample(client, d, clock)
        assert d["progress"]["ready"] and d["progress"]["candidates"] >= 200
        prior = d
        d = send(client, d, "advance").json()
        assert send(client, prior, "advance").status_code == 409
        assert d["candidate_percent"] == target and d["progress"]["windows"] == 0
    assert probe(client, d, "demo-1") == "v8"
    d = sample(client, d, clock, "errors")
    assert d["progress"]["last"]["degraded"] and d["candidate_percent"] == 100
    d = sample(client, d, clock, "errors")
    assert d["candidate_percent"] == 0 and d["generation"] == 2 and probe(client, d) == "v7"
    assert d["history"][-1]["reason"] == "incident"


def test_missing_telemetry_and_critical(client, clock):
    d = send(client, approve(client, start(client)), "canary").json()
    for _ in range(6):
        d = sample(client, d, clock)
    assert d["progress"]["windows"] == 6 and not d["progress"]["ready"]
    assert send(client, d, "advance").status_code == 409
    d = sample(client, d, clock, "errors")
    d = sample(client, d, clock, "gap")
    assert d["progress"]["windows"] == 0
    d = sample(client, d, clock, "errors")
    assert d["candidate_percent"] == 5 and probe(client, d) == "v8"
    d = send(client, d, "observe", mode="critical").json()
    assert d["history"][-1]["window"]["critical"] and probe(client, d) == "v7"
    assert send(client, d, "observe", mode="normal").status_code == 409


def test_changed_source_invalidates_holdout(client, clock, engine, draft, monkeypatch):
    with engine.begin() as c:
        result = freeze.freeze(c, *draft)
    d = canary(client, result["id"])
    monkeypatch.setattr(evidence, "build_identity", lambda: ("changed", "changed"))
    assert probe(client, d) == "v7"
    assert send(client, d, "advance").status_code == 409


def test_strict_thresholds():
    def metrics(errors, p95):
        return monitor.Metrics(count=100, errors=errors, p95_ns=p95, resolved=100 - errors)

    ref = metrics(1, 100)
    assert not monitor.degraded(ref, metrics(3, 150))
    assert monitor.degraded(ref, metrics(4, 100))
    assert monitor.degraded(ref, metrics(1, 151))


def test_sampler_only_once_per_slot(engine, client, clock):
    from rule_replay.release.observe import tick

    d = send(client, approve(client, start(client)), "canary").json()
    assert tick(engine, d["id"])[1] == 300
    clock[0] += 300
    r, delay = tick(engine, d["id"])
    assert r.progress.windows == 1 and not r.progress.due and delay == 300
    assert tick(engine, r.id)[0].revision == r.revision
    clock[0] += 600
    assert tick(engine, r.id)[0].progress.windows == 1
    clock[0] += 86400
    assert tick(engine, r.id)[1] == 0


def test_locked_failure_blocks_release(engine, client, draft):
    p, a, b = draft
    k = next(
        x.case.id for x in p.inputs if x.split == "locked" and a.votes[x.case.id].new == "승인"
    )
    for sheet in (a, b):
        sheet.votes[k] = sheet.votes[k].model_copy(update={"new": "거절"})
    with engine.begin() as c:
        failed = freeze.freeze(c, p, a, b)
    assert failed["calibration"]["passed"] == 15 and failed["locked"]["passed"] == 24
    d = client.post(
        URL, json={"case_id": "R10", "review_id": review_pair(client), "holdout_id": failed["id"]}
    ).json()
    assert d["decision"]["status"] == "block"
    assert send(client, d, "approve", transition="manual_review").status_code == 409


def test_private_export_has_no_answers_and_cannot_be_replaced(engine, tmp_path):
    import json

    from pydantic import ValidationError

    def matcher(items, known):
        return [packet.Match(case_id=x.case.id, other="R10", cosine=0.6) for x in items]

    directory = tmp_path / "review"
    with engine.begin() as conn:
        report = packet.export(conn, directory, matcher)
        with pytest.raises(FileExistsError):
            packet.export(conn, directory, matcher)
        p = packet.Packet.model_validate_json((directory / "packet.json").read_text())
        assert packet.register(conn, p) == report["draft"]
        with pytest.raises(ValueError, match="screening"):
            packet.build(conn, p.inputs, lambda *_: [])
    for slot in ("a", "b"):
        raw = json.loads((directory / f"{slot}.json").read_text())
        assert len(raw["votes"]) == 40 and all(v is None for v in raw["votes"].values())
        with pytest.raises(ValidationError):
            freeze.Sheet.model_validate(raw)
