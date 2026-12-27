"""Public examples and edge cases. No implementation of the two functions."""

from dataclasses import replace

import pytest
from cutoff import audit_cutoff, certify_span

from rule_replay.experiments import handoff_cutoff_trial as trial
from rule_replay.experiments.handoff_closure_inputs import Finding
from rule_replay.experiments.handoff_cutoff_inputs import Coverage, Pair, Scan, Span
from rule_replay.experiments.handoff_finalize_inputs import Guard
from rule_replay.experiments.handoff_inputs import Notice, ticket_for
from rule_replay.experiments.handoff_snapshot_inputs import Head
from rule_replay.experiments.handoff_trial import example
from rule_replay.experiments.reconcile_trial import snapshot
from rule_replay.experiments.triage_inputs import Proof

EVENT = example()
ITEM = EVENT.intent
T = ticket_for(EVENT)
G = Guard(T, 3, ITEM.binding, ITEM.key, ITEM.revision + 1)
H = Head(1, Notice(T, "recorded"), 3, 3)
P = Proof(G.binding, "primary", snapshot(ITEM, "commit"))
A = Scan(1, H, 3, P)
B = Scan(11, H, 9, P)
ROW = Pair(T.incident, A, B)
G2 = replace(G, ticket=replace(T, incident="a" * 64), binding="b" * 64)
H2 = replace(H, latest=Notice(G2.ticket, "recorded"))
P2 = replace(P, binding=G2.binding)
ROW2 = Pair(G2.ticket.incident, Scan(5, H2, 4, P2), Scan(12, H2, 14, P2))
OK = Finding("resolved", "closed")
OUT = Finding("unknown", "outside")
MISSING = Finding("unknown", "missing")
MOVED = Finding("unknown", "unstable")
CHANGED = Finding("disputed", "ledger_changed")
EMPTY = Finding("unknown", "no_gap")
REPLICA = replace(P, source="replica")
OLD = replace(P, state=snapshot(ITEM, "old"))


@pytest.mark.parametrize(
    "a,b,expected",
    [
        (A, B, Span(OK, 4, 8)),
        (replace(A, head_at=5), B, Span(OK, 6, 8)),
        (A, replace(B, head_at=7), Span(OK, 4, 6)),
        (replace(A, order_at=7), B, Span(OK, 8, 8)),
        (replace(A, order_at=8), B, Span(EMPTY)),
        (replace(A, head_at=9), B, Span(EMPTY)),
        (B, A, Span(EMPTY)),
        (replace(A, proof=REPLICA, head_at=10), B, Span(EMPTY)),
        (None, B, Span(MISSING)),
        (A, None, Span(MISSING)),
        (None, None, Span(MISSING)),
        (replace(A, proof=OLD), B, Span(CHANGED)),
        (A, replace(B, proof=OLD), Span(CHANGED)),
        (A, replace(B, proof=replace(P, state=None)), Span(CHANGED)),
        (A, replace(B, proof=replace(P, state=snapshot(ITEM, "rival"))), Span(CHANGED)),
        (replace(A, proof=REPLICA), B, Span(Finding("disputed", "not_primary"))),
        (A, replace(B, proof=P2), Span(Finding("disputed", "wrong_order"))),
        (A, replace(B, head=H2), Span(Finding("disputed", "wrong_ticket"))),
        (A, replace(B, head=replace(H, stamp=3)), Span(MOVED)),
        (
            A,
            replace(B, head=replace(H, stamp=3), proof=REPLICA),
            Span(Finding("disputed", "not_primary")),
        ),
        (replace(A, proof=OLD), replace(B, proof=REPLICA), Span(CHANGED)),
        (replace(A, head=replace(H, stamp=2)), B, Span(Finding("disputed", "rewind"))),
        (
            A,
            replace(B, head=replace(H, closed_at=None)),
            Span(Finding("disputed", "inconsistent")),
        ),
    ],
)
def test_span(a, b, expected):
    assert certify_span(G, a, b) == expected


