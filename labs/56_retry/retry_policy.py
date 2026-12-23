"""실습 56 · 필요한 경우에만 기한 비교식을 추가해 다시 묻는다."""

from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.retry_inputs import Ask, Report, Scored
from rule_replay.models import Outcome


def reconsider(facts: WindowFacts, original: Outcome | None, ask: Ask) -> Outcome | None:
    """재질의 여부를 결정하고 모의 처리 결과를 반환한다."""
    raise NotImplementedError("실습 56-1 · 선택적 재질의")


def audit_retries(rows: tuple[Scored, ...]) -> Report:
    """호출 기록과 실제 판정 변화를 대조해 독립 재평가 여부를 결정한다."""
    raise NotImplementedError("실습 56-2 · 호출 감사")
