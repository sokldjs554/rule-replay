"""Keep synthetic approvals separate from the unchanged handoff population."""

import re
from collections import Counter
from dataclasses import replace

import pytest

from rule_replay.experiments import handoff_promotion_report as report
from rule_replay.experiments import handoff_promotion_trial as trial

PATH = "/v1/experiments/return-handoff-promotion"


@pytest.fixture(scope="module")
def cases():
    return trial.scenarios()


@pytest.fixture(scope="module")
def published(cases):
    return report.project(cases)


def test_only_read_only_counts(client, published):
    response = client.get(PATH)
    assert response.status_code == 200
    assert response.json() == published.model_dump(mode="json")
    assert published.release_evidence is False
    assert client.post(PATH).status_code == 405
    assert not re.search("[a-f0-9]{64}", response.text)
    for key in ("incident", "roster", "author", "reviewer", "bundle", "approval", "rows", "key"):
        assert f'"{key}":' not in response.text


def test_no_promotion_for_pending_handoffs(published):
    rows = published.observed
    assert Counter(r.decision.status for r in rows) == {"hold": 6, "block": 8}
    assert Counter((r.cohort, r.cases, r.claims) for r in rows) == {
        ("0.5B", 7, 1): 7,
        ("1.5B", 70, 10): 7,
    }
    for r in rows:
        assert "approval" in r.decision.reasons and "incomplete" in r.decision.reasons
        assert (r.outcome, r.calls, r.writes, r.revision, r.percent) == ("denied", 0, 0, 1, 0)


def test_synthetic_control_register(published):
    rows = published.controls
    assert len(rows) == 12
    assert all(r.cohort == "control" and r.cases == r.claims == 11 for r in rows)
    assert {r.condition: r.decision.status for r in rows if r.outcome == "denied"} == {
        "no_approval": "hold",
        "self": "block",
        "new_generation": "block",
        "expired": "expired",
        "old_bundle": "block",
        "outside": "block",
    }
    assert all(r.calls == r.writes == r.percent == 0 for r in rows if r.outcome == "denied")
    assert all(r.calls == 1 for r in rows if r.decision.status == "pass")
    assert {
        r.condition: (r.outcome, r.writes, r.revision, r.percent)
        for r in rows
        if r.decision.status == "pass"
    } == {
        "ready": ("applied", 1, 2, 5),
        "revoked": ("conflict", 0, 2, 0),
        "deadline": ("conflict", 0, 1, 0),
        "peer": ("conflict", 0, 2, 5),
        "lost_commit": ("unknown", 1, 2, 5),
        "lost_rollback": ("unknown", 0, 1, 0),
    }


def test_reject_mixed_population(cases):
    altered = replace(cases[-1], cohort="0.5B")
    with pytest.raises(ValueError, match="입력"):
        report.project((*cases[:-1], altered))


@pytest.mark.parametrize("fault", ["OBSERVATIONS", "FINGERPRINT", "promote_once"])
def test_do_not_publish_unverified_state(client, cases, monkeypatch, fault):
    monkeypatch.setattr(trial, "scenarios", lambda: cases)
    monkeypatch.setattr(report, fault, (lambda *_: None) if fault == "promote_once" else "invalid")
    response = client.get(PATH)
    assert response.status_code == 503
    assert response.json() == {"detail": "카나리 전환 기록을 검증할 수 없습니다."}
