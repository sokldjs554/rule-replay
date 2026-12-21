"""The starter must work offline before either student function is written."""

import json
import sys
from dataclasses import asdict

import collection_demo
import pytest

from rule_replay.experiments.closure_inputs import binomial_cdf
from rule_replay.experiments.collection_types import Quota, quota_from, studies
from rule_replay.experiments.sizing_types import examples


@pytest.mark.parametrize("case", list(studies()))
def test_preview_uses_synthetic_assumptions_only(case, monkeypatch, capsys):
    from rule_replay.experiments import recheck_results

    def forbidden(*args):
        pytest.fail("preview needs neither individual records nor a student solution")

    monkeypatch.setattr(collection_demo, "collection_probability", forbidden)
    monkeypatch.setattr(collection_demo, "plan_collection", forbidden)
    monkeypatch.setattr(recheck_results, "recorded", forbidden)
    monkeypatch.setattr(sys, "argv", ["demo", "--case", case])
    collection_demo.main()
    assert json.loads(capsys.readouterr().out) == {
        "case": case,
        "source": "synthetic",
        "unit": "eligible_completion_claim",
        "study": asdict(studies()[case]),
        "release_evidence": False,
    }


@pytest.mark.parametrize(
    "name,safe,unsafe",
    [
        ("clean", 408, 408),
        ("tight", 408, 408),
        ("one-error", 602, 603),
        ("many-held", 715, 408),
        ("mixed", 877, 603),
    ],
)
def test_lab41_disjoint_rows(name, safe, unsafe):
    assert quota_from(examples()[name]) == Quota(safe, unsafe)


@pytest.mark.parametrize("name", ["out-of-range", "joint-limit"])
def test_no_projection_is_not_a_zero_quota(name):
    with pytest.raises(ValueError):
        quota_from(examples()[name])


def test_previous_cdf_includes_equal_counts():
    assert binomial_cdf(1, 3, 0.5) == pytest.approx(0.5)
