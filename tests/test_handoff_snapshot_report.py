"""Cross-check aggregate snapshot evidence, gate outcomes and withholding."""

import re
from dataclasses import replace

import pytest

from rule_replay.experiments import handoff_snapshot_report as report
from rule_replay.experiments import handoff_snapshot_trial as trial
from rule_replay.experiments.handoff_closure_inputs import Finding

PATH = "/v1/experiments/return-handoff-snapshot"


@pytest.fixture(scope="module")
def batches():
    return trial.replay()


@pytest.fixture(scope="module")
def published(batches):
    return report.project(batches)


def test_public_report_only(client, published):
    response = client.get(PATH)
    assert response.status_code == 200
    assert response.json() == published.model_dump(mode="json")
    assert published.release_evidence is False
    assert client.post(PATH).status_code == 405
    assert not re.search("[a-f0-9]{64}", response.text)
    for name in (
        "incident",
        "binding",
        "owner",
        "key",
        "roster",
        "guard",
        "ticket",
        "evidence",
        "proofs",
        "latest",
    ):
        assert f'"{name}"' not in response.text


def test_public_read_counts_and_common_path(batches, published):
    for batch, run in zip(batches, published.runs, strict=True):
        assert batch.source.model == run.model and batch.source.orders == run.orders
        assert tuple(g.condition for g in run.groups) == tuple(batch.groups)
        for group in run.groups:
            cases = batch.groups[group.condition]
            assert group.ticket_reads == sum(len(c.heads) for c in cases)
            assert group.order_reads == sum(len(c.proofs) for c in cases)
            assert group.markers == sum(c.heads[-1].closed_at is not None for c in cases)
            assert group.markers == group.summary.resolved + group.summary.unsupported
            assert group.summary.cases == len(batch.source.roster)
            assert (group.path is None) == (group.condition == "base")
            path = group.path
            for c in cases:
                assert path.stamps == tuple(h.stamp for h in c.heads)
                assert path.through == tuple(h.through for h in c.heads)
                assert path.closed_at == tuple(h.closed_at for h in c.heads)
                assert path.revision_deltas == tuple(
                    p.state.revision - c.guard.revision for p in c.proofs
                )
                assert path.finding == trial.inspect(c, group.condition, report.audit_snapshot)


def test_moving_windows_and_gate(published):
    for run in published.runs:
        groups = {g.condition: g for g in run.groups}
        assert groups["base"].summary.pending == 7 * run.orders
        assert {k for k, g in groups.items() if g.decision.status == "block"} == {
            "aba",
            "busy",
            "stale",
        }
        for k in ("stable", "settled"):
            assert groups[k].summary.resolved == run.orders
            assert groups[k].decision.status == "hold"
        aba = groups["aba"].path
        assert aba.stamps == (1, 3, 3) and aba.closed_at == (3, 3, 3)
        assert aba.revision_deltas == (0, 1) and aba.finding == Finding(
            "disputed", "ledger_changed"
        )
        assert groups["busy"].path.finding == Finding("unknown", "unstable")
        assert (
            groups["skew"].path.finding
            == groups["stale"].path.finding
            == Finding("unknown", "source_changed")
        )
        assert groups["skew"].summary.unsupported == 0
        assert groups["stale"].summary.unsupported == run.orders


def test_reject_altered_observations(batches):
    small, large = batches
    case = small.groups["aba"][0]
    for changed in (
        replace(case, heads=case.heads[::-1]),
        replace(case, proofs=case.proofs[:1]),
        replace(case, guard=replace(case.guard, revision=1 + case.guard.revision)),
    ):
        with pytest.raises(ValueError, match="기록"):
            report.project((replace(small, groups={**small.groups, "aba": (changed,)}), large))


@pytest.mark.parametrize("key", ["OBSERVATIONS", "FINGERPRINT"])
def test_unverified_evidence_is_unavailable(client, batches, monkeypatch, key):
    monkeypatch.setattr(trial, "replay", lambda: batches)
    monkeypatch.setattr(report, key, "invalid")
    response = client.get(PATH)
    assert response.status_code == 503
    assert response.json() == {"detail": "시점 대조 기록을 검증할 수 없습니다."}


def test_no_publish_if_audit_skips_reads(batches, monkeypatch):
    monkeypatch.setattr(report, "audit_snapshot", lambda *_: Finding("resolved", "closed"))
    with pytest.raises(ValueError, match="조회"):
        report.project(batches)
