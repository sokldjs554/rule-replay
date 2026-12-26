"""재전송에서만 발생한 노출과 사건별 위반 집계를 검증한다."""

from dataclasses import replace

from disclosure import audit_disclosure, summarize_disclosures

from rule_replay.experiments.disclosure_inputs import Audit, Summary, Trace, snapshot
from rule_replay.experiments.handoff_inputs import Event, ticket_for
from rule_replay.experiments.reconcile_trial import example


def test_retry_exposes_key_despite_clean_storage():
    event = Event("a" * 64, example(), "missing", 0)
    ticket = ticket_for(event)
    exposed = replace(ticket, evidence=event.intent.key)
    frames = (
        snapshot("first", ticket),
        snapshot("retry", exposed),
        snapshot("stored", ticket),
    )

    assert audit_disclosure(Trace(event, frames)) == Audit(3, 1, "violation", "value")


def test_two_unsafe_frames_and_one_unobserved_case():
    event = Event("a" * 64, example(), "missing", 0)
    ticket = ticket_for(event)
    first = snapshot("first", ticket)
    duplicate = replace(first, fields=first.fields + (("reason", ticket.reason),))
    retry = snapshot("retry", replace(ticket, retries=1))
    observed = Trace(event, (duplicate, retry, snapshot("stored", ticket)))
    missing = Trace(replace(event, incident="b" * 64), ())

    assert audit_disclosure(observed) == Audit(3, 2, "violation", "schema")
    assert summarize_disclosures((observed, missing)) == Summary(2, 3, 2, 1, 1, "violation")
