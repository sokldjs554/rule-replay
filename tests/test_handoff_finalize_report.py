"""Verify public evidence against the observed SQL changes and independent roster counts."""

import os
import re
from dataclasses import replace

import pytest

from rule_replay.experiments import handoff_finalize_report as report
from rule_replay.experiments import handoff_finalize_trial as trial
from rule_replay.experiments import reconcile_pg
from rule_replay.experiments.handoff_finalize import finalize_once, verify_receipt
from rule_replay.experiments.handoff_finalize_inputs import Guard

PATH = "/v1/experiments/return-handoff-finalize"


@pytest.fixture(scope="module")
def runs():
    return trial.replay(finalize=finalize_once)


@pytest.fixture(scope="module")
def published(runs):
    return report.project(runs)


def test_public_report_only(client, published):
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
        "latest",
    ):
        assert f'"{name}"' not in response.text


def test_observed_receipts_and_calls(runs, published):
    for raw, public in zip(runs, published.runs, strict=True):
        assert raw.model == public.model and raw.orders == public.orders
        assert tuple(g.condition for g in public.groups) == tuple(trial.EXPECTED)
        for group, view in zip(raw.groups, public.groups, strict=True):
            assert group.decision == view.decision
            assert group.summary == view.summary
            assert group.condition == view.condition
            assert view.attempts == len(group.traces)
            assert view.worker_writes == sum(t.worker_writes for t in group.traces)
            assert view.peer_writes == sum(t.peer_writes for t in group.traces)
            assert view.lookups == sum(t.calls.count("lookup") for t in group.traces)
            assert view.markers == sum(t.observed.closed_at is not None for t in group.traces)
            assert view.markers == view.worker_writes + view.peer_writes
            assert view.markers == view.summary.resolved + view.summary.unsupported
            assert view.summary.cases == 7 * public.orders
            assert (view.path is None) == (view.condition == "base")
            for t in group.traces:
                start, end = t.initial, t.observed
                state = start.proof.state
                guard = Guard(
                    start.latest.ticket,
                    start.through,
                    start.proof.binding,
                    state.owner,
                    state.revision,
                )
                assert start.closed_at is None and start.latest.action == "recorded"
                assert view.path.finding == t.finding == verify_receipt(guard, end)
                assert view.path.requested_through == start.through
                assert view.path.through == end.through
                assert view.path.action == end.latest.action
                assert view.path.revision_delta == end.proof.state.revision - state.revision
                assert view.path.closed_at == end.closed_at
                assert view.path.reply_lost == (t.direct is None) == ("lookup" in t.calls)
                assert t.calls.count("close") == 1


def test_commit_rollback_and_reopen(published):
    for run in published.runs:
        n = run.orders
        base, steady, reopened, revised, peer, commit, rollback, reopen = run.groups
        assert base.attempts == base.markers == 0 and base.summary.pending == 7 * n
        assert steady.summary.resolved == peer.summary.resolved == commit.summary.resolved == n
        assert steady.worker_writes == peer.peer_writes == n
        assert peer.worker_writes == reopened.worker_writes == revised.worker_writes == 0
        assert revised.summary.disputed == reopened.summary.unknown == n
        assert commit.lookups == rollback.lookups == reopen.lookups == n
        assert rollback.markers == 0 and rollback.summary.pending == 7 * n
        assert reopen.path.closed_at == 3 and reopen.path.through == 4
        assert reopen.summary.unsupported == reopen.summary.unknown == n
        for group in run.groups:
            blocked = group.condition == "lost_reopen"
            assert group.decision.status == ("block" if blocked else "hold")
            assert ("false_completion" in group.decision.reasons) == blocked
            assert {"incomplete", "sample", "policy", "interval", "approval"} <= set(
                group.decision.reasons
            )


def test_rejects_changed_observations(runs):
    small, large = runs
    first = small.groups[-1].traces[0]
    for trace in (
        replace(first, observed=replace(first.observed, closed_at=4)),
        replace(first, worker_writes=0, peer_writes=1),
        replace(first, calls=first.calls[:-1]),
        replace(first, finding=None),
    ):
        group = replace(small.groups[-1], traces=(trace,))
        changed = replace(small, groups=(*small.groups[:-1], group))
        with pytest.raises(ValueError, match="검증 기록"):
            report.project((changed, large))


@pytest.mark.parametrize("key", ["OBSERVATIONS", "FINGERPRINT"])
def test_withhold_unverified_report(client, monkeypatch, runs, key):
    monkeypatch.setattr(trial, "replay", lambda **kwargs: runs)
    monkeypatch.setattr(report, key, "invalid")
    response = client.get(PATH)
    assert response.status_code == 503
    assert response.json() == {"detail": "조건부 종결 기록을 검증할 수 없습니다."}


def test_sqlite_postgres_match(runs, published):
    url = os.getenv("DATABASE_URL", "")
    if os.getenv("GITHUB_ACTIONS") == "true" and url.startswith("postgresql"):
        match = re.fullmatch(r"postgresql\+psycopg://ci@127\.0\.0\.1:(\d+)/replay_test", url)
        assert match, "Only the dedicated loopback CI service is allowed"
        with reconcile_pg.sandbox(int(match[1])) as pg:
            observed = trial.replay(pg, finalize_once)
            assert observed == runs
            assert report.project(observed) == published
    assert runs[0].cases + runs[1].cases == 77
