"""실습 54 · 질문을 제거했을 때의 변화와 위험을 평가한다."""

from rule_replay.experiments.probe_inputs import Audit, Finding, Trial


def diagnose(row: Trial) -> Finding:
    """원래 처리 결과를 보존하고, 질문 제거 결과는 관찰용으로 분리한다."""
    raise NotImplementedError("실습 54-1 · 신호 분류와 오승인 검사")


def audit_probe(rows: tuple[Trial, ...]) -> Audit:
    """두 판본을 짝짓고, 판본별 건수와 회복한 주문 수를 구분한다."""
    raise NotImplementedError("실습 54-2 · 중복 없는 집계와 후속 실험 판단")
