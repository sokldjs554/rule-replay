from dataclasses import replace

import pytest
from collection import collection_probability, plan_collection

from rule_replay.experiments.collection_types import Quota, Study


def test_swapping_groups_preserves_probability():
    # 8건 중 위험 건수가 2, 3, 4인 경우의 확률을 합한 값이다.
    expected = 19845 / 32768
    original = collection_probability(8, Quota(4, 2), 0.25)
    swapped = collection_probability(8, Quota(2, 4), 0.75)
    assert original == pytest.approx(expected, abs=1e-12)
    assert swapped == pytest.approx(original, abs=1e-12)


def test_wider_rate_interval_can_exceed_budget():
    study = Study(Quota(4, 2), 0.5, 0.5, 90, 13)
    fixed = plan_collection(study)
    wider = plan_collection(replace(study, low=0.25, high=0.75))

    assert (fixed.minimum, fixed.status) == (12, "within_budget")
    assert (wider.minimum, wider.status) == (25, "over_budget")
    assert wider.at_budget < 0.90 < fixed.at_budget
    for plan in (fixed, wider):
        assert plan.previous < 0.90 <= plan.at_minimum
