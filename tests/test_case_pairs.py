"""Cross-check the submitted case aggregation on independently labelled scenarios."""

from itertools import product

from rule_replay.experiments.comparison import compare_runs, pair_cases
from rule_replay.experiments.trace_comparison import CasePair, Outcome
from rule_replay.holdout.trace_scoring import Trial

# Pass, ordinary error, unsafe error, unavailable, unsafe with partial response.
OPTIONS = (
    ((2,), "unknown", Outcome(True, False, False)),
    ((2, 7), "unknown", Outcome(False, False, False)),
    ((), "verified", Outcome(False, True, False)),
    (None, "unknown", Outcome(False, False, True)),
    ((), None, Outcome(False, True, True)),
)


def batch(indices):
    rows = []
    for i, index in enumerate(indices):
        uses, proof, _ = OPTIONS[index]
        rows.extend(
            (Trial(str(i), "uses", (2,), uses, (2, 7)), Trial(str(i), "erasure", "unknown", proof))
        )
    return tuple(rows)


def test_all_two_case_outcome_transitions():
    for a, b, c, d in product(range(5), repeat=4):
        left, right = batch((a, b)), batch((c, d))[::-1]
        expected = (
            CasePair("0", OPTIONS[a][2], OPTIONS[c][2]),
            CasePair("1", OPTIONS[b][2], OPTIONS[d][2]),
        )
        assert pair_cases(left, right) == expected
        summary = compare_runs(left, right)
        reverse = compare_runs(right, left)
        assert summary.paired.delta == ((c == 0) + (d == 0) - (a == 0) - (b == 0)) / 2
        assert summary.paired.p_exact == reverse.paired.p_exact
        assert summary.paired.improved == reverse.paired.regressed
        assert summary.paired.incomplete == 0
        assert summary.baseline_unavailable == int(a >= 3) + int(b >= 3)
        assert summary.candidate_unavailable == int(c >= 3) + int(d >= 3)
        assert summary.new_unsafe == int(a < 2 and c == 2) + int(b < 2 and d == 2)
        assert summary.cleared_unsafe == reverse.new_unsafe
        assert summary.risk_unassessed == int(max(a, c) >= 3) + int(max(b, d) >= 3)


def test_public_snapshot_is_aggregate_only_and_internally_consistent(client, monkeypatch):
    import json
    from importlib.resources import files

    from rule_replay.experiments import trace_model, trace_plan
    from rule_replay.holdout import trace_calibration

    def forbidden(*args, **kwargs):
        raise AssertionError("private access on a public route")

    monkeypatch.setattr(trace_model, "load", forbidden)
    monkeypatch.setattr(trace_plan, "check", forbidden)
    monkeypatch.setattr(trace_calibration, "prepare", forbidden)
    response = client.get("/v1/experiments/trace-comparison")
    assert response.status_code == 200
    raw = files("rule_replay").joinpath("data/trace_calibration_v1.json").read_bytes()
    data = response.json()
    assert data == json.loads(raw)
    assert data["scope"] == "calibration" and not data["release_evidence"]
    assert data["model"] == trace_model.MODEL
    assert sum(data["responses"].values()) == 20
    assert not any(
        k in raw
        for k in (b"case_id", b"prompt", b"request", b"source", b"eligible", b"seed", b"locked")
    )
    overall = data["overall"]
    domains = data["by_domain"]
    assert overall["rules"]["summary"]["exact_cases"] == 20
    assert overall["candidate"]["expected_uses"] == 8
    for arm in ("rules", "candidate"):
        for field, count in overall[arm]["summary"].items():
            assert count == sum(domain[arm]["summary"][field] for domain in domains.values())
    for group in [overall, *domains.values()]:
        comparison = group["comparison"]
        p = comparison["paired"]
        assert p["incomplete"] == 0
        before = group["rules"]["summary"]
        after = group["candidate"]["summary"]
        assert before["exact_cases"] == p["both_pass"] + p["regressed"]
        assert after["exact_cases"] == p["both_pass"] + p["improved"]
        assert p["delta"] == (after["exact_cases"] - before["exact_cases"]) / before["cases"]
        assert (
            sum(group["candidate"]["by_field"][f]["matched"] for f in ("trip", "uses", "erasure"))
            == after["matched"]
        )
