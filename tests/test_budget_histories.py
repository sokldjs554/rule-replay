"""Compare short interleaved histories with an independent per-job reference."""

from itertools import product

import pytest

from rule_replay.experiments.budget import Budget, Event, check_budget


def test_short_histories():
    # Zero vs nonzero amounts cover conflicting retries and free settlements.
    alphabet = [Event(*row) for row in product(("a", "b"), ("reserve", "settle"), (0, 3))]
    for length in range(6):
        for rows in product(alphabet, repeat=length):
            spent = held = 0
            for job in ("a", "b"):
                entries = [row for row in rows if row.job == job]
                if not entries:
                    continue
                # Identical retransmissions collapse to their first occurrence.
                firsts = list(dict.fromkeys(entries))
                kinds = [row.kind for row in firsts]
                if kinds == ["reserve"]:
                    held += firsts[0].amount
                elif kinds == ["reserve", "settle"]:
                    spent += firsts[1].amount
                else:
                    with pytest.raises(ValueError):
                        check_budget(5, rows, 2)
                    break
            else:
                used = spent + held
                expected = Budget(spent, held, 5 - used, max(0, used - 3), used <= 3)
                assert check_budget(5, rows, 2) == expected, rows
