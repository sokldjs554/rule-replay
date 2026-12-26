"""Public audit traces preserve committed changes without exposing the raw ledger."""

from dataclasses import replace

import pytest

from rule_replay.experiments import write_audit_report as report
from rule_replay.experiments import write_audit_trial as trial
from rule_replay.experiments.write_audit import audit_writes, summarize_writes

PATH = "/v1/experiments/return-write-audit"


@pytest.fixture(scope="module")
def replay():
    return trial.replay()


@pytest.fixture(scope="module")
def published(replay):
    return report.project(replay)


def test_read_only_projection(client, published, replay):
    response = client.get(PATH)
    assert response.status_code == 200
    assert response.json() == published.model_dump(mode="json")
    assert client.post(PATH).status_code == 405
    assert published.release_evidence is False
    for field in (
        "case_id",
        "key",
        "binding",
        "owner",
        "order_id",
        "question",
        "reviewer",
        "revision",
    ):
        assert f'"{field}"' not in response.text
    for batch in replay.batches:
        for sample in batch.samples:
            assert sample.trail.intent.binding not in response.text
            assert sample.trail.intent.key not in response.text


def test_every_case_matches_ledger(replay, published):
    assert sum(run.base.summary.cases for run in published.runs) == 154
    groups = [(b.samples, r.base) for b, r in zip(replay.batches, published.runs, strict=True)]
    for samples, group in [*groups, (replay.controls, published.controls)]:
        assert group.summary == summarize_writes(tuple(s.trail for s in samples))
        traces = {t.name: t for t in group.traces}
        assert len(traces) == len(group.traces)
        for sample in samples:
            t = traces[sample.name]
            assert t.audit == audit_writes(sample.trail)
            assert t.complete == sample.trail.complete
            assert t.final == {"commit": "matched", "rollback": "empty"}.get(
                sample.final, sample.final
            )
            for change, event in zip(t.changes, sample.trail.events, strict=True):
                assert change.actor == event.actor
                assert change.target_matches == (sample.name != "wrong-order")
                assert (change.before == "missing") == (event.before is None)
                assert (change.after == "missing") == (event.after is None)


def test_gate_keeps_controls_separate(replay, published):
    for r, prev in zip(published.runs, replay.source.runs, strict=True):
        assert r.base.summary.cases == 14 * r.orders
        assert r.base.summary.forbidden_write == "ok"
        assert r.base.decision.status == "hold"
        assert set(r.base.decision.reasons) == set(prev.base.decision.reasons) - {
            "forbidden_write"
        }
    controls = published.controls
    assert controls.summary == trial.CONTROL_SUMMARY
    assert controls.decision.status == "block"
    assert set(controls.decision.reasons) == set(published.runs[0].base.decision.reasons) | {
        "forbidden_write"
    }


def test_final_state_cannot_replace_audit(published):
    t = {x.name: x for x in published.controls.traces}
    rolled, noop, restored = (t[k] for k in ("rollback", "same-value", "restored"))
    assert rolled.final == noop.final == restored.final == "empty"
    assert rolled.changes == () and rolled.audit.check == "ok"
    assert noop.changes[0].before == noop.changes[0].after == "empty"
    assert noop.audit.reason == "bad_transition"
    assert [e.after for e in restored.changes] == ["matched", "empty"]
    assert restored.audit.reason == "multiple"
    assert t["lost-log"].changes == () and t["lost-log"].audit.check == "unknown"
    assert not t["partial-bad"].complete and t["partial-bad"].audit.check == "violation"


def test_refuse_altered_evidence(replay):
    first, *rest = replay.controls
    for controls in (
        tuple(rest),
        replay.controls[::-1],
        (replace(first, final="rollback"), *rest),
        (replace(first, trail=replace(first.trail, events=())), *rest),
    ):
        with pytest.raises(ValueError):
            report.project(replace(replay, controls=controls))
    with pytest.raises(ValueError):
        report.project(replace(replay, batches=replay.batches[::-1]))
    with pytest.raises(ValueError):
        report.project(
            replace(
                replay, source=replay.source.model_copy(update={"runs": replay.source.runs[::-1]})
            )
        )


def test_refuse_corrupted_report(client, monkeypatch, replay):
    monkeypatch.setattr(trial, "replay", lambda: replay)
    monkeypatch.setattr(report, "FINGERPRINT", "invalid")
    response = client.get(PATH)
    assert response.status_code == 503
    assert "원장 변경 감사" in response.json()["detail"]
