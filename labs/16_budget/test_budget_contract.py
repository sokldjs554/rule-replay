import pytest
from budget import Budget, Event, check_budget
from budget_demo import EVENTS

R = Event("a", "reserve", 60)
S = Event("a", "settle", 25)
B = Event("b", "reserve", 40)


@pytest.mark.parametrize(
    ("limit", "events", "request_amount", "expected"),
    [
        (0, (), 0, Budget(0, 0, 0, 0, True)),
        (0, (), 1, Budget(0, 0, 0, 1, False)),
        (100, (), 100, Budget(0, 0, 100, 0, True)),
        (100, (R,), 41, Budget(0, 60, 40, 1, False)),
        (100, (B, R), 0, Budget(0, 100, 0, 0, True)),
        (100, (R, S), 74, Budget(25, 0, 75, 0, True)),
        (100, (R, B, S), 36, Budget(25, 40, 35, 1, False)),
        (100, (R, R, B, S, S), 30, Budget(25, 40, 35, 0, True)),
        (100, (R, Event(" a ", "settle", 0)), 99, Budget(0, 0, 100, 0, True)),
        (100, (R, Event("A", "reserve", 10)), 31, Budget(0, 70, 30, 1, False)),
        (80, (R, Event("a", "settle", 90)), 5, Budget(90, 0, -10, 15, False)),
        (10, (R,), 0, Budget(0, 60, -50, 50, False)),
        (100, (Event("x", "reserve", 0),), 1, Budget(0, 0, 100, 0, True)),
        (10**20, (R, S), 10**20 - 24, Budget(25, 0, 10**20 - 25, 1, False)),
        (1_000_000, EVENTS, 396_000, Budget(250_000, 400_000, 350_000, 46_000, False)),
    ],
)
def test_balances(limit, events, request_amount, expected):
    actual = check_budget(limit, events, request_amount)
    assert actual == expected
    assert type(actual.allowed) is bool
    assert all(
        type(x) is int for x in (actual.spent, actual.reserved, actual.available, actual.shortfall)
    )


@pytest.mark.parametrize("bad", [-1, True, False, 1.0, "1", None])
@pytest.mark.parametrize("field", ["limit", "requested", "reserve", "settle"])
def test_invalid_amounts(bad, field):
    with pytest.raises(ValueError):
        if field == "limit":
            check_budget(bad, (), 1)
        elif field == "requested":
            check_budget(1, (), bad)
        else:
            prefix = (R,) if field == "settle" else ()
            check_budget(1, prefix + (Event("a", field, bad),), 1)


@pytest.mark.parametrize(
    "rows",
    [
        (S,),
        (S, R),
        (B, S),
        (R, Event("a", "reserve", 61)),
        (R, S, Event(" a ", "settle", 26)),
        (R, S, Event("a", "reserve", 20)),
        (Event("", "reserve", 1),),
        (Event("  ", "reserve", 1),),
        (Event(None, "reserve", 1),),
        (Event(1, "reserve", 1),),
        (R, Event("a", "cancel", 0)),
        (R, Event("a", None, 0)),
    ],
)
def test_invalid_history_even_when_over_limit(rows):
    with pytest.raises(ValueError):
        check_budget(0, rows, 1)
