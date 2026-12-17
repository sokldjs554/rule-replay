from dataclasses import FrozenInstanceError

import pytest
from paired import Pair, PairedResult
from paired_demo import EXAMPLE


def test_synthetic_example():
    assert len({row.family for row in EXAMPLE}) == len(EXAMPLE) == 6
    assert all(isinstance(row, Pair) for row in EXAMPLE)


@pytest.mark.parametrize(
    "item, field", [(EXAMPLE[0], "family"), (PairedResult(0, 0, 0, 0, 0, None, None), "delta")]
)
def test_contract_is_frozen(item, field):
    with pytest.raises(FrozenInstanceError):
        setattr(item, field, None)
