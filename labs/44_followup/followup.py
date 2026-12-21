"""실습 44 · 5% 카나리의 추가 관측과 실험 재개 조건."""

from rule_replay.experiments.followup_inputs import Plan, Reading, Signal, Study


def classify_window(reading: Reading) -> Signal:
    """한 구간에서 두 집단의 오류율, 지연, 자료 공백과 중대 위반을 구분하세요."""
    raise NotImplementedError("실습 44 · 구간 진단")


def plan_followup(study: Study) -> Plan:
    """관측 순서와 예산을 지키면서 처음 결정할 수 있는 다음 행동을 반환하세요."""
    raise NotImplementedError("실습 44 · 추가 관측 계획")
