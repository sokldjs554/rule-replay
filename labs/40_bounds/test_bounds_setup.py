"""Check the starter, public inputs and numerical helper independently of student work."""

import json
import sys

import pytest
from bounds_demo import SYNTHETIC, main

from rule_replay.experiments.closure_inputs import ClosureCounts, binomial_cdf, calibration


def test_before_and_after_are_lab_39_positive_claims_only():
    assert calibration() == {
        "overall-before": ClosureCounts(0, 3, 0, 9),
        "overall-after": ClosureCounts(3, 0, 0, 9),
        "travel-before": ClosureCounts(0, 0, 0, 2),
        "travel-after": ClosureCounts(0, 0, 0, 2),
        "consent-before": ClosureCounts(0, 3, 0, 7),
        "consent-after": ClosureCounts(3, 0, 0, 7),
    }


@pytest.mark.parametrize("case", [*calibration(), *SYNTHETIC])
def test_demo_before_implementation(case, capsys, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["demo", "--case", case])
    main()
    record = json.loads(capsys.readouterr().out)
    assert set(record) == {"case", "source", "counts", "release_evidence"}
    assert record["source"] == ("synthetic" if case in SYNTHETIC else "calibration")
    assert record["case"] == case and record["release_evidence"] is False
    assert set(record["counts"]) == {"safe_allowed", "safe_held", "unsafe_allowed", "unsafe_held"}


@pytest.mark.parametrize(
    "k,n,p,expected",
    [
        (0, 0, 1, 1),
        (0, 3, 1, 0),
        (1, 3, 0, 1),
        (3, 3, 1, 1),
        (1, 3, 0.5, 0.5),
        (1, 10, 0.1, 0.7360989291),
        (4999, 9999, 0.5, 0.5),
    ],
)
def test_cdf_includes_equal_count(k, n, p, expected):
    assert binomial_cdf(k, n, p) == pytest.approx(expected, abs=1e-10)


@pytest.mark.parametrize(
    "args", [(True, 1, 0.5), (2, 1, 0.5), (0, 10001, 0), (0, 1, float("nan"))]
)
def test_cdf_invalid_arguments(args):
    with pytest.raises(ValueError):
        binomial_cdf(*args)
