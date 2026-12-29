"""실습 81 · 프로젝트 격리 검증."""

from rule_replay.audit.isolation_inputs import PLAN, Assessment, Probe


def assess(probes: tuple[Probe, ...]) -> Assessment:
    """양방향 관측을 검증하고 노출과 근거 부족을 구분한다."""
    if not isinstance(probes, tuple) or len(probes) != len(PLAN):
        raise ValueError("검증 계획 전체를 튜플로 전달해야 합니다.")

    by_case = {}
    for probe in probes:
        if not isinstance(probe, Probe) or not isinstance(probe.case, tuple):
            raise ValueError("관측 자료와 검증 조건의 형식을 확인하세요.")
        if probe.case not in PLAN or probe.case in by_case:
            raise ValueError("계획에 없거나 중복된 검증 조건입니다.")
        codes = (probe.own_read, probe.peer_read, probe.mixed_read, probe.peer_write)
        for code in codes:
            if code is not None and (type(code) is not int or not 100 <= code <= 599):
                raise ValueError("HTTP 상태 코드는 100~599의 정수 또는 None이어야 합니다.")
        if probe.changed is not None and type(probe.changed) is not bool:
            raise ValueError("DB 변경 여부는 bool 또는 None이어야 합니다.")
        by_case[probe.case] = probe

    exposed = []
    gaps = []
    for case in PLAN:
        probe = by_case[case]
        cross_codes = (probe.peer_read, probe.mixed_read, probe.peer_write)
        if probe.changed is True or any(
            code is not None and 200 <= code < 300 for code in cross_codes
        ):
            exposed.append(case)
        elif probe.own_read != 200 or cross_codes != (404, 403, 404) or probe.changed is None:
            gaps.append(case)

    status = "exposed" if exposed else "inconclusive" if gaps else "isolated"
    return Assessment(status, tuple(exposed), tuple(gaps))
