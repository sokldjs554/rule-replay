"""쌍 단위 집계에서 드러나지 않는 요청별 차이를 검증한다."""

from model_switch import audit_switch
from switch_demo import pair

from rule_replay.experiments.switch_inputs import Match, Table


def test_opposite_mistakes_become_correct_at_different_stages():
    reference = pair(37, late="승인")
    challenger = pair(37, early="거절", retry="거절")
    result = audit_switch((Match(reference, challenger),))

    assert result.raw == Table(0, 0, 0, 1, 1, 0)
    assert result.shadow == Table(0, 1, 0, 0, 0, 0)
    assert result.final == Table(1, 0, 0, 0, 0, 0)
    assert (result.by_shadow, result.by_final) == (1, 1)
    assert (result.gained, result.lost, result.missing) == (0, 0, 0)
    assert result.decision == "no_gain"
    assert result.release_evidence is False


def test_neither_pair_correct_but_one_request_regresses():
    reference = pair(53, early="검토", final_in="검토")
    challenger = pair(53, early="검토", late="검토", final_in="검토", final_out="검토")
    rows = (Match(reference, challenger), Match(pair(119), pair(119)))
    result = audit_switch(rows)

    assert result.final == Table(1, 0, 0, 1, 0, 0)
    assert result.lost == 1
    assert result.gained == 0
    assert result.decision == "stop"
    assert result.release_evidence is False
    assert audit_switch(rows[::-1]) == result
