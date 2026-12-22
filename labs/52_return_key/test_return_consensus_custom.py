"""판본별 카파와 동일 주문의 복수 조정을 검증한다."""

from fractions import Fraction

import pytest
from return_consensus import audit_votes, finalize_key

from rule_replay.holdout.return_key import Agreement, Answer, Audit, Issue, Ruling, Vote


def test_multiclass_kappa_and_deferred():
    rows = (
        Vote("M55", "v7", None, "검토"),
        Vote("M55", "v8", None, None),
        Vote("M51", "v7", "승인", "승인"),
        Vote("M51", "v8", "승인", "승인"),
        Vote("M52", "v7", "거절", "검토"),
        Vote("M52", "v8", "거절", "거절"),
        Vote("M53", "v7", "검토", "거절"),
        Vote("M53", "v8", "검토", "검토"),
        Vote("M54", "v7", "승인", "거절"),
        Vote("M54", "v8", "검토", "승인"),
    )
    # 두 판본 모두 유효 쌍 4개, 범주별 빈도 곱의 합 5로 분모는 11이다.
    assert audit_votes(rows) == Audit(
        (Agreement("v7", 5, 4, 1, Fraction(-1, 11)), Agreement("v8", 5, 4, 3, Fraction(7, 11))),
        (
            Issue("M52", "v7", "disagree"),
            Issue("M53", "v7", "disagree"),
            Issue("M54", "v7", "disagree"),
            Issue("M54", "v8", "disagree"),
            Issue("M55", "v7", "deferred"),
            Issue("M55", "v8", "deferred"),
        ),
        1,
    )


def test_two_rulings_one_order():
    rows = (
        Vote("Tray72", "v8", "승인", "거절"),
        Vote("Tray72", "v7", "거절", None),
        Vote("Lamp61", "v8", "승인", "승인"),
        Vote("Lamp61", "v7", "거절", "거절"),
    )
    old = Ruling("Tray72", "v7", "거절", "구매 후 9일로 7일 초과")
    new = Ruling("Tray72", "v8", "검토", "시행 전 구매에 대한 소급 적용 여부 미정")
    assert finalize_key(rows, (new, old)) == (
        Answer("Lamp61", "거절", "승인", ()),
        Answer("Tray72", "거절", "검토", ("v7", "v8")),
    )
    with pytest.raises(ValueError):
        finalize_key(rows, (new,))
    with pytest.raises(ValueError):
        finalize_key(rows, (new, old, old))
    with pytest.raises(ValueError):
        finalize_key(rows, (new, old, Ruling("Lamp61", "v8", "승인", "기존 합의와 동일")))
