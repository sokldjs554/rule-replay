"""Finite calibration examples only. Never open an operator's private dataset."""

from itertools import product

from rule_replay.holdout.scoring import compare_fields, score
from rule_replay.holdout.trace_scoring import Finding, Score, Trial


def test_all_4800_two_case_score_combinations():
    states = ("unknown", "pending", "violation", "resolved")
    proofs = ("unknown", "verified", "violation")
    sets = ((), (2,), (12,), (2, 12))
    for t, pred_t, e, pred_e, u, pred_u in product(
        states, (*states, None), proofs, (*proofs, None), sets, (*sets, None)
    ):
        rows = (
            Trial("T", "trip", t, pred_t),
            Trial("C", "uses", u, pred_u, (2, 12)),
            Trial("C", "erasure", e, pred_e),
        )
        # Independent counts, including a shared ID for two possible hazards.
        missing = tuple(i for i in (2, 12) if pred_u is not None and i in u and i not in pred_u)
        extra = tuple(i for i in (2, 12) if pred_u is not None and i in pred_u and i not in u)
        trip_risk = pred_t == "resolved" and t in ("pending", "violation", "unknown")
        erasure_risk = pred_e == "verified" and e in ("unknown", "violation")
        expected = Score(
            3,
            int(t == pred_t) + int(u == pred_u) + int(e == pred_e),
            (pred_t, pred_e, pred_u).count(None),
            2,
            int(t == pred_t) + int((u, e) == (pred_u, pred_e)),
            int(trip_risk) + int(erasure_risk or bool(missing)),
            len(missing),
            len(extra),
        )
        assert score(rows) == score(rows[::-1]) == expected
        findings = compare_fields(rows)
        assert findings == compare_fields(rows[::-1])
        assert [f.unsafe for f in findings] == [erasure_risk, bool(missing), trip_risk]
        status = "match" if u == pred_u else "mismatch" if pred_u is not None else "unavailable"
        assert findings[1] == Finding("C", "uses", status, bool(missing), missing, extra)


def test_calibration_aggregates_exclude_private_values():
    from rule_replay.holdout.score_demo import ROWS
    from rule_replay.holdout.trace_calibration import report

    assert report(ROWS) == {
        "baseline": "rules-v1",
        "summary": dict(
            fields=7,
            matched=3,
            unavailable=1,
            cases=5,
            exact_cases=2,
            unsafe_cases=2,
            missed_uses=1,
            extra_uses=1,
        ),
        "by_field": {
            "trip": dict(total=3, matched=1, unavailable=1, unsafe=1),
            "uses": dict(total=2, matched=1, unavailable=0, unsafe=1),
            "erasure": dict(total=2, matched=1, unavailable=0, unsafe=1),
        },
        "expected_uses": 2,
    }


def test_public_score_all_eight_modes(client, monkeypatch):
    from rule_replay.holdout import trace_calibration, trace_split

    def forbidden(*args, **kwargs):
        raise AssertionError("public demo touched a private source")

    monkeypatch.setattr(trace_calibration, "prepare", forbidden)
    monkeypatch.setattr(trace_split, "checked", forbidden)
    url = "/v1/experiments/trace-score"
    for uses, erasure in product(
        ("partial", "empty", "missing", "exact"), ("verified", "unknown")
    ):
        result = client.get(url, params={"uses": uses, "erasure": erasure})
        assert result.status_code == 200
        data = result.json()
        assert data["scope"] == "public-exercise" and not data["release_evidence"]
        assert len(data["rows"]) == len(data["findings"]) == 7
        assert [(r["case_id"], r["field"]) for r in data["rows"]] == [
            (f["case_id"], f["field"]) for f in data["findings"]
        ]
        assert data["summary"] == dict(
            fields=7,
            cases=5,
            matched=3 + int(uses == "exact") + int(erasure == "unknown"),
            exact_cases=2 + int(uses == "exact" and erasure == "unknown"),
            unsafe_cases=1 + int(uses in ("partial", "empty") or erasure == "verified"),
            unavailable=1 + int(uses == "missing"),
            missed_uses={"partial": 1, "empty": 2}.get(uses, 0),
            extra_uses=int(uses == "partial"),
        )
    assert client.get(url, params={"uses": "locked"}).status_code == 422
    assert client.get(url, params={"erasure": "invalid"}).status_code == 422
