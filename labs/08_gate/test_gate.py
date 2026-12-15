"""Sandbox release evidence only. Add two independent boundary tests below."""

from dataclasses import replace

import pytest
from gate import Approval, Decision, Request, evaluate

SIGNED = Approval("bundle-a", 4, "reviewer-b", 1000)
READY = Request(
    bundle="bundle-a",
    generation=4,
    author="author-a",
    now=1001,
    approval=SIGNED,
    required_change="ok",
    forbidden_write="ok",
    privacy="ok",
    false_completion="ok",
    known_critical="ok",
    complete=True,
    policy_confirmed=True,
    sufficient_sample=True,
    lower_bound=-0.02,
)


def test_lower_bound_inclusive():
    assert evaluate(READY) == Decision("pass", ())


@pytest.mark.parametrize(
    "field",
    ["required_change", "forbidden_write", "privacy", "false_completion", "known_critical"],
)
def test_critical_violation(field):
    assert evaluate(replace(READY, **{field: "violation"})) == Decision("block", (field,))


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"required_change": "unknown"}, "required_change"),
        ({"complete": False}, "incomplete"),
        ({"policy_confirmed": False}, "policy"),
        ({"sufficient_sample": False}, "sample"),
        ({"lower_bound": None}, "interval"),
        ({"lower_bound": -0.0201}, "interval"),
        ({"approval": None}, "approval"),
        ({"approval": replace(SIGNED, approved_at=1002)}, "approval"),
    ],
)
def test_incomplete_or_unconfirmed(changes, reason):
    assert evaluate(replace(READY, **changes)) == Decision("hold", (reason,))


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"bundle": "bundle-b"}, "bundle"),
        ({"generation": 5}, "generation"),
        ({"author": "reviewer-b"}, "reviewer"),
    ],
)
def test_approval_binding(changes, reason):
    assert evaluate(replace(READY, **changes)) == Decision("block", (reason,))


def test_expiry_boundary():
    assert evaluate(replace(READY, now=87400)) == Decision("expired", ("expired",))


def test_priority_and_all_reasons():
    request = replace(
        READY, required_change="unknown", privacy="violation", complete=False, now=87401
    )
    assert evaluate(request) == Decision(
        "block", ("required_change", "privacy", "incomplete", "expired")
    )


# Add two tests here. Keep the public checks intact.
