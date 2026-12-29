"""원본 주문별 제외 분석으로 판정 개선의 안정성을 확인한다."""

from collections import Counter

from rule_replay.audit.influence_inputs import Impact, Stability, Trial


def assess(rows: tuple[Trial, ...]) -> Stability:
    """각 원본의 실행을 모두 제외했을 때 남은 개선과 손실을 비교한다."""
    if not isinstance(rows, tuple) or not rows:
        raise ValueError("비어 있지 않은 실행 기록 튜플이 필요합니다.")

    seen = set()
    runs = Counter()
    gains = Counter()
    losses = Counter()
    for row in rows:
        if not isinstance(row, Trial):
            raise ValueError("각 실행 기록은 Trial이어야 합니다.")
        for key in (row.id, row.case_id):
            if not isinstance(key, str) or not key or key.strip() != key:
                raise ValueError("식별자는 양끝 공백이 없는 비어 있지 않은 문자열이어야 합니다.")
        if row.id in seen:
            raise ValueError("실행 ID가 중복되었습니다.")
        if type(row.previous_ok) is not bool or type(row.versioned_ok) is not bool:
            raise ValueError("정답 여부는 bool이어야 합니다.")

        seen.add(row.id)
        runs[row.case_id] += 1
        if not row.previous_ok and row.versioned_ok:
            gains[row.case_id] += 1
        elif row.previous_ok and not row.versioned_ok:
            losses[row.case_id] += 1

    if len(runs) == 1:
        return Stability("insufficient", ())

    gained = gains.total()
    lost = losses.total()
    impacts = tuple(
        Impact(case, len(rows) - runs[case], gained - gains[case], lost - losses[case])
        for case in sorted(runs)
    )
    if gained <= lost:
        return Stability("no_gain", impacts)
    if any(impact.gained <= impact.lost for impact in impacts):
        return Stability("fragile", impacts)
    return Stability("robust", impacts)
