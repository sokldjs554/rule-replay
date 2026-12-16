"""Compare with the exact probability for two independently sampled reviewer rows."""

from fractions import Fraction
from itertools import product

from rule_replay.reviews.agreement import Agreement, measure


def reference(pairs):
    rows = [(a, b) for a, b in pairs if a is not None and b is not None]
    n = len(rows)
    if not n:
        return Agreement(0, len(pairs), None, None, None, ())
    disputes = tuple(str(i) for i, (a, b) in enumerate(pairs) if a and b and a != b)
    observed = Fraction(sum(a == b for a, b in rows), n)
    expected = Fraction(sum(a == b for a, _ in rows for _, b in rows), n**2)
    kappa = None if expected == 1 else float((observed - expected) / (1 - expected))
    return Agreement(n, len(pairs) - n, float(observed), float(expected), kappa, disputes)


def test_all_ballot_pairs_up_to_four_cases():
    choices = ("승인", "거절", "검토", None)
    for size in range(5):
        for pairs in product(product(choices, repeat=2), repeat=size):
            left = {str(i): a for i, (a, _) in enumerate(pairs)}
            right = {str(i): b for i, (_, b) in enumerate(pairs)}
            assert measure(left, right) == reference(pairs)
