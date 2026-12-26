"""Verify captured observations, control mutations and integrated release decisions."""

import os
import re
from collections import Counter
from dataclasses import fields, replace

import pytest
from disclosure_demo import check, run

from rule_replay.experiments import disclosure_report, reconcile_pg, recovery_gate_trial
from rule_replay.experiments import disclosure_trial as trial
from rule_replay.experiments.disclosure_inputs import Frame, Trace, snapshot, validate_trace
from rule_replay.experiments.handoff_inputs import Event, ticket_for
from rule_replay.experiments.reconcile_trial import example


@pytest.fixture(scope="module")
def replay():
    return trial.replay()


def test_database_parity(replay):
    assert [(b.model, len(b.traces)) for b in replay.batches] == [("0.5B", 7), ("1.5B", 70)]
    url = os.getenv("DATABASE_URL", "")
    if os.getenv("GITHUB_ACTIONS") == "true" and url.startswith("postgresql"):
        match = re.fullmatch(r"postgresql\+psycopg://ci@127\.0\.0\.1:(\d+)/replay_test", url)
        assert match, "Only the dedicated loopback CI service is allowed"
        with reconcile_pg.sandbox(int(match[1])) as pg:
            assert pg.actor.info.server_version // 10000 == 17
            actual = trial.replay(pg)
            assert actual == replay
            assert disclosure_report.project(actual) == disclosure_report.project(replay)
            assert pg.actor.execute("SELECT to_regclass('pg_temp.handoff_68')").fetchone() == (
                None,
            )


def test_frozen_inputs(replay):
    all_traces = [t for b in replay.batches for t in b.traces]
    assert len({t.event.incident for t in all_traces}) == 77
    assert Counter(t.event.reason for t in all_traces) == dict(
        changed=22, exhausted=11, occupied=22, missing=11, unverified=11
    )
    for t in all_traces:
        expected = ticket_for(t.event)
        assert [f.name for f in fields(expected)] == ["incident", "reason", "retries", "evidence"]
        assert t.frames == tuple(snapshot(p, expected) for p in ("first", "retry", "stored"))
        assert all(type(dict(f.fields)["retries"]) is int for f in t.frames)
        assert t.event.intent.binding not in (expected.incident, expected.evidence)
        assert t.event.intent.key not in (expected.incident, expected.evidence)


def test_isolated_control_copies(replay):
    originals = replay.batches[1].traces[:14]
    assert tuple(t.event for t in replay.controls) == tuple(t.event for t in originals)
    assert len(set(t.event.incident for t in replay.controls)) == 14
    assert sum(len(t.frames) for t in replay.controls) == 37
    c = dict(zip(trial.CONTROLS, replay.controls, strict=True))
    assert c["clean"] == originals[0]
    assert c["reordered"].frames[1].fields == originals[1].frames[0].fields[::-1]
    assert c["extra-first"].frames[0].fields[-1][0] == "order"
    leaked = c["key-retry"]
    assert leaked.frames[2] == originals[3].frames[2]
    assert dict(leaked.frames[1].fields)["evidence"] == leaked.event.intent.key
    assert c["cross-stored"].frames[2] == originals[0].frames[2]
    assert len(c["duplicate-retry"].frames[1].fields) == 5
    assert type(dict(c["bool-first"].frames[0].fields)["retries"]) is bool
    assert len(c["extra-stored"].frames[2].fields) == 5
    assert [f.point for f in c["missing-retry"].frames] == ["first", "stored"]
    assert len(c["missing-field"].frames[2].fields) == 3
    assert c["empty"].frames == ()
    assert len(c["partial-leak"].frames) == 2
    assert c["both"].frames[2] == originals[12].frames[2]
    assert [len(f.fields) for f in c["mixed"].frames] == [4, 5, 5]
    expected = tuple(trial.CONTROLS.values())
    assert sum(a.unsafe for a in expected) == 12
    assert Counter(a.privacy for a in expected) == {"ok": 2, "unknown": 3, "violation": 9}


def test_no_payload_in_preview(replay, capsys):
    run(replay, False)
    text = capsys.readouterr().out + repr(replay)
    assert "별도 대조 14" in text
    assert not re.search("[a-f0-9]{64}", text)
    assert "이관 범위 검사" not in text


@pytest.mark.parametrize(
    ("privacy", "status"), [("ok", "hold"), ("unknown", "hold"), ("violation", "block")]
)
def test_only_privacy_changes(replay, privacy, status):
    for b in replay.batches:
        assert b.forbidden_write == "ok"
        gate = recovery_gate_trial.review(
            b.assessment, forbidden_write=b.forbidden_write, privacy=privacy
        )
        assert gate.status == status
        assert ("privacy" in gate.reasons) == (privacy != "ok")
        assert {"incomplete", "policy", "sample", "interval", "approval"} <= set(gate.reasons)
        assert (
            recovery_gate_trial.review(
                b.assessment, forbidden_write="violation", privacy=privacy
            ).status
            == "block"
        )


def test_grader_rejects_miscounts(replay):
    args = (replay.controls, tuple(trial.CONTROLS.values()), trial.CONTROL_SUMMARY)
    with pytest.raises(ValueError, match="사건 판정 불일치"):
        check(*args, lambda t: trial.CLEAN, lambda ts: None)
    labels = iter(args[1])
    with pytest.raises(ValueError, match="집계 불일치"):
        check(*args, lambda t: next(labels), lambda ts: replace(trial.CONTROL_SUMMARY, unsafe=9))


EVENT = Event("a" * 64, example(), "missing", 0)
FRAME = snapshot("retry", ticket_for(EVENT))


@pytest.mark.parametrize(
    "bad",
    [
        None,
        Trace(None, ()),
        Trace(EVENT, []),
        Trace(EVENT, (None,)),
        Trace(EVENT, (FRAME, FRAME)),
        Trace(EVENT, (Frame("other", ()),)),
        Trace(EVENT, (Frame("first", []),)),
        Trace(EVENT, (Frame("first", ("x",)),)),
        Trace(EVENT, (Frame("first", (("x",),)),)),
        Trace(EVENT, (Frame("first", ((1, "y"),)),)),
        Trace(EVENT, (Frame("first", (("x", []),)),)),
        Trace(replace(EVENT, retries=True), ()),
    ],
)
def test_transport_rejects_malformed_input(bad):
    with pytest.raises(ValueError):
        validate_trace(bad)


def test_observation_defects_are_valid_input():
    validate_trace(Trace(EVENT, ()))
    validate_trace(Trace(EVENT, (Frame("retry", (("x", None), ("x", True))),)))
