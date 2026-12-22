"""실습 50 · 정책 근거로 오판을 막고 기존에 회복한 승인을 추적한다."""

from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.safeguard_inputs import Audit, Check, Replay
from rule_replay.models import Outcome


def check_prediction(facts: WindowFacts, prediction: Outcome | None) -> Check:
    """정답표 없이 한 판본의 수치와 적용 여부만 사용한다."""
    raise NotImplementedError("실습 50-1 · 판본별 정책 대조")


def audit_safeguards(rows: tuple[Replay, ...]) -> Audit:
    """한 모델의 세 실행을 비교하고 회복한 승인과 남은 위험을 집계한다."""
    # 실습 49의 assess_repair와 Trial을 재사용할 수 있다.
    raise NotImplementedError("실습 50-2 · 승인 유지와 회귀 검증")
