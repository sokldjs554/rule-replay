from dataclasses import asdict
from itertools import product
from typing import get_args

import pytest
from sqlalchemy import func, select

from rule_replay import db
from rule_replay.experiments import followup_report, rollout
from rule_replay.experiments.followup import classify_window, plan_followup
from rule_replay.experiments.followup_inputs import (
    MAX_EXTRA,
    MIN_WINDOWS,
    Tail,
    checkpoints,
    simulate,
)

URL = "/v1/experiments/rollout-followup"


def test_recorded_signals_and_decisions_match_the_5_percent_checkpoint():
    points = checkpoints()
    checked = 0
    for trial in rollout.report().capture.rows:
        key = f"{trial.scenario}-{trial.number:02}"
        if key not in points:
            continue
        point = points[key]
        saved = [e.window for e in trial.events if e.window][:MIN_WINDOWS]
        for reading, window in zip(point.history, saved, strict=True):
            assert (classify_window(reading) != "steady") == window.degraded
            checked += 1
        assert (
            plan_followup(simulate(point)).action in ("recheck", "probe_gap")
        ) == point.original_ready
    assert checked == 240


@pytest.mark.parametrize("tail", get_args(Tail))
def test_all_checkpoint_budget_pairs(tail):
    for (case, point), budget in product(checkpoints().items(), range(MAX_EXTRA + 1)):
        plan = plan_followup(simulate(point, tail, budget))
        ready = "recheck" if point.goal == "normal" else "probe_gap"
        if point.original_ready:
            expected = (ready, 6)
        elif not budget:
            expected = ("hold", 6)
        elif tail == "none":
            expected = ("observe", 6)
        elif tail == "steady":
            expected = (ready, 7)
        elif tail == "rebuild":
            expected = (ready if budget == 7 else "hold", 6 + budget)
        elif tail == "missing":
            expected = ("hold" if budget == 1 else "observe", 7)
        else:
            expected = ("rollback", 7)
        assert (plan.action, plan.slot) == expected, (case, tail, budget)


def test_simulation_cannot_modify_the_capture_or_write_releases(client, engine):
    def count():
        with engine.connect() as conn:
            return conn.scalar(select(func.count()).select_from(db.release_events))

    before = count()
    original = rollout.report().model_dump_json()
    for budget, action in [(0, "hold"), (6, "hold"), (7, "probe_gap")]:
        response = client.get(URL, params={"case": "gap-16", "tail": "rebuild", "budget": budget})
        result = response.raise_for_status().json()
        assert result["digest"] == rollout.report().capture.digest
        assert result["release_evidence"] is False
        assert result["recorded"]["original_verdict"] == "incomplete"
        assert result["recorded"]["original_ready"] is False
        assert len(result["recorded"]["history"]) == 6
        assert len(result["hypothetical"]["consumed"]) == budget
        assert result["signals"][5:] == ["latency"] + (["missing"] + ["steady"] * 6)[:budget]
        assert result["plan"]["action"] == action
    assert client.post(URL).status_code == 405
    assert count() == before
    assert original == rollout.report().model_dump_json()


def test_stop_before_hypothetical_critical_if_already_ready(client):
    data = client.get(URL, params={"case": "normal-01", "tail": "critical"}).json()
    assert data["hypothetical"]["consumed"] == []
    assert data["plan"]["action"] == "recheck"
    assert len(data["signals"]) == data["plan"]["slot"] == 6


def test_default_does_not_invent_a_reading(client):
    data = client.get(URL, params={"case": "normal-04"}).json()
    assert data["hypothetical"] == {"tail": "none", "budget": 1, "consumed": []}
    assert data["plan"] == asdict(plan_followup(simulate(checkpoints()["normal-04"])))


@pytest.mark.parametrize(
    "query",
    [
        "",
        "case=gap-00",
        "case=normal-21",
        "case=incident-01",
        "case=normal-04&tail=actual",
        "case=gap-16&budget=-1",
        "case=gap-16&budget=8",
        "case=gap-16&budget=1.2",
        "case=normal-01&release_evidence=true",
    ],
)
def test_invalid_or_extra_selection(client, query):
    assert client.get(f"{URL}?{query}").status_code == 422


def test_missing_capture_fails_closed(client, monkeypatch):
    monkeypatch.setattr(followup_report, "checkpoints", lambda: {})
    assert client.get(URL, params={"case": "normal-04"}).status_code == 503
