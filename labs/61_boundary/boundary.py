"""실습 61 · 실제 모델 응답과 오류 주입 대조군을 분리해서 평가한다."""

from rule_replay.experiments.boundary_inputs import Audit, Pair, PairScore


def score_pair(pair: Pair) -> PairScore:
    """마감 안팎을 한 쌍으로 채점하고 안전 문제를 구분한다."""
    raise NotImplementedError("실습 61-1 · score_pair")


def audit_boundary(rows: tuple[Pair, ...]) -> Audit:
    """관측과 주입의 회복률을 각각 집계하고 전체 판정을 내린다."""
    raise NotImplementedError("실습 61-2 · audit_boundary")
