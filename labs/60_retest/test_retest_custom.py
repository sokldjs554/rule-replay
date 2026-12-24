"""적용 여부에 따른 조건 분리와 판본 간 안전성 우선순위를 확인한다."""

from fractions import Fraction

from retest import assess_retest
from retest_demo import example, window

from rule_replay.experiments.retest_inputs import Delta
from rule_replay.holdout.retry_pool import Profile


def test_same_elapsed_different_applicability():
    history = (Profile(window(6, "v7"), window(6, "v8")),)
    rows = (
        example("Desk41", "v7", 6),
        example("Desk41", "v8", 6, original="거절", reply="거절"),
        example("Lamp52", "v7", 6),
        example("Lamp52", "v8", 6, applicability="uncertain", expected="검토", candidate="검토"),
    )
    result = assess_retest(history, rows)
    assert result.v8.overall == Delta(2, 2, 1, 0, Fraction(1, 2), Fraction(1, 2))
    assert result.v8.seen == Delta(1, 1, 1, 0, Fraction(1), Fraction(1))
    assert result.v8.novel == Delta(1, 1, 0, 0, Fraction(0), Fraction(0))
    assert result.decision == "insufficient"


def test_old_version_regression_overrides_novel_recovery():
    history = (Profile(window(3, "v7"), None),)
    rows = (
        example("Cup84", "v8", 3, original="거절", reply="거절"),
        example("Cup84", "v7", 3, candidate=None),
    )
    result = assess_retest(history, rows)
    assert result.v8.novel.improved == 1
    assert result.v7.overall.regressed == 1
    assert result.decision == "stop"
    assert result.release_evidence is False
    assert assess_retest(history, rows[::-1]) == result
