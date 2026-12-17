from datetime import UTC, date, timedelta
from itertools import product

import pytest
from sqlalchemy import select

from rule_replay import db, store
from rule_replay.compare import sandbox
from rule_replay.experiments import transition
from rule_replay.policy.transition import Resolution, TransitionInput, resolve_transition

PATH = "/v1/experiments/transition"
ORDER = {"purchased_on": "2026-11-30", "requested_on": "2026-12-07"}


def test_all_288_combinations_of_dates_modes_and_independent_outcomes():
    # Columns represent the six ordered pairs of dates before, on or after the boundary.
    offsets = [(-2, -1), (-1, 0), (-1, 1), (0, 0), (0, 1), (1, 2)]
    modes = {
        "existing_orders": "BEENNN",
        "new_orders_only": "BOONNN",
        "unspecified": "BUUNNN",
    }
    single = {
        "B": ("old", "before_effective"),
        "E": ("new", "existing_orders"),
        "O": ("old", "new_orders_only"),
        "N": ("new", "new_order"),
    }
    values = ("승인", "거절", "검토", None)
    approve, deny = ("승인", "consensus"), ("거절", "consensus")
    conflict, review, missing = ("검토", "conflict"), ("검토", "needs_review"), ("검토", "missing")
    joint = [
        [approve, conflict, review, missing],
        [conflict, deny, review, missing],
        [review, review, review, missing],
        [missing] * 4,
    ]
    boundary = date(2032, 2, 29)
    for mode, index, i, j in product(modes, range(6), range(4), range(4)):
        purchase, request = offsets[index]
        case = TransitionInput(
            purchased_on=boundary + timedelta(days=purchase),
            requested_on=boundary + timedelta(days=request),
            effective_on=boundary,
            transition=mode,
            old=values[i],
            new=values[j],
        )
        code = modes[mode][index]
        if code == "U":
            candidates = ("old", "new")
            outcome, reason = joint[i][j]
        else:
            version, base = single[code]
            candidates = (version,)
            outcome, reason = [("승인", base), ("거절", base), review, missing][
                {"old": i, "new": j}[version]
            ]
        assert resolve_transition(case) == Resolution(outcome, candidates, reason), case


@pytest.mark.parametrize(
    "day, old, new, outcome, reason, tickets",
    [
        (7, "승인", "승인", "승인", "consensus", 1),
        (8, "거절", "승인", "검토", "conflict", 0),
        (14, "거절", "승인", "검토", "conflict", 0),
        (15, "거절", "거절", "거절", "consensus", 0),
    ],
)
def test_transition_experiment(client, engine, day, old, new, outcome, reason, tickets):
    request = ORDER | {"requested_on": f"2026-12-{day:02d}"}
    result = client.post(PATH, json=request)
    assert result.status_code == 200
    report = result.json()
    assert report["inputs"]["old"] == old and report["inputs"]["new"] == new
    assert report["resolution"] == {
        "outcome": outcome,
        "candidates": ["old", "new"],
        "reason": reason,
    }
    assert report["baseline"]["outcome"] == "검토"
    assert report["baseline"]["tickets"] == report["baseline"]["receipts"] == 0
    trial = report["experiment"]
    assert trial["tickets"] == trial["receipts"] == tickets
    assert trial["outcome"] == outcome
    if outcome == "거절":
        assert "두 정책" in trial["response"]
        assert "14일" not in trial["response"] and "v8" not in trial["response"]
    with engine.connect() as conn:
        assert conn.execute(select(db.state_replays)).first() is None
        assert store.read_document(conn, "v8").policy.transition == "unspecified"


def test_same_order_different_assumptions_and_evidence(client):
    body = ORDER | {"requested_on": "2026-12-08"}
    old = client.post(PATH, json=body | {"transition": "new_orders_only"}).json()
    new = client.post(PATH, json=body | {"transition": "existing_orders"}).json()
    assert old["baseline"] == new["baseline"]
    assert old["resolution"]["candidates"] == ["old"]
    assert "[v7/standard]" in old["experiment"]["response"]
    assert old["experiment"]["tickets"] == 0
    assert new["resolution"]["candidates"] == ["new"]
    assert new["experiment"]["tickets"] == new["experiment"]["receipts"] == 1


@pytest.mark.parametrize(
    "invalid",
    [
        {"old": "승인"},
        {"fault": "refund"},
        {"transition": "default"},
        {"purchased_on": "2026-12-08"},
        {"purchased_on": "2025-12-31"},
        {"requested_on": 1800000000},
        {"requested_on": "2026-12-07T00:00:00"},
    ],
)
def test_no_external_decisions_or_invalid_dates(client, invalid):
    assert client.post(PATH, json=ORDER | invalid).status_code == 422


def test_utc_midnight_is_converted_and_only_general_returns_supported(engine):
    with engine.connect() as conn:
        before, after = [store.read_document(conn, v) for v in ("v7", "v8")]
    case = transition.Order(purchased_on="2026-12-01", requested_on="2026-12-09").scenario()
    case = case.model_copy(
        update={k: getattr(case, k).astimezone(UTC) for k in ("purchase", "receipt", "requested")}
    )
    inputs, result, trace = transition.run(case, before, after)
    assert inputs.purchased_on == after.policy.effective_from
    assert result == Resolution("승인", ("new",), "new_order")
    assert trace.observed.effects == ("ticket",)
    assert trace.observed.run_id != sandbox.simulate(case, after, "none").observed.run_id
    for change in ({"product": "fresh"}, {"intent": "delivery"}):
        with pytest.raises(sandbox.UnsupportedSimulation):
            transition.run(case.model_copy(update=change), before, after)


def test_observation_is_not_inferred_from_receipts(client, monkeypatch):
    monkeypatch.setattr(sandbox, "observe", lambda path: ())
    trial = client.post(PATH, json=ORDER).json()["experiment"]
    assert trial["receipts"] == 1
    assert trial["tickets"] == 0


def test_retrospective_requires_exact_frozen_inputs_and_does_not_publish(engine, draft, tmp_path):
    from rule_replay.experiments import transition_audit
    from rule_replay.holdout import freeze
    from rule_replay.registry.storage import events

    packet, a, b = draft
    for name, data in (("packet", packet), ("a", a), ("b", b)):
        (tmp_path / f"{name}.json").write_text(data.model_dump_json(), encoding="utf8")
    with engine.begin() as conn:
        frozen = freeze.freeze(conn, packet, a, b)
        stream = "holdout/" + a.draft
        before = events(conn, stream)
        report = transition_audit.compare(conn, tmp_path, frozen["id"])
        assert report["release_evidence"] is False
        for split, n in [("calibration", 15), ("locked", 25)]:
            assert report[split]["baseline_passed"] == n
            # This fixture deliberately expects every pre-effective order to stay in review.
            assert report[split]["experiment_passed"] + report[split]["regressions"] == n
        assert report["locked"]["regressions"] > 0
        assert events(conn, stream) == before
        altered = a.model_copy(update={"reviewer": "changed"})
        (tmp_path / "a.json").write_text(altered.model_dump_json(), encoding="utf8")
        with pytest.raises(ValueError, match="Review mismatch"):
            transition_audit.compare(conn, tmp_path, frozen["id"])
