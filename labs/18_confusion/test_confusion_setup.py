from collections import Counter
from dataclasses import FrozenInstanceError

import pytest
from confusion import LABELS, Sample
from confusion_demo import observations


def test_labels():
    assert LABELS == (
        "preserved",
        "intended_change",
        "missed_change",
        "regression",
        "fixed",
        "persistent",
        "review",
        "forbidden_write",
    )


def test_fixture_is_frozen():
    row = Sample("V01", "intended_change", "forbidden_write")
    with pytest.raises(FrozenInstanceError):
        row.id = "V02"


def test_same_trials_and_reference_labels():
    old, current = observations()
    assert [(r.id, r.expected) for r in old] == [(r.id, r.expected) for r in current]
    assert len({r.id for r in old}) == len(old) == 24
    assert Counter(r.expected for r in old) == dict.fromkeys(LABELS, 3)
