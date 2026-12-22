"""실습 51 · 반품 평가 주문의 직접 중복과 유사 질문을 분리한다."""

from rule_replay.holdout.return_pool import THRESHOLD, Link, Sample, Screening


def compare_orders(left: Sample, right: Sample) -> Link:
    """두 레코드의 직접 중복 근거와 글자 쌍 유사도에 필요한 정수 두 개를 반환한다."""
    raise NotImplementedError("실습 51-1 · 주문 비교")


def screen_pool(rows: tuple[Sample, ...], threshold: int = THRESHOLD) -> Screening:
    """검토할 연결을 고르고 후보별 상태와 연결 그룹을 집계한다."""
    raise NotImplementedError("실습 51-2 · 평가 후보 분리")
