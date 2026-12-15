from dataclasses import replace

import pytest
from window import Change, Window, compare_windows

BASE = Window("purchase", "calendar_day", 7)


@pytest.mark.parametrize(
    ("before", "after", "expected"),
    [
        (BASE, replace(BASE, limit=14), Change("expand", 8, 14)),
        (replace(BASE, limit=14), BASE, Change("shrink", 8, 14)),
        (BASE, BASE, Change("same")),
        (BASE, replace(BASE, inclusive=False), Change("shrink", 7, 7)),
        (BASE, replace(BASE, inclusive=False, limit=8), Change("same")),
        (BASE, replace(BASE, anchor="receipt"), Change("review")),
        (BASE, replace(BASE, unit="elapsed_hour", limit=168), Change("review")),
        (BASE, replace(BASE, exclusions=frozenset({"fresh"})), Change("review")),
        (
            Window("receipt", "elapsed_hour", 24, False),
            Window("receipt", "elapsed_hour", 48),
            Change("expand", 24, 48),
        ),
    ],
)
def test_examples(before, after, expected):
    assert compare_windows(before, after) == expected


@pytest.mark.parametrize("limit", [0, -3])
def test_invalid_limits(limit):
    with pytest.raises(ValueError):
        compare_windows(BASE, replace(BASE, limit=limit))
