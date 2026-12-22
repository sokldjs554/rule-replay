"""실습 47 · 공개 데모의 응답과 연속 관측을 판정한다."""

from rule_replay.showcase.delivery import Decision, Probe, RoundResult


def classify_round(probe: Probe) -> RoundResult:
    """파일별 차단과 재시도 사유를 분리하고 한 회차의 상태를 반환하세요."""
    raise NotImplementedError("실습 47 · 회차 판정")


def summarize(history: tuple[Probe, ...]) -> Decision:
    """같은 기준의 관측 이력에서 연속 일치와 최초 차단을 판정하세요."""
    raise NotImplementedError("실습 47 · 누적 판정")
