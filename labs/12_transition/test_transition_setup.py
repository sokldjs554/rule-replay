"""Starter checks. No student implementation, private data or oracle required."""

from datetime import timedelta

import pytest
from pydantic import ValidationError
from transition import TransitionInput
from transition_demo import examples


def test_demo_uses_independent_windows_and_keeps_the_sandbox_baseline():
    rows = examples()
    assert [(days, case.old, case.new, current) for days, case, current in rows] == [
        (7, "승인", "승인", "검토"),
        (8, "거절", "승인", "검토"),
        (14, "거절", "승인", "검토"),
        (15, "거절", "거절", "검토"),
    ]
    for days, case, _ in rows:
        assert case.transition == "unspecified"
        assert case.purchased_on < case.effective_on <= case.requested_on
        assert case.requested_on - case.purchased_on == timedelta(days=days)


@pytest.mark.parametrize(
    "change", [{"old": "미상"}, {"transition": "unknown"}, {"requested_on": "2020-01-01"}]
)
def test_invalid_inputs_are_rejected_before_resolution(change):
    _, case, _ = examples()[0]
    with pytest.raises(ValidationError):
        TransitionInput(**(case.model_dump() | change))
