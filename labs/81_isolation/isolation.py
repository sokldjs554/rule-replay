"""실습 81 · 프로젝트 격리 검증."""

from isolation_inputs import Assessment, Probe


def assess(probes: tuple[Probe, ...]) -> Assessment:
    """양방향 관측을 검증하고 노출과 근거 부족을 구분한다."""
    raise NotImplementedError("README.md에 따라 구현하세요.")
