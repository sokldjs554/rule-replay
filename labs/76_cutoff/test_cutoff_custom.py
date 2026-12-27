"""한 시각만 겹치는 구간과 서로 떨어진 구간을 검증한다."""

from dataclasses import replace

from cutoff import audit_cutoff, certify_span

from rule_replay.experiments.handoff_closure_inputs import Finding
from rule_replay.experiments.handoff_cutoff_inputs import Coverage, Pair, Scan, Span
from rule_replay.experiments.handoff_finalize_inputs import Guard
from rule_replay.experiments.handoff_inputs import Notice, ticket_for
from rule_replay.experiments.handoff_snapshot_inputs import Head
from rule_replay.experiments.handoff_trial import example
from rule_replay.experiments.reservation_inputs import State
from rule_replay.experiments.triage_inputs import Proof


def _case(incident, binding, first_order_at, last_order_at):
    event = example()
    item = replace(event.intent, binding=binding)
    ticket = ticket_for(replace(event, incident=incident, intent=item))
    guard = Guard(ticket, 3, binding, item.key, item.revision + 1)
    head = Head(1, Notice(ticket, "recorded"), 3, 3)
    proof = Proof(binding, "primary", State(guard.revision, item.key))
    first = Scan(first_order_at - 2, head, first_order_at, proof)
    last = Scan(last_order_at + 2, head, last_order_at, proof)
    return guard, Pair(incident, first, last)


def test_common_interval_is_one_tick():
    a, row_a = _case("a" * 64, "1" * 64, 3, 9)
    b, row_b = _case("b" * 64, "2" * 64, 7, 13)
    closed = Finding("resolved", "closed")
    outside = Finding("unknown", "outside")

    assert audit_cutoff((a, b), (row_a, row_b), 8) == Coverage((closed, closed), 8, 8)
    assert audit_cutoff((a, b), (row_a, row_b), 9) == Coverage((outside, closed), 8, 8)


def test_disjoint_even_when_each_case_is_closed():
    a, row_a = _case("a" * 64, "1" * 64, 3, 9)
    b, row_b = _case("b" * 64, "2" * 64, 9, 13)
    closed = Finding("resolved", "closed")
    outside = Finding("unknown", "outside")

    assert certify_span(a, row_a.first, row_a.last) == Span(closed, 4, 8)
    assert certify_span(b, row_b.first, row_b.last) == Span(closed, 10, 12)
    assert audit_cutoff((a, b), (row_b, row_a), 10) == Coverage((outside, closed), None, None)
