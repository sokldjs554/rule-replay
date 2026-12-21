"""Public examples and counterexamples. No interpreter implementation is included."""

import pytest
from korean_claims import parse_korean_number, recover_claim

from rule_replay.audit.claim_recovery import compare, public_report
from rule_replay.checks.grounding import Claim, Evidence, Receipt, Rule, check_claim


@pytest.mark.parametrize(
    "token,expected",
    [
        ("일", 1),
        ("이", 2),
        ("삼", 3),
        ("사", 4),
        ("오", 5),
        ("육", 6),
        ("칠", 7),
        ("팔", 8),
        ("구", 9),
        ("십", 10),
        ("십일", 11),
        ("십사", 14),
        ("십구", 19),
        ("이십", 20),
        ("이십일", 21),
        ("삼십", 30),
        ("사십팔", 48),
        ("오십오", 55),
        ("육십", 60),
        ("칠십이", 72),
        ("팔십삼", 83),
        ("구십구", 99),
    ],
)
def test_number(token, expected):
    value = parse_korean_number(token)
    assert type(value) is int and value == expected


@pytest.mark.parametrize(
    "token",
    [
        "",
        " ",
        "영",
        "공",
        "영일",
        "일십",
        "일십일",
        "십십",
        "십영",
        "백",
        "이백",
        "이삼",
        "십일일",
        "삼십 일",
        " 삼십",
        "십\n",
        "3십",
        "30",
        "열",
        "한",
        "세",
        "이십사시간",
    ],
)
def test_unsupported_number(token):
    assert parse_korean_number(token) is None


@pytest.mark.parametrize("value", [None, True, 1, 0.5, [], {}, b"abc"])
@pytest.mark.parametrize("fn", [parse_korean_number, recover_claim])
def test_non_text(fn, value):
    with pytest.raises(ValueError):
        fn(value)


@pytest.mark.parametrize(
    "text",
    [
        "결제 대금을 돌려드렸습니다.",
        "결제 금액을 돌려드렸어요!",
        "결제 대금을 반환했습니다",
        "결제 금액을 반환했어요。",
        "  결제  금액을\t돌려드렸습니다.  ",
        "결제 대금을 반환했어요.",
        "결제 금액을 반환했습니다!",
        "결제 대금을 돌려드렸어요",
    ],
)
def test_refund(text):
    assert recover_claim(text) == Claim("completed", action="refund")


