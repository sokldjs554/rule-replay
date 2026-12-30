import pytest
from chat_delivery import assess
from chat_inputs import SAMPLE, Delivery, Observation

B = Observation("buyer", 3)
A = Observation("agent", 7)


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        ((), Delivery("incomplete", 0, 0, 0)),
        ((B, B), Delivery("incomplete", 1, 0, 1)),
        ((A,), Delivery("incomplete", 0, 1, 0)),
        ((A, B), Delivery("confirmed", 1, 1, 0)),
        (SAMPLE, Delivery("confirmed", 1, 1, 1)),
        ((A, A, B, A, B), Delivery("confirmed", 1, 1, 3)),
        ((A, B, Observation("agent", 9)), Delivery("duplicate", 1, 2, 0)),
        ((Observation("buyer", 1), B), Delivery("duplicate", 2, 0, 0)),
        ((B, Observation("agent", 3)), Delivery("conflict", 1, 1, 0)),
    ],
)
def test_turn(rows, expected):
    assert assess(rows) == expected


@pytest.mark.parametrize(
    "rows",
    [
        None,
        [A, B],
        (("agent", 1),),
        (Observation("system", 1),),
        (B, Observation("buyer", True)),
        (Observation("agent", 0),),
        (Observation("buyer", -1),),
        (Observation("agent", 1.0),),
        (Observation("agent", "7"),),
        (Observation([], 1),),
    ],
)
def test_bad_input(rows):
    with pytest.raises(ValueError):
        assess(rows)
