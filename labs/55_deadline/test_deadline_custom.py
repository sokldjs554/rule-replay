"""공개 예시와 다른 데이터를 직접 구성해 두 시나리오를 검증하세요."""


def test_equal_limit_with_different_boundary_rules():
    """같은 경계값이라도 포함과 제외에 따라 정책 대조가 달라지는 사례."""
    raise NotImplementedError("두 행을 만들고 두 Effect의 구간과 판정 변화를 검증하세요.")


def test_distinct_orders_with_overlapping_risks():
    """같은 주문의 서로 다른 판본에서 두 위험이 겹쳐도 주문은 한 번만 센다."""
    raise NotImplementedError(
        "다른 주문의 회복을 함께 넣고 위험 주문 수와 최종 결정을 검증하세요."
    )
