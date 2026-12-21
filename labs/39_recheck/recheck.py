"""실습 39 · 모델이 지목한 동의 위반을 사용 시점의 증거로 재검토합니다."""

from rule_replay.compare.consent_review import Event
from rule_replay.experiments.guard_types import Claim
from rule_replay.experiments.recheck_types import Recheck, UseTrace


def trace_uses(events: tuple[Event, ...]) -> tuple[UseTrace, ...]:
    """모든 사용 사건을 사용 당시의 동의 상태 및 그 근거 사건과 연결하세요."""
    raise NotImplementedError("실습 39 · 사용 시점의 동의 추적")


def recheck_claim(claim: Claim) -> Recheck:
    """실습 38의 원 판정을 보존하고 오탐만으로 보류된 요청을 재검토하세요."""
    raise NotImplementedError("실습 39 · 증거에 따른 보류 재검토")
