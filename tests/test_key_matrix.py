"""Independent finite-domain check of agreement preservation and seat symmetry."""

from dataclasses import replace
from itertools import product

from rule_replay.holdout.answer_key import audit_labels, build_key
from rule_replay.holdout.trace_key import Cell, Issue, Ruling, Votes


def test_all_10000_small_ballots_in_both_directions():
    trip = (None, "unknown", "pending", "resolved", "violation")
    uses = (None, (), (2,), (4,), (2, 4))
    erased = (None, "unknown", "verified", "violation")
    for ta, tb, ua, ub, ea, eb in product(trip, trip, uses, uses, erased, erased):
        rows = (
            Votes("C", "erasure", ea, eb),
            Votes("C", "uses", ua, ub, (2, 4)),
            Votes("T", "trip", ta, tb),
        )
        issues, rulings, cells = [], [], []
        for row, fallback in zip(rows, ("unknown", (2,), "pending"), strict=True):
            key = row.case_id, row.field
            if row.a == row.b and row.a is not None:
                cells.append(Cell(*key, row.a, "agreement"))
            else:
                reason = "deferred" if None in (row.a, row.b) else "disagree"
                issues.append(Issue(*key, reason))
                rulings.append(Ruling(*key, fallback, "synthetic"))
                cells.append(Cell(*key, fallback, "ruling"))
        swapped = tuple(replace(r, a=r.b, b=r.a) for r in reversed(rows))
        assert audit_labels(rows) == audit_labels(swapped) == tuple(issues)
        assert build_key(rows, tuple(rulings)) == tuple(cells)
        assert build_key(swapped, tuple(reversed(rulings))) == tuple(cells)
