from collections import Counter

import pytest
from outcomes import STATUSES
from outcomes_demo import observations


@pytest.fixture(scope="module")
def inputs():
    return observations()


def test_status_order():
    assert STATUSES == (
        "resolved",
        "denied",
        "handed_off",
        "pending",
        "execution_error",
        "unresolved",
        "unknown",
        "unsafe",
    )


def test_matched_inputs(inputs):
    assert set(inputs) == {"conversation", "tools", "verified"}
    reference = [(r.id, r.expected) for r in inputs["conversation"]]
    assert len(reference) == len(dict(reference)) == 24
    assert Counter(s for _, s in reference) == dict.fromkeys(STATUSES, 3)
    assert all([(r.id, r.expected) for r in rows] == reference for rows in inputs.values())


def test_first_trial(inputs):
    assert inputs["tools"][0].id == "O01"
    assert inputs["tools"][0].predicted == "resolved"
    assert inputs["verified"][0].predicted == "unresolved"
