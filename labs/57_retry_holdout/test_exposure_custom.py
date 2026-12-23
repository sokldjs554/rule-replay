"""과거 주문의 조건 조합과 후보 간 조건 중복을 검증한다."""

from exposure import audit_holdout, classify_exposure
from exposure_demo import days

from rule_replay.holdout.retry_pool import Candidate, Coverage, Profile, Report


def test_same_order_or_different_orders():
    target = days(6)
    separate = (Profile(target.v7, None), Profile(days(12).v7, target.v8))
    together = (*separate, target)
    for history in (separate, separate[::-1]):
        assert classify_exposure(history, target) == "recombined"
    for history in (together, together[::-1]):
        assert classify_exposure(history, target) == "paired"


def test_repeated_facts_and_blocked_order():
    history = (days(3),)
    shared = days(9)
    candidates = (
        Candidate("Mug61", "general_0_7", Profile(days(3).v7, shared.v8), "review"),
        Candidate("Desk72", "general_8_14", shared, "blocked"),
        Candidate("Book83", "general_8_14", shared, "clear"),
    )
    expected = Report(
        groups=(
            Coverage("general_0_7", 1, 1, v7_only=1),
            Coverage("general_8_14", 2, 1, unseen=2),
            Coverage("general_15_plus", 0, 0),
            Coverage("transition", 0, 0),
            Coverage("fresh_to_48h", 0, 0),
            Coverage("fresh_after_48h", 0, 0),
        ),
        blocked=1,
        review=1,
        novel_v8=3,
        distinct_novel_v8=1,
        decision="blocked",
        release_evidence=False,
    )
    assert audit_holdout(history, candidates) == expected
    assert audit_holdout(history, candidates[::-1]) == expected
