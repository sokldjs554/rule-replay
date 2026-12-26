"""실습 69. 사건별 복구 판정과 배포 심사 입력을 직접 구현하세요."""

from rule_replay.experiments.recovery_gate_inputs import Assessment, Finding, Observed, Target


def classify_case(target: Target, row: Observed) -> Finding:
    """한 사건의 목표와 원장·이관표 관측을 대조해 가장 우선하는 판정을 반환하세요."""
    raise NotImplementedError("실습 69 · classify_case")


def assess_recovery(targets: tuple[Target, ...], rows: tuple[Observed, ...]) -> Assessment:
    """사건 번호로 정확히 짝지어 판정을 집계하고 세 가지 심사 항목을 채우세요."""
    raise NotImplementedError("실습 69 · assess_recovery")
