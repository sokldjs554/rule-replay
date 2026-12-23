"""공개 검사와 다른 입력을 직접 구성하고 기대값을 확인하세요."""


def test_control_drift_even_if_guarded_decisions_match():
    """원래 응답과 반복 응답이 정책 대조 뒤 같아져도 원시 판정 차이를 감지한다."""
    raise NotImplementedError("원시 판정이 다른 Trial을 구성하고 diagnose의 결과를 검사하세요.")


def test_one_order_recovers_twice_but_another_regresses():
    """한 주문의 두 판본이 회복되고 다른 주문에서 회귀하면 어떻게 되는가?"""
    raise NotImplementedError("직접 만든 네 행으로 주문 수와 최종 결정을 검사하세요.")
