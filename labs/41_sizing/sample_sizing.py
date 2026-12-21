"""실습 41 · 새 평가에서 미리 가정한 불리한 사건 수에 따른 최소 표본 구성."""

from rule_replay.experiments.sizing_types import Metric, Plan, Scenario


def minimum_n(metric: Metric, adverse: int) -> int | None:
    """실습 40의 단측 한계 기준을 만족하는 가장 작은 양의 분모를 찾으세요."""
    raise NotImplementedError("실습 41 · 지표별 최소 분모")


def plan_sample(scenario: Scenario) -> Plan:
    """세 지표를 함께 만족하는 최소 구성과 표본 예산 상태를 반환하세요."""
    raise NotImplementedError("실습 41 · 중복을 제외한 표본 구성")
