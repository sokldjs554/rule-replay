from dataclasses import FrozenInstanceError

import pytest
from consistency import Consistency
from consistency_demo import CASES, TRIALS


def test_fixture_has_unobserved_case():
    assert set(CASES) - {t.case_id for t in TRIALS} == {"D"}
    assert len({(t.case_id, t.repeat) for t in TRIALS}) == len(TRIALS) == 8


@pytest.mark.parametrize(
    "obj,field", [(TRIALS[0], "repeat"), (Consistency(0, 0, 0, 0, None, 0, 0, None), "cases")]
)
def test_frozen(obj, field):
    with pytest.raises(FrozenInstanceError):
        setattr(obj, field, 1)
