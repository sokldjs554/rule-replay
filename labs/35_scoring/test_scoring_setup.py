from dataclasses import FrozenInstanceError

import pytest
from scoring_demo import ROWS

from rule_replay.holdout.trace_scoring import Trial, validate


def test_demo_shapes():
    validate(ROWS)
    assert len(ROWS) == 7 and len({r.case_id for r in ROWS}) == 5


def test_values_remain_distinct():
    assert {None, "unknown", ()} <= {r.actual for r in ROWS}


def test_immutable_inputs_and_validation():
    with pytest.raises(FrozenInstanceError):
        ROWS[0].actual = "unknown"
    with pytest.raises(ValueError):
        validate((Trial("T", "trip", None, "resolved"),))
