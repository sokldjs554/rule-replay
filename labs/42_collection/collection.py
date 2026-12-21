"""실습 42 · 독립적인 무작위 표본에서 두 집단의 최소 수량 확보하기."""

from rule_replay.experiments.collection_types import CollectionPlan, Quota, Study


def collection_probability(n: int, quota: Quota, unsafe_rate: float) -> float:
    """정상과 위험 요청이 각 최소 수량 이상일 확률을 구하세요."""
    raise NotImplementedError("실습 42 · 두 집단의 동시 확보 확률")


def plan_collection(study: Study) -> CollectionPlan:
    """위험 비율의 가정 범위 전체에서 목표를 만족하는 최소 수집량을 찾으세요."""
    raise NotImplementedError("실습 42 · 고정 수집량 설계")
