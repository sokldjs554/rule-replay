"""직접 구성한 입력으로 두 가지 위험을 검증한다."""


def test_rollback_event_does_not_prove_service_restoration():
    raise NotImplementedError("복구 기록 이후에도 후보 버전이 제공되는 사례를 작성하세요.")


def test_later_recovery_does_not_erase_an_unsafe_promotion():
    raise NotImplementedError("중간 단계의 부적격 전환이 최종 복구로 가려지지 않는지 검증하세요.")
