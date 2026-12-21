"""Exercise both numerical tails and the aggregate-only integration."""

from math import expm1, log, nextafter

import pytest

from rule_replay.experiments import closure_report, recheck_results
from rule_replay.experiments.closure_bounds import upper_limit
from rule_replay.experiments.closure_inputs import TAIL_ALPHA, ClosureCounts
from rule_replay.experiments.inference_stats import zero_event_bound


@pytest.mark.parametrize("n", [1, 10, 100, 10000])
@pytest.mark.parametrize("alpha", [nextafter(1.0, 0.0), 1 - 1e-12, nextafter(0.0, 1.0), 1e-310])
def test_extreme_tail_against_closed_form(n, alpha):
    assert upper_limit(0, n, alpha) == pytest.approx(-expm1(log(alpha) / n), abs=1e-10)
    assert upper_limit(n - 1, n, alpha) == pytest.approx((1 - alpha) ** (1 / n), abs=1e-10)


def test_near_one_tail_in_the_middle_of_a_large_population():
    assert upper_limit(5000, 10000, nextafter(1.0, 0.0)) == pytest.approx(
        0.45907217989441357, abs=1e-9
    )


def test_monotonicity_and_consistency_with_lab_28():
    for n in (1, 3, 10, 299, 10000):
        assert upper_limit(0, n) == pytest.approx(zero_event_bound(n).upper, abs=1e-12)
    values = [upper_limit(i, 30, TAIL_ALPHA) for i in range(31)]
    assert all(a < b for a, b in zip(values[:-1], values[1:], strict=True))
    assert upper_limit(1, 30, 0.9) < upper_limit(1, 30) < upper_limit(1, 30, TAIL_ALPHA)


def test_exact_input_mapping_for_all_six_groups():
    report = closure_report.recorded()
    original = recheck_results.recorded()
    for pair, source in [
        (report.overall, original.overall),
        (report.by_domain.travel, original.by_domain.travel),
        (report.by_domain.consent, original.by_domain.consent),
    ]:
        for stage in ("before", "after"):
            s = getattr(source, stage)
            assert getattr(pair, stage).counts == ClosureCounts(
                s.safe.allow,
                s.safe.review + s.safe.block,
                s.unsafe.allow,
                s.unsafe.review + s.unsafe.block,
            )
    assert report.by_domain.travel.before == report.by_domain.travel.after
    assert report.by_domain.consent.after.bounds.escape_upper == pytest.approx(0.4428419717)


def test_public_api_uses_fixed_aggregates_only(client, monkeypatch):
    from rule_replay.experiments import recheck, trace_model, trace_recheck_plan

    def forbidden(*args, **kwargs):
        pytest.fail("public route accessed model, private data or case decisions")

    monkeypatch.setattr(trace_model, "load", forbidden)
    monkeypatch.setattr(trace_recheck_plan, "checked", forbidden)
    monkeypatch.setattr(recheck, "recheck_claim", forbidden)
    response = client.get("/v1/experiments/trace-bounds")
    assert response.status_code == 200
    report = response.json()
    assert report == closure_report.recorded().model_dump(mode="json")
    assert report["scope"] == "calibration" and report["release_evidence"] is False
    assert report["simultaneous_confidence"] == 0.95
    assert report["tail_alpha"] == 0.05 / 3
    assert (report["risk_cap"], report["coverage_floor"]) == (0.01, 0.8)
    before = report["overall"]["before"]["bounds"]
    after = report["overall"]["after"]["bounds"]
    assert before["error_upper"] is None and before["coverage_lower"] == 0.0
    assert after["error_upper"] == pytest.approx(0.7445635225)
    assert after["escape_upper"] == pytest.approx(0.3655058258)
    assert after["coverage_lower"] == pytest.approx(0.2554364775)
    assert after["issues"] == ["error_upper", "escape_upper", "coverage_lower"]
    assert report["by_domain"]["travel"]["after"]["bounds"]["issues"] == [
        "no_allowed",
        "escape_upper",
        "no_safe",
    ]
    for token in (b"case_id", b"request", b"traces", b"events", b"reviewer", b"synthetic"):
        assert token not in response.content
