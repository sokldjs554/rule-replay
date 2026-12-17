"""실습 12에서 작성한 정책 적용 판정을 실제 패키지에서 가져온다."""

from rule_replay.policy.transition import (
    Reason,
    Resolution,
    TransitionInput,
    Version,
    resolve_transition,
)

__all__ = ["Reason", "Resolution", "TransitionInput", "Version", "resolve_transition"]
