from dataclasses import FrozenInstanceError
from itertools import product

import pytest
from latency import Latency, Timing
from latency_demo import observations


def test_recorded_input_keys():
    cases, rows, repeats = observations()
    assert (len(cases), len(rows), repeats) == (11, 66, 3)
    assert {(t.case_id, t.repeat, t.arm) for t in rows} == set(
        product(cases, range(3), ("B", "E"))
    )
    assert all(type(t.latency_us) is int and t.latency_us >= 0 for t in rows)


@pytest.mark.parametrize(
    ("obj", "field"),
    [(Timing("R", 0, "B", 1), "arm"), (Latency(0, 0, 0, 0, 0, 0, None, None, None), "paired")],
)
def test_frozen(obj, field):
    with pytest.raises(FrozenInstanceError):
        setattr(obj, field, 1)
