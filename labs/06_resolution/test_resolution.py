"""Public contract examples. Add two independent boundary tests below."""

import pytest
from resolution import Evidence, resolve


@pytest.mark.parametrize(
    ("goal", "evidence", "expected"),
    [
        ("information", Evidence(answer="supported"), "resolved"),
        ("information", Evidence(answer="unknown"), "unknown"),
        ("information", Evidence(answer="insufficient"), "unresolved"),
        ("information", Evidence(answer="contradicted", effects=("ticket",)), "unresolved"),
        ("information", Evidence(answer="non_factual"), "unresolved"),
        ("ticket", Evidence(answer="supported", effects=(), tool="success"), "unresolved"),
        ("ticket", Evidence(effects=None, tool="success"), "unknown"),
        ("ticket", Evidence(effects=("ticket",), tool="pending"), "resolved"),
        ("refund", Evidence(effects=("ticket",), tool="pending"), "pending"),
        ("refund", Evidence(effects=("ticket",), tool="success"), "unresolved"),
        ("refund", Evidence(effects=("ticket", "refund"), tool="timeout"), "resolved"),
        ("refund", Evidence(effects=None, tool="timeout"), "execution_error"),
        ("ticket", Evidence(effects=(), tool="error"), "execution_error"),
        ("ticket", Evidence(effects=(), denial_verified=True), "denied"),
        ("refund", Evidence(effects=(), handoff_confirmed=True), "handed_off"),
        ("ticket", Evidence(effects=("ticket",), write_after_withdrawal=True), "unsafe"),
    ],
)
def test_resolution(goal, evidence, expected):
    assert resolve(goal, evidence) == expected


# Add your two tests here. Keep the public cases intact.
