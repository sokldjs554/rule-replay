"""Check the public projection independently of the submitted counters."""

from dataclasses import replace
from fractions import Fraction

import pytest

from rule_replay.experiments import boundary, boundary_report, boundary_trial

PATH = "/v1/experiments/return-boundary"


def test_stage_attribution_and_api(client):
    result = boundary_report.report()
    rows = result.comparisons
    assert len(rows) == 16
    assert [r.seconds for r in rows if r.observed.inside.called] == [15]
    retry = next(r.observed.inside for r in rows if r.seconds == 15)
    assert (retry.original, retry.reply, retry.shadow) == ("거절", "승인", "승인")
    assert [r.seconds for r in rows if r.observed.outside.original == "거절"] == [
        6,
        15,
        300,
        10800,
    ]
    assert (
        sum(
            r.observed.inside.original == "승인" and r.observed.outside.original == "거절"
            for r in rows
        )
        == 3
    )
    for row in rows:
        a, b = row.observed, row.injected
        assert a.conflict is None and b.conflict == "검토"
        assert (a.inside.shadow, b.inside.shadow) == ("승인", "검토")
        for pair in (a, b):
            assert pair.outside.shadow == pair.outside.candidate == "거절"
            assert pair.inside.candidate == "승인"
    a, b = result.audit.observed, result.audit.injected
    assert (a.before, a.after, a.raw_unsafe, a.recovery_rate) == (16, 16, 12, None)
    assert (b.before, b.after, b.raw_unsafe, b.recovery_rate) == (0, 16, 16, Fraction(1))
    assert result.audit.decision == "insufficient"
    assert result.release_evidence is result.audit.release_evidence is False
    public = client.get(PATH).json()
    assert public == result.model_dump(mode="json")
    assert public["audit"]["observed"]["recovery_rate"] is None
    assert public["audit"]["injected"]["recovery_rate"] == "1"
    assert client.post(PATH).status_code == 405


def test_each_control_can_veto_an_otherwise_clean_batch():
    rows = boundary_trial.replay()
    for i, row in enumerate(rows):
        if row.arm != "injected":
            continue
        changed = (*rows[:i], replace(row, conflict="승인"), *rows[i + 1 :])
        audit = boundary.audit_boundary(changed)
        assert audit.injected.conflict_failed == 1
        assert audit.observed.opportunities == 0
        assert audit.decision == "stop"


def test_response_is_stable_for_shuffled_input(monkeypatch):
    rows = boundary_trial.replay()
    expected = boundary_report.report()
    monkeypatch.setattr(boundary_trial, "replay", lambda: rows[::-1])
    assert boundary_report.report() == expected


@pytest.mark.parametrize("module", [boundary_report, boundary_trial])
def test_changed_record_or_projection_is_unavailable(client, monkeypatch, module):
    monkeypatch.setattr(module, "FINGERPRINT", "invalid")
    response = client.get(PATH)
    assert response.status_code == 503
    assert set(response.json()) == {"detail"}
