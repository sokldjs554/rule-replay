import json
from itertools import product

import pytest

from rule_replay.experiments import margins
from rule_replay.experiments.benchmark import DATA, inputs
from rule_replay.experiments.report import recorded_report
from rule_replay.policy.document import digest


def raw():
    return json.loads(DATA.joinpath("clause_scores.json").read_text(encoding="utf8"))


def test_scores_match_cpu_capture_and_historical_top1(client):
    url = "/v1/experiments/margins"
    report = client.get(url).raise_for_status().json()
    assert report == client.get(url).json()
    assert report["release_evidence"] is False
    assert report["digest"] == "f68f16002516ed1c113ddfeb9d9e44dd604999c89a134e1010dc151b3fa3dd92"
    assert report["source"] == inputs()[2]
    historical = recorded_report()

    def key(r):
        return r["arm"], r["case_id"], r["repeat"]

    scores = {key(r): r for r in raw()["observations"]}
    rows = {key(r): r for r in report["rows"]}
    assert len(rows) == len(report["rows"]) == 66
    cases = {c.id: c for c in historical.cases}
    assert set(rows) == set(product(("B", "E"), cases, range(3)))
    assert {k: r["prediction"] for k, r in rows.items()} == {
        (r.arm, r.case_id, r.repeat): r.prediction
        for r in historical.capture.observations
        if r.arm in ("B", "E")
    }
    for k, row in rows.items():
        for field in ("standard", "fresh"):
            assert row[field] == scores[k][field]
        assert row["margin"] == abs(row["standard"] - row["fresh"])
        assert row["expected"] == cases[k[1]].expected
        assert row["correct"] == (row["prediction"] == row["expected"])
    assert rows["E", "R05", 0]["margin"] == 21276
    assert rows["E", "R14", 0]["margin"] == 11372
    assert rows["B", "R05", 0]["margin"] == 5984


@pytest.mark.parametrize(
    "bad",
    [
        "digest",
        "source",
        "duplicate",
        "missing",
        "case",
        "arm",
        "repeat",
        "negative",
        "float",
        "bool",
        "extra",
    ],
)
def test_invalid_score_capture(bad):
    data = raw()
    rows = data["observations"]
    if bad == "source":
        data["source"] = "0" * 64
    elif bad == "duplicate":
        rows[1] = rows[0]
    elif bad == "missing":
        rows.pop()
    elif bad == "digest":
        rows[0]["standard"] += 1
    else:
        rows[0].update(
            {
                "case": {"case_id": "S01"},
                "arm": {"arm": "D"},
                "repeat": {"repeat": 3},
                "negative": {"fresh": -1000001},
                "float": {"fresh": 42.0},
                "bool": {"repeat": False},
                "extra": {"prediction": "fresh"},
            }[bad]
        )
    if bad != "digest":
        data["digest"] = digest({k: v for k, v in data.items() if k != "digest"})
    with pytest.raises(ValueError):
        margins.validate(data)


def test_tie_does_not_consult_the_answer():
    data = raw()
    row = next(r for r in data["observations"] if r["case_id"] == "F48")
    row["standard"] = row["fresh"] = -20000
    data["digest"] = digest({k: v for k, v in data.items() if k != "digest"})
    tie = next(r for r in margins.validate(data).rows if r.margin == 0)
    assert tie.prediction == "standard" and not tie.correct


def test_selective_curves_reconcile_every_cutoff_with_each_models_rows(client):
    report = client.get("/v1/experiments/margins").raise_for_status().json()
    assert set(report["curves"]) == {"B", "E"}
    for arm, curve in report["curves"].items():
        rows = [r for r in report["rows"] if r["arm"] == arm]
        assert len(rows) == 33
        assert len(curve) == 12
        assert [p["cutoff"] for p in curve] == sorted({0, *(r["margin"] + 1 for r in rows)})
        for p in curve:
            answered = [r for r in rows if r["margin"] >= p["cutoff"]]
            hits = sum(r["correct"] for r in answered)
            assert p == {
                "cutoff": p["cutoff"],
                "answered": len(answered),
                "correct": hits,
                "wrong": len(answered) - hits,
                "abstained": len(rows) - len(answered),
                "coverage": len(answered) / len(rows),
                "accuracy": hits / len(answered) if answered else None,
                "failure_rate": (len(rows) - hits) / len(rows),
            }
    assert report["curves"]["B"][0]["correct"] == 33
    base, _, partial, perfect = report["curves"]["E"][:4]
    assert (base["correct"], base["wrong"]) == (27, 6)
    assert (partial["cutoff"], partial["wrong"], partial["abstained"]) == (21277, 3, 6)
    assert (perfect["cutoff"], perfect["accuracy"], perfect["answered"]) == (29371, 1, 24)
    assert perfect["failure_rate"] > base["failure_rate"]


def test_repeat_with_different_score_moves_independently():
    data = raw()
    row = next(
        r for r in data["observations"] if (r["arm"], r["case_id"], r["repeat"]) == ("E", "R05", 2)
    )
    row["fresh"] = row["standard"]
    data["digest"] = digest({k: v for k, v in data.items() if k != "digest"})
    report = margins.validate(data)
    assert report.curves["B"] == margins.recorded().curves["B"]
    start, next_point = report.curves["E"][:2]
    assert (start.correct, start.wrong) == (28, 5)
    assert (next_point.cutoff, next_point.answered, next_point.correct) == (1, 32, 27)
