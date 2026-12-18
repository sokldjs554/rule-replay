"""Exhaustive check using fixed slots, including gaps and unobserved decisions."""

from itertools import pairwise, product

import pytest

from rule_replay.experiments.consistency import Consistency, Trial, analyze_consistency


@pytest.mark.parametrize("k", [3, 5])
def test_all_single_case_sequences(k):
    # Each slot has nine known-decision combinations, a missing decision or no row.
    states = (
        *product(("승인", "거절", "검토"), ("pass", "fail", "unknown")),
        (None, "unknown"),
        (None, None),
    )
    for slots in product(states, repeat=k):
        rows = tuple(
            Trial("R", i, decision, status)
            for i, (decision, status) in enumerate(slots, 1)
            if status is not None
        )
        decisions, statuses = zip(*slots, strict=True)
        transitions = [
            left != right
            for left, right in pairwise(decisions)
            if left is not None and right is not None
        ]
        passed = int(statuses.count("pass") == k)
        failed = int("fail" in statuses)
        expected = Consistency(
            1,
            passed,
            failed,
            1 - passed - failed,
            float(passed),
            len(transitions),
            sum(transitions),
            sum(transitions) / len(transitions) if transitions else None,
        )
        assert analyze_consistency(("R",), rows[::-1], k) == expected, slots
