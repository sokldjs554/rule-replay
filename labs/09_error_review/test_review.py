"""Public contract examples. Intervention outcomes here are synthetic."""

import pytest
from review import Finding, Review, classify


@pytest.mark.parametrize(
    ("case", "category", "candidate"),
    [
        (Review(None, "block"), "unverified", "not_applicable"),
        (Review("pass", "hold"), "abstained", "not_applicable"),
        (Review("block", "hold"), "abstained", "not_applicable"),
        (Review("pass", "pass"), "correct", "not_applicable"),
        (Review("block", "block", True, True, False), "correct", "not_applicable"),
        (Review("pass", "block"), "false_block", "unknown"),
        (Review("block", "pass"), "missed_violation", "unknown"),
        (Review("pass", "block", True, False, True), "false_block", "retrieval"),
        (Review("block", "pass", False, True, True), "missed_violation", "tool"),
        (Review("pass", "block", False, False, True), "false_block", "joint"),
        (Review("block", "pass", True, True, True), "missed_violation", "ambiguous"),
        (Review("block", "pass", False, False, False), "missed_violation", "unknown"),
        (Review("pass", "block", True, False, False), "false_block", "inconsistent"),
        (Review("pass", "block", True, None, True), "false_block", "unknown"),
        (Review("block", "pass", False, True, None), "missed_violation", "unknown"),
        (Review("block", "pass", None, False, True), "missed_violation", "unknown"),
    ],
)
def test_review(case, category, candidate):
    assert classify(case) == Finding(category, candidate)


# Add two independent counterexamples here.
