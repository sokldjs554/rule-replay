"""Public backfill evidence, synthetic gate isolation and independent recomputation."""

import re
from dataclasses import replace

import pytest

from rule_replay.experiments import handoff_backfill_report as report
from rule_replay.experiments import handoff_backfill_trial as trial
from rule_replay.experiments.handoff_backfill import restore_gap
from rule_replay.experiments.handoff_closure import summarize_closures
from rule_replay.experiments.handoff_closure_inputs import Outcome
from rule_replay.experiments.handoff_closure_trial import review

PATH = "/v1/experiments/return-handoff-backfill"


@pytest.fixture(scope="module")
def batches():
    return trial.replay()


@pytest.fixture(scope="module")
def published(batches):
    return report.project(batches)


def test_read_only_and_anonymous(client, published):
    response = client.get(PATH)
    assert response.status_code == 200
    assert response.json() == published.model_dump(mode="json")
    assert published.release_evidence is False
    assert client.post(PATH).status_code == 405
    assert not re.search("[a-f0-9]{64}", response.text)
    for name in (
        "incident",
        "owner",
        "intent",
        "key",
        "binding",
        "ticket",
        "evidence",
        "proof",
        "roster",
    ):
        assert f'"{name}"' not in response.text


def test_event_level_accounting(batches, published):
    for batch, run in zip(batches, published.runs, strict=True):
        assert run.model == batch.source.model
        assert tuple(g.condition for g in run.groups) == trial.CONDITIONS
        for group in run.groups:
            outcomes = []
            requests = []
            reads = []
            for case in batch.groups[group.condition]:
                sample, patch = case.sample, case.response
                history = sample.history
                incident = history.event.incident

                def fetch(key, seqs, response=patch, expected=incident, log=requests):
                    assert key == expected and seqs == (2,)
                    log.append(key)
                    return response

                def read(key=incident, proof=sample.proof, log=reads):
                    log.append(key)
                    return proof

                finding = restore_gap(history, 1, fetch, read)
                outcomes.append(Outcome(incident, sample.claimed, finding.status))
                if sample.scenario == "lost-rollback":
                    t = group.trace
                    assert t.finding == finding
                    assert t.claimed == sample.claimed and t.late_writes == sample.late_writes
                    assert t.through == history.through
                    assert t.requested == ((2,) if patch else ())
                    assert t.source_through == (patch.through if patch else None)
                    for public, raw in (
                        (t.deliveries, history.updates),
                        (t.returned, patch.updates if patch else ()),
                    ):
                        assert [(d.seq, d.action) for d in public] == [
                            (u.seq, u.notice.action) for u in raw
                        ]
            assert group.fetches == len(requests) == len(set(requests))
            assert group.reads == len(reads) == len(set(reads))
            assert group.summary == summarize_closures(batch.source.roster, tuple(outcomes))
            assert group.decision == review(batch.source, group.summary)


def test_same_patch_different_head_or_ledger(published):
    for run in published.runs:
        n = run.orders
        base, stable, moved, missing, hold, empty = run.groups
        assert base.summary.pending == n * 7 and base.fetches == base.reads == 0
        assert (
            stable.trace.returned
            == moved.trace.returned
            == empty.trace.returned
            == hold.trace.returned
        )
        assert stable.trace.source_through == 3 and moved.trace.source_through == 4
        assert stable.summary.resolved == stable.reads == n
        assert moved.reads == missing.reads == hold.reads == 0
        assert moved.summary.unknown == missing.summary.unknown == n
        assert hold.summary.pending == n * 7
        assert empty.summary.disputed == empty.reads == n
        for g in run.groups:
            block = g.condition in ("moved", "empty")
            assert g.decision.status == ("block" if block else "hold")
            assert g.summary.unsupported == (n if block else 0)
            assert ("false_completion" in g.decision.reasons) == block
            assert {"incomplete", "sample", "policy", "interval", "approval"} <= set(
                g.decision.reasons
            )


def test_withhold_mutated_archive(batches):
    small, large = batches
    rows = small.groups["stable"]
    for changed in (
        rows[:-1],
        rows[::-1],
        tuple(
            replace(c, response=replace(c.response, through=4)) if c.response else c for c in rows
        ),
    ):
        with pytest.raises(ValueError, match="고정"):
            report.project((replace(small, groups=small.groups | {"stable": changed}), large))


@pytest.mark.parametrize("key", ["INPUTS", "FINGERPRINT"])
def test_fail_closed(client, monkeypatch, batches, key):
    monkeypatch.setattr(trial, "replay", lambda: batches)
    monkeypatch.setattr(report, key, "bad")
    response = client.get(PATH)
    assert response.status_code == 503
    assert response.json() == {"detail": "누락 보고 복원 기록을 검증할 수 없습니다."}
