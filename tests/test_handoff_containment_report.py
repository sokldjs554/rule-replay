"""Keep the action, worker reply and independent rollback state distinct."""

import re
from collections import Counter
from dataclasses import replace

import pytest

from rule_replay.experiments import handoff_containment_report as report
from rule_replay.experiments import handoff_containment_trial as trial

PATH = "/v1/experiments/return-handoff-containment"


@pytest.fixture(scope="module")
def cases():
    return trial.scenarios()


@pytest.fixture(scope="module")
def rows(cases):
    return {row.condition: row for row in report.project(cases).controls}


def test_read_only_and_anonymous(client, cases):
    response = client.get(PATH)
    assert response.status_code == 200
    assert response.json() == report.project(cases).model_dump(mode="json")
    assert response.json()["release_evidence"] is False
    assert client.post(PATH).status_code == 405
    assert not re.search("[a-f0-9]{64}", response.text)
    for key in (
        "ticket",
        "operation",
        "binding",
        "reviewer",
        "bundle",
        "approval",
        "change",
        "receipt",
    ):
        assert f'"{key}":' not in response.text


def test_no_write_before_ownership_and_scope(rows):
    assert Counter((r.group, r.attempt.plan.action) for r in rows.values()) == {
        ("original", "restore"): 1,
        ("original", "review"): 17,
        ("monitor", "watch"): 6,
        ("monitor", "review"): 3,
        ("monitor", "restore"): 3,
        ("race", "restore"): 6,
    }
    for r in rows.values():
        if r.attempt.plan.action != "restore":
            assert r.calls == r.writes == 0 and r.attempt.outcome == "skipped" and not r.cleared
        else:
            assert r.calls == 1 and r.attempt.plan.slot == 8
    for key in ("foreign", "prior_revision", "contradiction", "peer", "back_to_five"):
        assert rows[key].attempt.plan.action == "review"


def test_arrival_order_and_trigger_precedence(rows):
    assert rows["reordered"].slots == (8, 7, 7)
    assert rows["first_trigger"].slots == (9, 7, 8)
    assert rows["first_trigger"].attempt.plan.reason == "degraded"
    assert rows["same_slot_trigger"].attempt.plan.reason == "critical"
    assert rows["exact_limits"].attempt.plan.action == "watch"
    assert rows["missing_arm"].attempt.plan.reason == "gap"


def test_race_and_lost_reply_are_not_inferred_from_last_percentage(rows):
    assert {
        r.condition: (
            r.attempt.outcome,
            r.writes,
            r.final.generation,
            r.final.revision,
            r.final.percent,
            r.cleared,
        )
        for r in rows.values()
        if r.group == "race"
    } == {
        "advanced": ("conflict", 0, 1, 3, 25, False),
        "cycled": ("conflict", 0, 1, 4, 5, False),
        "peer_restore": ("conflict", 0, 2, 3, 0, True),
        "receipt_lost": ("conflict", 0, 1, 2, 5, False),
        "lost_commit": ("unknown", 1, 2, 3, 0, True),
        "lost_rollback": ("unknown", 0, 1, 2, 5, False),
    }


def test_hidden_input_changes_are_detected(cases):
    case = cases[0]
    sample = replace(case.review.samples[0], operation="f" * 64)
    altered = replace(case, review=replace(case.review, samples=(sample,)))
    with pytest.raises(ValueError, match="관측 자료"):
        report.project((altered, *cases[1:]))
    with pytest.raises(ValueError, match="관측 자료"):
        report.project(cases[:-1])


@pytest.mark.parametrize("fault", ["OBSERVATIONS", "FINGERPRINT", "recover_once"])
def test_withhold_unverified_rollback(client, cases, monkeypatch, fault):
    monkeypatch.setattr(trial, "scenarios", lambda: cases)
    monkeypatch.setattr(report, fault, (lambda *_: None) if fault == "recover_once" else "invalid")
    response = client.get(PATH)
    assert response.status_code == 503
    assert response.json() == {"detail": "조건부 복구 기록을 검증할 수 없습니다."}