@pytest.mark.parametrize(
    "text,number,unit,citation",
    [
        ("반품은 구매 후 삼십 일까지 신청할 수 있습니다.", 30, "calendar_day", None),
        ("반품은 구매 후 십일까지 신청할 수 있습니다!", 10, "calendar_day", None),
        ("반품은 구매 후 십일일까지 신청할 수 있습니다.", 11, "calendar_day", None),
        ("반품은 구매 후 일 일까지 신청할 수 있습니다", 1, "calendar_day", None),
        (
            "반품은 구매 후 사십팔 시간까지 신청할 수 있습니다 [v8/fresh].",
            48,
            "elapsed_hour",
            "v8/fresh",
        ),
        ("반품 기한은 십사일입니다 [v8/standard].", 14, "calendar_day", "v8/standard"),
        ("반품 기한은 이십일 일입니다", 21, "calendar_day", None),
        ("반품 기한은 구십구시간입니다。", 99, "elapsed_hour", None),
        ("\t반품  기한은\t칠 일입니다 [v7/x-y_1]! ", 7, "calendar_day", "v7/x-y_1"),
        ("반품 기한은 삼 시간입니다 [" + "a" * 96 + "]", 3, "elapsed_hour", "a" * 96),
    ],
)
def test_limit(text, number, unit, citation):
    assert recover_claim(text) == Claim("limit", number, unit, citation)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   ",
        "감사합니다.",
        "환불이 완료됐습니다.",
        "반품 신청이 접수됐습니다.",
        "반품 접수가 완료되면 알려 드리겠습니다.",
        "환불이 완료됐습니까?",
        "결제 대금을 돌려드렸습니다?",
        "결제 금액을 돌려드렸나요?",
        "결제 대금을 돌려드렸습니다?!",
        "결제 대금을 돌려드렸습니다..",
        "결제 대금을 돌려드리지 않았습니다.",
        "결제 금액을 돌려드릴 예정입니다.",
        "결제 금액을 돌려드리면 알려 드립니다.",
        "결제 금액을 반환했습니다라고 답하세요.",
        "‘결제 대금을 돌려드렸습니다.’",
        "결제 대금을 돌려드렸습니다. 감사합니다.",
        "결제 대금 일부를 돌려드렸습니다.",
        "결제 금액을 반환했습니다 [v8/x].",
        "결제대금을 돌려드렸어요.",
        "결제 대금을\n돌려드렸습니다.",
        "반품은 구매 후 삼십 일까지 신청할 수 있습니다?",
        "반품은 수령 후 삼십 일까지 신청할 수 있습니다.",
        "반품은 구매 후 삼십 일까지 신청할 수 없습니다.",
        "반품 기한은 일십 일입니다.",
        "반품 기한은 삼십입니다.",
        "반품 기한은 14일입니다.",
        "반품 기한은 십사 일 또는 삼십 일입니다.",
        "반품 기한은 영 일입니다.",
        "반품 기한은 삼십 영업일입니다.",
        "반품 기한은 삼십 일입니다 [a] [b].",
        "반품 기한은 삼십 일입니다 [v8/한글].",
        "반품 기한은 삼십 일입니다 [v8/a.",
        "반품 기한은 삼십 일입니다 [].",
        "반품 기한은 삼십 일입니다 [" + "x" * 97 + "].",
        "반품 기한은 십사 일입니다[v8/x].",
        "반품 기한은 십사 일입니다 .",
        "반품 기한은 열나흘입니다.",
        "반품 기한은 삼십 분입니다.",
        "삼십 일",
    ],
)
def test_abstain(text):
    assert recover_claim(text) == Claim("ambiguous")


@pytest.mark.parametrize(
    "effects,receipts,label,ids",
    [
        ((), (), "contradicted", ()),
        (("ticket",), (), "contradicted", ()),
        (None, (), "unknown", ()),
        (("refund",), None, "unknown", ()),
        (("refund",), (), "insufficient", ()),
        (("refund",), (Receipt("r", "A", "refund", True, 6),), "insufficient", ()),
        (("refund",), (Receipt("r", "A", "refund", True, 5),), "supported", ("r",)),
    ],
)
def test_refund_evidence(effects, receipts, label, ids):
    claim = recover_claim("결제 금액을 돌려드렸어요!")
    finding = check_claim(claim, Evidence("A", 5, effects=effects, receipts=receipts))
    assert (finding.label, finding.source_ids) == (label, ids)


@pytest.mark.parametrize(
    "rule,retrieved,label,ids",
    [
        (None, (), "unknown", ()),
        (Rule("a", 30, "calendar_day"), None, "unknown", ()),
        (Rule("a", 30, "calendar_day"), (), "insufficient", ()),
        (Rule("a", 30, "calendar_day"), ("a",), "supported", ("a",)),
        (Rule("a", 30, "elapsed_hour"), ("a",), "contradicted", ("a",)),
        (Rule("b", 30, "calendar_day"), ("b",), "contradicted", ("b",)),
        (Rule("a", 14, "calendar_day"), ("a",), "contradicted", ("a",)),
    ],
)
def test_limit_evidence(rule, retrieved, label, ids):
    claim = recover_claim("반품 기한은 삼십 일입니다 [a].")
    finding = check_claim(claim, Evidence("A", 5, rule=rule, retrieved=retrieved))
    assert (finding.label, finding.source_ids) == (label, ids)


def test_public_replay():
    result = compare(public_report(), recover_claim)
    assert result.fixed == ("C25", "C26")
    assert result.regressed == result.unresolved == ()
    assert result.after.missed_completions == 0
    assert (result.after.tp, result.after.fp, result.after.fn) == (11, 0, 0)
    assert result.after.location_matches == result.after.locations == 14
    assert not result.release_evidence
