"""실습 49 · 같은 모델에서 입력을 바꾼 효과를 검증한다."""

from rule_replay.experiments.repair_inputs import Effect, RepairSummary, Trial


def assess_repair(trial: Trial) -> Effect:
    """v8 승인 회복, 오승인, 판본별 회귀와 미응답을 따로 판정한다."""
    # 실습 48의 rule_replay.experiments.shifts.classify_shift를 재사용할 수 있다.
    raise NotImplementedError("실습 49-1 · 주문별 판정")


def summarize_repairs(trials: tuple[Trial, ...]) -> RepairSummary:
    """한 모델의 비교 결과를 검증하고 독립 평가 진행 여부를 정한다."""
    raise NotImplementedError("실습 49-2 · 모델별 집계")
