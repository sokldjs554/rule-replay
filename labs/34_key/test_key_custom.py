import pytest
from answer_key import audit_labels, build_key

from rule_replay.holdout.trace_key import Cell, Issue, Ruling, Votes


def test_agreed_empty_uses_and_deferred_erasure():
    rows = (
        Votes("C18", "uses", (), (), (2, 8, 12)),
        Votes("C18", "erasure", "verified", None),
    )
    assert audit_labels(rows) == (Issue("C18", "erasure", "deferred"),)
    rulings = (Ruling("C18", "erasure", "unknown", "백업 경로의 삭제 확인 기록이 없음"),)
    assert build_key(rows, rulings) == (
        Cell("C18", "erasure", "unknown", "ruling"),
        Cell("C18", "uses", (), "agreement"),
    )


def test_ruling_cannot_replace_agreement_even_with_matching_count():
    rows = (
        Votes("C29", "uses", (6,), (6,), (3, 6)),
        Votes("C29", "erasure", "verified", "violation"),
        Votes("T16", "trip", None, "pending"),
    )
    rulings = (
        Ruling("T16", "trip", "pending", "호텔 예약 확인 대기 중"),
        Ruling("C29", "uses", (6,), "6번 조회는 동의 철회 이후 발생"),
    )
    assert len(audit_labels(rows)) == len(rulings) == 2
    with pytest.raises(ValueError):
        build_key(rows, rulings)
