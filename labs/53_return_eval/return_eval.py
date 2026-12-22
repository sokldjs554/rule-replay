"""실습 53 · 같은 주문에서 정책 대조 전후의 판정 변화를 평가한다."""

from rule_replay.experiments.return_inputs import Metrics, Report, Row


def score_slice(rows: tuple[Row, ...]) -> Metrics:
    """한 판본을 같은 분모로 비교하고 오승인과 미해결을 구분한다."""
    raise NotImplementedError("실습 53-1")


def evaluate_round(rows: tuple[Row, ...]) -> Report:
    """주문별 두 판본을 검증하고 전체와 구간별 결과, 통과 여부를 반환한다."""
    raise NotImplementedError("실습 53-2")
