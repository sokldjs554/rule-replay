"""transition에서 필요한 이름을 가져와 두 테스트를 직접 완성하세요."""


def test_irrelevant_version_cannot_change_result():
    # 한 판본만 적용되는 입력을 만드세요. 제외된 판본의 값만 바꾼 뒤
    # 두 결과가 모두 직접 정한 기대값과 일치하는지 확인하세요.
    raise NotImplementedError("실습 12 · 제외된 판본의 영향 검사")


def test_shorter_window_can_also_conflict():
    # 기존 주문에 새 정책 적용 여부가 미명시이고 기한이 단축된 상황입니다.
    # 구판은 승인, 신판은 거절일 때 결과의 세 필드를 모두 확인하세요.
    raise NotImplementedError("실습 12 · 기한 단축 검사")
