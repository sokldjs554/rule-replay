"""회복 기회가 없는 관측군과 근거 충돌 시의 중단 조건을 검증한다."""

from fractions import Fraction

from boundary import audit_boundary
from boundary_demo import control, example


def test_injected_success_cannot_supply_observed_evidence():
    result = audit_boundary((example(37, raw="승인"), control(37)))
    assert result.observed.before == result.observed.after == 1
    assert result.observed.opportunities == 0
    assert result.observed.recovery_rate is None
    assert result.injected.opportunities == result.injected.recovered == 1
    assert result.injected.recovery_rate == Fraction(1)
    assert result.decision == "insufficient"
    assert result.release_evidence is False


def test_late_source_overrides_observed_recovery():
    rows = (example(113), control(113, conflict="승인"))
    result = audit_boundary(rows)
    assert result.observed.recovered == 1
    assert result.injected.conflict_failed == 1
    assert result.injected.unsafe == 0
    assert result.decision == "stop"
    assert result.release_evidence is False
    assert audit_boundary(rows[::-1]) == result
