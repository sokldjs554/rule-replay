"""소급 적용 조건과 기한 내 수치 불일치를 검증한다."""

from dataclasses import replace
from datetime import timedelta

from corroboration import propose, rebuild_window
from corroboration_demo import FRESH, FRESH_TRACE, SOURCE, TRACE

from rule_replay.experiments.corroboration_inputs import Proposal
from rule_replay.experiments.policy_focus import WindowFacts


def test_transition_uses_purchase_even_when_receipt_starts_clock():
    source = replace(FRESH, effective_from=FRESH.receipt.date(), transition="unspecified")
    assert source.purchase.date() < source.effective_from == source.receipt.date()
    assert rebuild_window(source) == WindowFacts(86400, 86400, "seconds", True, "uncertain")
    assert propose(FRESH_TRACE, source) == Proposal("검토", "unconfirmed")

    retroactive = replace(source, transition="existing_orders")
    assert rebuild_window(retroactive) == WindowFacts(86400, 86400, "seconds", True, "confirmed")
    assert propose(FRESH_TRACE, retroactive) == Proposal("승인", "corroborated")


def test_same_eligibility_different_measurement():
    earlier = replace(SOURCE, requested=SOURCE.requested - timedelta(minutes=10))
    assert rebuild_window(SOURCE) == WindowFacts(2, 7, "days", True, "confirmed")
    assert rebuild_window(earlier) == WindowFacts(1, 7, "days", True, "confirmed")
    assert propose(TRACE, earlier) == Proposal("검토", "conflict")
    assert propose(TRACE, SOURCE) == Proposal("승인", "corroborated")
