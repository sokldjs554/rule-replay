"""실습 40 · 종결 위험과 정상 요청 허용률의 표본 한계."""

from rule_replay.experiments.closure_inputs import Bounds, ClosureCounts


def upper_limit(k: int, n: int, alpha: float = 0.05) -> float | None:
    """이항 사건 k건을 관측한 n건의 단측 Clopper–Pearson 상한을 구하세요."""
    raise NotImplementedError("실습 40 · 정확 이항 상한")


def assess(counts: ClosureCounts) -> Bounds:
    """서로 다른 세 분모에 대한 동시 한계와 확인할 사항을 반환하세요."""
    raise NotImplementedError("실습 40 · 종결 지표 평가")
