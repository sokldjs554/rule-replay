"""Read-only history verification and isolation of counterfactual releases."""

import re
from dataclasses import replace

import pytest

from rule_replay.experiments import handoff_closure_report as report
from rule_replay.experiments import handoff_closure_trial as trial
from rule_replay.experiments.handoff_closure import resolve_history, summarize_closures
from rule_replay.experiments.handoff_closure_inputs import Outcome

PATH = "/v1/experiments/return-handoff-closure"


@pytest.fixture(scope="module")
def batches():
    return trial.replay()


@pytest.fixture(scope="module")
def published(batches):
    return report.project(batches)


def test_only_synthetic_paths(client, published):
    response = client.get(PATH)
    assert response.status_code == 200
    assert response.json() == published.model_dump(mode="json")
    assert client.post(PATH).status_code == 405
    assert published.release_evidence is False
    assert not re.search("[a-f0-9]{64}", response.text)
    for field in (
        "incident",
        "key",
        "ticket",
        "owner",
        "binding",
        "evidence",
        "proof",
        "roster",
        "intent",
    ):
        assert f'"{field}"' not in response.text


def test_all_observations_and_reads(published, batches):
    for run, batch in zip(published.runs, batches, strict=True):
        assert run.model == batch.model
        assert tuple(g.condition for g in run.groups) == trial.CONDITIONS
        for g in run.groups:
            samples = batch.groups[g.condition]
            paths = {p.scenario: p for p in g.paths}
            assert len(paths) == len(g.paths) == 7
            outcomes = []
            for sample in samples:
                p = paths[sample.scenario]
                history = sample.history
                assert p.through == history.through
                assert [(d.seq, d.action) for d in p.deliveries] == [
                    (u.seq, u.notice.action) for u in history.updates
                ]
                assert p.claimed == sample.claimed
                assert p.late_writes == sample.late_writes
                actual = resolve_history(history, lambda value=sample.proof: value)
                assert actual == p.finding
                outcomes.append(Outcome(history.event.incident, sample.claimed, actual.status))
            assert g.summary == summarize_closures(batch.roster, tuple(outcomes))
            assert g.decision == trial.review(batch, g.summary)
            assert g.reads == sum(p.reads for p in g.paths) * batch.orders
            assert g.claims == sum(s.claimed for s in samples)
            assert g.deliveries == sum(len(s.history.updates) for s in samples)


def test_reopening_blocks_even_if_ledger_matches(published):
    for run in published.runs:
        base, late, reopened, gap, conflict, reported = run.groups
        assert base.summary.pending == 7 * run.orders and base.summary.resolved == 0
        assert late.summary.resolved == late.reads == run.orders
        assert late.paths[0].late_writes == reopened.paths[0].late_writes == 1
        assert reopened.paths[0].finding.reason == "hold"
        assert reopened.reads == gap.reads == conflict.reads == 0
        assert gap.summary.unknown == conflict.summary.disputed == run.orders
        assert reopened.summary.unsupported == run.orders
        assert reported.summary.unsupported == 7 * run.orders
        assert reported.reads == 6 * run.orders
        for g in run.groups:
            block = g.condition in ("reported", "reopened")
            assert g.decision.status == ("block" if block else "hold")
            assert ("false_completion" in g.decision.reasons) == block
            assert {"incomplete", "sample", "interval", "policy", "approval"} <= set(
                g.decision.reasons
            )


def test_refuse_changed_history_even_when_finding_is_unchanged(batches):
    small, large = batches
    rows = small.groups["late"]
    sample = rows[-1]
    updates = sample.history.updates
    shifted = replace(sample.history, updates=(updates[1], updates[0], updates[2]))
    assert resolve_history(shifted, lambda: sample.proof) == resolve_history(
        sample.history, lambda: sample.proof
    )
    edited = (*rows[:-1], replace(sample, history=shifted))
    for changed in (
        edited,
        rows[:-1],
        (*rows[:-1], rows[0]),
        (*rows[:-1], replace(sample, claimed=False)),
    ):
        with pytest.raises(ValueError):
            report.project((replace(small, groups=small.groups | {"late": changed}), large))


@pytest.mark.parametrize("key", ["INPUTS", "FINGERPRINT"])
def test_fail_closed(client, monkeypatch, batches, key):
    monkeypatch.setattr(trial, "replay", lambda: batches)
    monkeypatch.setattr(report, key, "invalid")
    response = client.get(PATH)
    assert response.status_code == 503
    assert response.json() == {"detail": "이관 종결 기록을 검증할 수 없습니다."}
