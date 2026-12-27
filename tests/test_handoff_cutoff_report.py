"""Compare the public cohort with raw logical read times and the simulated gate."""

import re
from dataclasses import replace

import pytest

from rule_replay.experiments import handoff_cutoff_report as report
from rule_replay.experiments import handoff_cutoff_trial as trial

PATH = "/v1/experiments/return-handoff-cutoff"


@pytest.fixture(scope="module")
def run():
    return trial.replay()


@pytest.fixture(scope="module")
def published(run):
    return report.project(run)


def test_read_only_aggregate(client, published):
    response = client.get(PATH)
    assert response.status_code == 200
    assert response.json() == published.model_dump(mode="json")
    assert published.release_evidence is False
    assert client.post(PATH).status_code == 405
    assert not re.search("[a-f0-9]{64}", response.text)
    for key in (
        "incident",
        "binding",
        "owner",
        "key",
        "roster",
        "guard",
        "ticket",
        "evidence",
        "proof",
        "rows",
    ):
        assert f'"{key}"' not in response.text


def test_review_counts_and_reasons(published):
    assert tuple(g.condition for g in published.groups) == (
        "stable",
        "expired",
        "split",
        "late",
        "aba",
        "revised",
        "missing",
    )
    for group, expected in zip(
        published.groups, [(0, 0), (1, 10), (1, 10), (0, 1), (1, 0), (0, 1), (1, 0)], strict=True
    ):
        assert tuple(r.model for r in group.reviews) == ("0.5B", "1.5B")
        for view, count, n in zip(group.reviews, expected, (1, 10), strict=True):
            s = view.summary
            assert s.cases == 7 * n and s.pending == 6 * n and not s.complete
            assert len(view.windows) == n
            assert s.unsupported == count == s.disputed + s.unknown
            assert s.resolved == n - count
            assert view.decision.status == ("block" if count else "hold")
            assert ("false_completion" in view.decision.reasons) == bool(count)
            assert "approval" in view.decision.reasons


def test_exact_intervals_by_enumeration(run, published):
    # Independent finite oracle over actual read times, including the single-tick boundary.
    for g in published.groups:
        schedule = run.schedules[g.condition]
        assert g.cutoff == schedule.cutoff
        windows = [w for review in g.reviews for w in review.windows]
        rows = {r.incident: r for r in schedule.rows}
        common = set(range(1, 50))
        for i, (guard, w) in enumerate(zip(run.guards, windows, strict=True)):
            row = rows[guard.ticket.incident]
            fault = {
                ("aba", 0): "unstable",
                ("missing", 0): "missing",
                ("revised", 10): "ledger_changed",
            }.get((g.condition, i))
            if fault:
                assert w.start is w.end is None and w.finding.reason == fault
                common.clear()
                continue
            ticks = {
                t
                for t in range(1, 50)
                if row.first.head_at < t < row.last.head_at
                and row.first.order_at < t < row.last.order_at
            }
            assert set(range(w.start, w.end + 1)) == ticks
            assert w.finding.reason == ("closed" if g.cutoff in ticks else "outside")
            common &= ticks
        assert (g.start, g.end) == ((min(common), max(common)) if common else (None, None))


def test_same_scans_with_later_review(published):
    stable, expired, split, late = published.groups[:4]
    assert stable.start == stable.end == expired.start == expired.end == 23
    assert (stable.cutoff, expired.cutoff) == (23, 46)
    assert split.start is split.end is None and all(
        w.start for r in split.reviews for w in r.windows
    )
    assert late.start == late.end == 24 and late.cutoff == 21


def test_reject_modified_timing_or_roster(run):
    s = run.schedules["stable"]
    for changed in (replace(s, cutoff=s.cutoff + 1), replace(s, rows=s.rows[:-1])):
        with pytest.raises(ValueError, match="기록"):
            report.project(replace(run, schedules={**run.schedules, "stable": changed}))
    with pytest.raises(ValueError, match="기록"):
        report.project(replace(run, guards=run.guards[::-1]))


@pytest.mark.parametrize("key", ["OBSERVATIONS", "FINGERPRINT"])
def test_withhold_unverified_report(client, run, monkeypatch, key):
    monkeypatch.setattr(trial, "replay", lambda: run)
    monkeypatch.setattr(report, key, "invalid")
    response = client.get(PATH)
    assert response.status_code == 503
    assert response.json() == {"detail": "심사 시각 대조 기록을 검증할 수 없습니다."}


def test_no_fallback_to_reference(run, monkeypatch):
    monkeypatch.setattr(report, "audit_cutoff", lambda *_: None)
    with pytest.raises(ValueError, match="심사 시각"):
        report.project(run)
