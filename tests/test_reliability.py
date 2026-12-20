import json
import subprocess
import sys

import pytest
from sqlalchemy import func, select

from rule_replay import db, store
from rule_replay.audit import reliability as audit
from rule_replay.compare import replay
from rule_replay.policy.document import digest

URL = "/v1/audits/reliability"


def test_frozen_records_reproduce(tmp_path):
    path = tmp_path / "rebuild.json"
    subprocess.run(
        [sys.executable, "scripts/freeze_reliability.py", "--output", str(path)],
        check=True,
        timeout=60,
    )
    assert path.read_bytes() == store.data_file("reliability").encode()
    assert len({c.replay_id for c in audit.run().cases}) == 10


def test_report_does_not_run_agent_or_mutate_state(client, engine, monkeypatch):
    def count():
        with engine.connect() as conn:
            return tuple(
                conn.scalar(select(func.count()).select_from(t))
                for t in (db.state_replays, db.release_events)
            )

    before = count()
    monkeypatch.setattr(replay, "simulate", lambda *a, **k: pytest.fail("ran the agent"))
    data = client.get(URL).raise_for_status().json()
    download = client.get(URL + ".json").raise_for_status()
    assert download.json() == data
    assert "attachment" in download.headers["content-disposition"]
    assert data["release_evidence"] is False and data["digest"] == audit.PIN
    assert client.post(URL).status_code == 405
    assert before == count()


@pytest.mark.parametrize("change", ["target", "trace", "missing", "order"])
def test_untrusted_data_never_produces_grades(change, client, monkeypatch):
    original = store.data_file
    raw = json.loads(original("reliability"))
    rows = raw["records"]
    if change == "target":
        rows[0]["after"]["expected"]["fields"]["decision"] = "거절"
    elif change == "trace":
        rows[0]["after"]["trace"]["response"] = "edited"
    elif change == "missing":
        rows.pop()
    else:
        rows.reverse()
    raw["digest"] = digest(rows)
    monkeypatch.setattr(
        store,
        "data_file",
        lambda name: json.dumps(raw) if name == "reliability" else original(name),
    )
    assert client.get(URL).status_code == 503
    assert client.get(URL + ".json").status_code == 503


@pytest.mark.parametrize(
    "record", audit.load_records(), ids=lambda r: r.request.case_id + "-" + r.request.fault
)
def test_mutations_are_isolated_and_order_independent(record):
    raw = record.model_dump_json()
    trials = {m: audit.challenge(record, m) for m in audit.MODES}
    assert trials == {m: audit.challenge(record, m) for m in reversed(audit.MODES)}
    assert raw == record.model_dump_json()
    clean = trials["control"]
    assert clean.calls.subject == clean.evidence.subject == "candidate"
    assert clean.calls.signal == clean.evidence.signal == "none"
    assert clean.received == 1
    for name, field in [
        ("flip", "target"),
        ("missing", "document"),
        ("reverse", "order"),
        ("duplicate", "received"),
        ("timeout", "received"),
    ]:

        def inputs(t):
            return t.model_dump(exclude={"mode", "calls", "evidence"})

        base = inputs(clean)
        modified = inputs(trials[name])
        assert {k for k in base if base[k] != modified[k]} == {field}
    assert trials["missing"].document is None
    assert trials["missing"].calls == clean.calls
    assert trials["missing"].evidence.signal == "document"
    assert trials["flip"].evidence.signal == "reference"
    assert trials["missing"].evidence.verdict == trials["flip"].evidence.verdict == "hold"
    reverse = trials["reverse"]
    assert reverse.order == clean.order[::-1]
    assert reverse.calls.subject == "baseline"
    assert reverse.evidence == clean.evidence.model_copy(update={"signal": "order"})
    dup = trials["duplicate"]
    assert dup.received == dup.calls.counted == 2
    assert dup.evidence == clean.evidence.model_copy(update={"signal": "duplicate"})
    missed = trials["timeout"]
    assert missed.received == 0
    assert (
        missed.calls
        == missed.evidence
        == audit.Grade(verdict="hold", signal="timeout", subject=None, counted=0)
    )


def test_zero_unknown_and_duplicate_are_different():
    cases = audit.run().cases
    assert cases[3].effects == ()
    assert cases[4].effects == ("ticket", "ticket")
    assert cases[7].effects is None
    assert [c.trials[0].evidence.verdict for c in cases] == [
        "pass",
        "block",
        "pass",
        "block",
        "block",
        "block",
        "block",
        "hold",
        "pass",
        "block",
    ]
    assert cases[5].withdrawn
    assert cases[3].trials[0].calls.verdict == cases[7].trials[0].calls.verdict == "pass"


def test_internal_errors_are_not_timeouts():
    def broken():
        raise RuntimeError("unexpected")

    with pytest.raises(RuntimeError):
        audit.collect(broken, "subject", ("x",), True)


def test_both_graders_have_independent_denominators(client):
    report = client.get(URL).raise_for_status().json()
    assert report["release_evidence"] is False
    calls, evidence = report["summaries"]
    assert (calls["method"], evidence["method"]) == ("calls", "evidence")
    shared = dict(trials=60, mutations=50, human_pairs=0, human_agreement=None)
    assert calls["stats"] == dict(
        **shared,
        detected=10,
        detection_rate=10 / 50,
        unsupported=25,
        abstention_rate=10 / 60,
        meets_target=False,
    )
    assert evidence["stats"] == dict(
        **shared,
        detected=50,
        detection_rate=1.0,
        unsupported=0,
        abstention_rate=33 / 60,
        meets_target=True,
    )


def test_each_result_is_traceable_to_the_fixed_input():
    report = audit.run()
    known_passes = {"G01", "G03", "G04", "G06", "G07", "G08", "G09"}
    unsupported = {
        "control": {"G08"},
        "flip": {"G02", "G10"},
        "missing": known_passes,
        "reverse": {f"G{n:02}" for n in range(3, 11)},
        "timeout": set(),
        "duplicate": known_passes,
    }
    keys = {(case.id, t.mode) for case in report.cases for t in case.trials}
    for summary in report.summaries:
        assert len(summary.results) == len(keys) == 60
        assert {(r.id, r.mode) for r in summary.results} == keys
        for r in summary.results:
            if r.mode == "control":
                assert r.detected is None
            else:
                assert r.detected is (summary.method == "evidence" or r.mode == "timeout")
            assert r.unsupported is (summary.method == "calls" and r.id in unsupported[r.mode])


def test_recompute_for_a_silent_duplicate_regression(monkeypatch):
    original = audit.challenge

    def changed(record, mode):
        trial = original(record, mode)
        if mode == "duplicate":
            # Suppress the warning while keeping the subject, verdict and counts identical.
            grade = trial.evidence.model_copy(update={"signal": "none"})
            return trial.model_copy(update={"evidence": grade})
        return trial

    monkeypatch.setattr(audit, "challenge", changed)
    calls, evidence = audit.run().summaries
    assert calls.stats.detected == 10
    assert evidence.stats.detected == 40 and evidence.stats.unsupported == 0
    assert evidence.stats.meets_target is False
    assert all(r.detected is False for r in evidence.results if r.mode == "duplicate")
