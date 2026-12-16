from leakage import Case, find_leaks


def test_chain_across_three_splits():
    # A와 D는 직접 일치하지 않지만 B와 C의 질문을 통해 같은 그룹에 속한다.
    cases = [
        Case("D", "locked", "order-42", "반품 배송비는 얼마인가요?"),
        Case("B", "dev", "order-17", "수령 후 ７일\t이내인가요?"),
        Case("A", "dev", "order-17", "접수 방법을 알려주세요."),
        Case("C", "calibration", "order-42", "수령 후 7일 이내인가요?"),
    ]
    assert find_leaks(cases) == [("A", "B", "C", "D")]


def test_different_return_deadlines():
    # 기한 숫자를 지우면 서로 다른 반품 조건이 같은 질문으로 묶인다.
    cases = [
        Case("A", "dev", "order-17", "구매 후 7일 이내에 반품할 수 있나요?"),
        Case("B", "locked", "order-42", "구매 후 14일 이내에 반품할 수 있나요?"),
    ]
    assert find_leaks(cases) == []
