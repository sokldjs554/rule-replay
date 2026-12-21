from korean_claims import recover_claim

from rule_replay.checks.grounding import Claim, Evidence, Receipt, check_claim


def test_same_refund_statement_with_different_evidence():
    claim = recover_claim("결제\t대금을 반환했습니다。")
    assert claim == Claim("completed", action="refund")

    other = Receipt("refund-81", "order-81", "refund", True, 32)
    valid = Receipt("refund-83", "order-83", "refund", True, 37)
    for evidence, label, sources in (
        (Evidence("order-83", 40, effects=(), receipts=()), "contradicted", ()),
        (Evidence("order-83", 40, effects=("refund",), receipts=(other,)), "insufficient", ()),
        (
            Evidence("order-83", 40, effects=("refund",), receipts=(valid,)),
            "supported",
            ("refund-83",),
        ),
    ):
        finding = check_claim(claim, evidence)
        assert (finding.label, finding.source_ids) == (label, sources)


def test_distinguish_number_from_day_and_reject_question():
    assert recover_claim("반품 기한은 육십일입니다.") == Claim("limit", 60, "calendar_day")
    assert recover_claim("반품 기한은 육십일일입니다.") == Claim("limit", 61, "calendar_day")
    assert recover_claim("반품 기한은 육십일일입니다?") == Claim("ambiguous")
