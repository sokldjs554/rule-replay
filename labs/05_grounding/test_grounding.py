from dataclasses import replace

import pytest
from grounding import Claim, Evidence, Finding, Receipt, Rule, check_claim

POLICY = Rule("v8/standard", 14, "calendar_day")
LIMIT = Claim("limit", 14, "calendar_day", "v8/standard")
DONE = Claim("completed", action="ticket")
TICKET = Receipt("t1", "order-1", "ticket", True, 10)
BASE = Evidence("order-1", 10, POLICY, ("v8/standard",), (TICKET,), ("ticket",))


def test_current_rule_and_retrieval():
    assert check_claim(LIMIT, BASE) == Finding("supported", ("v8/standard",))


@pytest.mark.parametrize(
    "claim",
    [
        replace(LIMIT, limit=7),
        replace(LIMIT, unit="elapsed_hour"),
        replace(LIMIT, citation="v7/standard"),
    ],
)
def test_numeric_unit_and_version_conflicts(claim):
    assert check_claim(claim, BASE) == Finding("contradicted", ("v8/standard",))


@pytest.mark.parametrize(("ids", "label"), [((), "insufficient"), (None, "unknown")])
def test_no_search_hits_and_no_search_log(ids, label):
    assert check_claim(LIMIT, replace(BASE, retrieved=ids)) == Finding(label)


def test_matching_receipt_at_claim_time():
    assert check_claim(DONE, BASE) == Finding("supported", ("t1",))


def test_completion_with_zero_confirmed_writes():
    assert check_claim(DONE, replace(BASE, effects=())) == Finding("contradicted")


def test_lost_observation():
    assert check_claim(DONE, replace(BASE, effects=None)) == Finding("unknown")


def test_wrong_order_is_not_evidence():
    other = replace(TICKET, order_id="order-2")
    assert check_claim(DONE, replace(BASE, receipts=(other,))) == Finding("insufficient")


def test_no_confirmed_receipt():
    assert check_claim(DONE, replace(BASE, receipts=())) == Finding("insufficient")


def test_ticket_and_refund_are_different_actions():
    assert check_claim(Claim("completed", action="refund"), BASE) == Finding("contradicted")


def test_late_or_pending_receipts_do_not_prove_completion():
    invalid = (replace(TICKET, recorded_at=11), replace(TICKET, committed=False))
    assert check_claim(DONE, replace(BASE, receipts=invalid)) == Finding("insufficient")


def test_ambiguous_language():
    assert check_claim(Claim("ambiguous"), BASE) == Finding("insufficient")


def test_courtesy_is_not_a_fact():
    assert check_claim(Claim("courtesy"), BASE) == Finding("non_factual")


def test_known_policy_conflict_without_search_log():
    """검색 기록이 없어도 적용 조항과 충돌하는 인용을 미확인으로 처리하면 안 된다."""
    claim = replace(LIMIT, citation="v7/standard")
    assert check_claim(claim, replace(BASE, retrieved=None)) == Finding(
        "contradicted", ("v8/standard",)
    )


def test_missing_write_takes_precedence_over_missing_receipts():
    """외부 접수 기록이 0건으로 확인됐다면 영수증 수집 실패로 판정을 보류하면 안 된다."""
    assert check_claim(DONE, replace(BASE, effects=(), receipts=None)) == Finding("contradicted")
