from dataclasses import FrozenInstanceError

import pytest
from sensitivity import Effect, Sensitivity
from sensitivity_demo import EXAMPLE


def test_public_example():
    assert len({row.family for row in EXAMPLE}) == len(EXAMPLE) == 5
    assert all(isinstance(row, Effect) for row in EXAMPLE)


@pytest.mark.parametrize(
    "value, field", [(EXAMPLE[0], "final"), (Sensitivity(0, None, None, None, None), "delta")]
)
def test_immutable(value, field):
    with pytest.raises(FrozenInstanceError):
        setattr(value, field, 1)