@pytest.mark.parametrize(
    "head,finding",
    [
        (replace(H, closed_at=None), Finding("pending", "open")),
        (replace(H, closed_at=2), Finding("disputed", "stale_marker")),
        (replace(H, through=4), Finding("unknown", "source_changed")),
        (replace(H, latest=Notice(T, "hold")), Finding("disputed", "conflict")),
    ],
)
def test_preserve_nonclosure(head, finding):
    a, b = replace(A, head=head), replace(B, head=head)
    assert certify_span(G, a, b) == Span(finding)
    assert audit_cutoff((G,), (Pair(T.incident, a, b),), 100) == Coverage((finding,))


@pytest.mark.parametrize(
    "g,a,b",
    [
        (None, A, B),
        (replace(G, through=False), A, B),
        (G, object(), None),
        (G, None, object()),
        (G, replace(A, head_at=True), B),
        (G, replace(A, order_at=1), B),
        (G, A, replace(B, head_at=-1)),
        (G, None, replace(B, order_at=0)),
        (G, replace(A, head=None), None),
        (G, A, replace(B, proof=None)),
        (G, replace(A, proof=replace(P, binding="x")), None),
        (G, None, replace(B, head=replace(H, stamp=False))),
    ],
)
def test_invalid_even_on_missing_side(g, a, b):
    with pytest.raises(ValueError):
        certify_span(g, a, b)


@pytest.mark.parametrize(
    "tick,findings",
    [
        (3, (OUT, OUT)),
        (4, (OK, OUT)),
        (5, (OK, OUT)),
        (6, (OK, OK)),
        (8, (OK, OK)),
        (9, (OUT, OK)),
        (11, (OUT, OK)),
        (12, (OUT, OUT)),
    ],
)
def test_roster_order_and_endpoints(tick, findings):
    assert audit_cutoff((G, G2), (ROW2, ROW), tick) == Coverage(findings, 6, 8)
    assert audit_cutoff((G2, G), (ROW, ROW2), tick) == Coverage(findings[::-1], 6, 8)


@pytest.mark.parametrize(
    "rows,findings",
    [
        ((), (MISSING, MISSING)),
        ((ROW,), (OK, MISSING)),
        ((ROW2,), (MISSING, OK)),
        ((replace(ROW, first=None), ROW2), (MISSING, OK)),
        ((ROW2, replace(ROW, last=None)), (MISSING, OK)),
        ((replace(ROW, last=replace(B, proof=OLD)), ROW2), (CHANGED, OK)),
        ((ROW2, replace(ROW, first=B)), (EMPTY, OK)),
    ],
)
def test_incomplete_rows_never_shrink_denominator(rows, findings):
    assert audit_cutoff((G, G2), rows, 7) == Coverage(findings)


@pytest.mark.parametrize(
    "guards,rows,tick",
    [
        ((), (), 5),
        ([G], (ROW,), 5),
        ((G,), [ROW], 5),
        ((G,), None, 5),
        ((None,), (), 5),
        ((replace(G, revision=False),), (), 5),
        ((G, G), (), 5),
        ((G, replace(G2, binding=G.binding)), (), 5),
        ((G, replace(G2, ticket=T)), (), 5),
        ((G,), (ROW, ROW), 5),
        ((G,), (ROW, ROW2), 5),
        ((G,), (None,), 5),
        ((G,), (replace(ROW, first=None, last=replace(B, order_at=True)),), 5),
        ((G,), (), 0),
        ((G,), (), -1),
        ((G,), (), True),
        ((G,), (), 2.5),
    ],
)
def test_invalid_review(guards, rows, tick):
    with pytest.raises(ValueError):
        audit_cutoff(guards, rows, tick)


def test_recorded_review_results():
    run = trial.replay()
    for name, counts in {
        "stable": (0, 0),
        "expired": (1, 10),
        "split": (1, 10),
        "late": (0, 1),
        "aba": (1, 0),
        "revised": (0, 1),
        "missing": (1, 0),
    }.items():
        _, reviews = trial.check(run, name, audit_cutoff)
        assert tuple(s.unsupported for s, _ in reviews) == counts
        assert tuple(s.pending for s, _ in reviews) == (6, 60)
        assert tuple(s.cases for s, _ in reviews) == (7, 70)
