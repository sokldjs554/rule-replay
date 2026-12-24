"""Check fixed paired evidence against individual requests, independent of the lab counters."""

from collections import Counter

import pytest

from rule_replay.experiments import boundary_trial, switch_report, switch_trial
from rule_replay.experiments.model_switch import audit_switch
from rule_replay.experiments.switch_inputs import Match

PATH = "/v1/experiments/model-switch"


def test_fixed_comparison_and_public_api(client):
    report = switch_report.report()
    rows = report.comparisons
    assert len(rows) == 16
    assert report.audit.decision == "no_gain"
    assert report.release_evidence is report.audit.release_evidence is False
    assert report.audit.gained == report.audit.lost == report.audit.missing == 0
    assert client.get(PATH).json() == report.model_dump(mode="json")
    assert client.post(PATH).status_code == 405
    for pair in rows:
        assert pair.reference.conflict is pair.challenger.conflict is None
    requests = [
        (getattr(row.reference, side), getattr(row.challenger, side), truth)
        for row in rows
        for side, truth in (("inside", "승인"), ("outside", "거절"))
    ]
    assert len(requests) == 32
    assert all(a.candidate == b.candidate == truth for a, b, truth in requests)
    changed = [(a, b, truth) for a, b, truth in requests if a.original != b.original]
    assert len(changed) == 23
    assert (
        sum(a.shadow == b.shadow == truth for a, b, truth in changed)
        == report.audit.by_shadow
        == 16
    )
    assert sum(a.shadow != b.shadow for a, b, _ in changed) == report.audit.by_final == 7
    assert sum(a.called for a, _, _ in requests) == report.audit.reference_retries == 1
    assert sum(b.called for _, b, _ in requests) == report.audit.challenger_retries == 10
    assert [r.seconds for r in rows if r.challenger.inside.reply == "거절"] == [
        59,
        120,
        300,
        900,
        1800,
        3599,
        10800,
    ]


@pytest.mark.parametrize(
    "stage,field,expected",
    [
        ("raw", "original", (1, 2, 5, 8, 12, 0)),
        ("shadow", "shadow", (9, 7, 0, 0, 0, 0)),
        ("final", "candidate", (16, 0, 0, 0, 0, 0)),
    ],
)
def test_stage_totals_and_unsafe(stage, field, expected):
    result = switch_report.report()
    table = getattr(result.audit, stage)
    assert (
        table.both,
        table.reference_only,
        table.challenger_only,
        table.neither,
        table.reference_unsafe,
        table.challenger_unsafe,
    ) == expected
    for model, only, unsafe in (
        ("reference", table.reference_only, table.reference_unsafe),
        ("challenger", table.challenger_only, table.challenger_unsafe),
    ):
        values = Counter(
            (getattr(p.inside, field), getattr(p.outside, field))
            for p in (getattr(row, model) for row in result.comparisons)
        )
        assert values["승인", "거절"] == table.both + only
        assert sum(n for (_, late), n in values.items() if late == "승인") == unsafe


def test_swap_models_and_reorder_margins(monkeypatch):
    rows = switch_trial.replay()
    result = switch_report.report()
    monkeypatch.setattr(switch_trial, "replay", lambda: rows[::-1])
    assert switch_report.report() == result
    swapped = tuple(Match(r.challenger, r.reference) for r in rows)
    a, b = result.audit, audit_switch(swapped)
    for left, right in zip((a.raw, a.shadow, a.final), (b.raw, b.shadow, b.final), strict=True):
        assert left.both == right.both and left.neither == right.neither
        assert left.reference_only == right.challenger_only
        assert left.challenger_only == right.reference_only
        assert left.reference_unsafe == right.challenger_unsafe
    assert b.reference_retries == a.challenger_retries
    assert (a.by_shadow, a.by_final) == (b.by_shadow, b.by_final)
    monkeypatch.setattr(switch_trial, "replay", lambda: swapped)
    with pytest.raises(ValueError):
        switch_report.report()


@pytest.mark.parametrize("module", [boundary_trial, switch_trial, switch_report])
def test_fail_closed_on_changed_evidence(client, monkeypatch, module):
    monkeypatch.setattr(module, "FINGERPRINT", "wrong")
    response = client.get(PATH)
    assert response.status_code == 503
    assert set(response.json()) == {"detail"}
