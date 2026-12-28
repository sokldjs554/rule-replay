"""단독·두 요소 교체로 복구되지 않은 실험의 세 요소 후보를 판정한다."""

from itertools import combinations

from rule_replay.audit.diagnosis import FACTORS, PLAN, Diagnosis, Probe

_TRIPLES = tuple(combinations(FACTORS, 3))
_CONDITIONS = frozenset(PLAN + _TRIPLES)


def judge(probes: tuple[Probe, ...]) -> Diagnosis:
    """26개 관측 결과를 검증하고 세 요소 교체 후보를 판정한다."""
    if not isinstance(probes, tuple):
        raise ValueError("관측 결과는 튜플이어야 합니다.")

    results = {}
    for probe in probes:
        if not isinstance(probe, Probe) or not isinstance(probe.fixed, tuple):
            raise ValueError("관측값과 교체 조건의 형식을 확인하세요.")
        if any(factor not in FACTORS for factor in probe.fixed):
            raise ValueError("등록되지 않은 교체 요소입니다.")
        if probe.result not in ("pass", "fail", "unknown"):
            raise ValueError("지원하지 않는 실험 결과입니다.")

        fixed = tuple(sorted(probe.fixed, key=FACTORS.index))
        if fixed not in _CONDITIONS or fixed in results:
            raise ValueError("계획에 없거나 중복된 교체 조건입니다.")
        results[fixed] = probe.result

    if results.keys() != _CONDITIONS:
        raise ValueError("실험 조건이 누락되었습니다.")
    if any(results[fixed] == "pass" for fixed in PLAN):
        raise ValueError("세 요소 추가 검증 대상이 아닙니다.")

    candidates = tuple(fixed for fixed in _TRIPLES if results[fixed] == "pass")
    if "unknown" in results.values() or not candidates:
        return Diagnosis("unknown")
    return Diagnosis("joint" if len(candidates) == 1 else "ambiguous", candidates)
