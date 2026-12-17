"""Public examples for the experimental transition rule."""

from datetime import date, timedelta

import pytest
from transition import Resolution, TransitionInput, resolve_transition

EFFECTIVE = date(2030, 6, 1)
OLD = ("old",)
NEW = ("new",)
BOTH = ("old", "new")


@pytest.mark.parametrize(
    "purchase_offset, request_offset, transition, old, new, expected",
    [
        (-3, -1, "existing_orders", "거절", "승인", Resolution("거절", OLD, "before_effective")),
        (-2, -1, "unspecified", "승인", None, Resolution("승인", OLD, "before_effective")),
        (0, 0, "unspecified", None, "승인", Resolution("승인", NEW, "new_order")),
        (1, 4, "new_orders_only", "승인", "거절", Resolution("거절", NEW, "new_order")),
        (0, 1, "existing_orders", "거절", "승인", Resolution("승인", NEW, "new_order")),
        (-8, 0, "existing_orders", "거절", "승인", Resolution("승인", NEW, "existing_orders")),
        (-8, 0, "new_orders_only", "거절", "승인", Resolution("거절", OLD, "new_orders_only")),
        (-1, 2, "existing_orders", "검토", "거절", Resolution("거절", NEW, "existing_orders")),
        (-1, 2, "new_orders_only", "승인", None, Resolution("승인", OLD, "new_orders_only")),
        (-1, 2, "existing_orders", "승인", None, Resolution("검토", NEW, "missing")),
        (-2, -1, "unspecified", "검토", "승인", Resolution("검토", OLD, "needs_review")),
    ],
    ids=[
        "before-even-if-retroactive",
        "before-unspecified",
        "both-on-effective",
        "after-effective",
        "new-order-takes-precedence",
        "apply-to-existing",
        "protect-existing",
        "ignore-old-review",
        "ignore-new-missing",
        "missing-selected-new",
        "old-needs-review",
    ],
)
def test_one_candidate(purchase_offset, request_offset, transition, old, new, expected):
    case = TransitionInput(
        purchased_on=EFFECTIVE + timedelta(days=purchase_offset),
        requested_on=EFFECTIVE + timedelta(days=request_offset),
        effective_on=EFFECTIVE,
        transition=transition,
        old=old,
        new=new,
    )
    assert resolve_transition(case) == expected


@pytest.mark.parametrize(
    "old, new, expected",
    [
        ("승인", "승인", Resolution("승인", BOTH, "consensus")),
        ("거절", "거절", Resolution("거절", BOTH, "consensus")),
        ("거절", "승인", Resolution("검토", BOTH, "conflict")),
        ("승인", "검토", Resolution("검토", BOTH, "needs_review")),
        ("검토", "거절", Resolution("검토", BOTH, "needs_review")),
        ("검토", "검토", Resolution("검토", BOTH, "needs_review")),
        (None, "승인", Resolution("검토", BOTH, "missing")),
        ("거절", None, Resolution("검토", BOTH, "missing")),
        (None, None, Resolution("검토", BOTH, "missing")),
        ("검토", None, Resolution("검토", BOTH, "missing")),
    ],
    ids=[
        "both-approve",
        "both-deny",
        "longer-window",
        "new-review",
        "old-review",
        "both-review",
        "missing-old",
        "missing-new",
        "both-missing",
        "missing-over-review",
    ],
)
def test_two_candidates(old, new, expected):
    case = TransitionInput(
        purchased_on=EFFECTIVE - timedelta(days=8),
        requested_on=EFFECTIVE,
        effective_on=EFFECTIVE,
        transition="unspecified",
        old=old,
        new=new,
    )
    assert resolve_transition(case) == expected
