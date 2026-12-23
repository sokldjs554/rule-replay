"""과거 정책 조건과 평가 후보의 겹침을 판본별로 검사한다."""

from collections import Counter

from rule_replay.holdout.retry_pool import (
    STRATA,
    Candidate,
    Coverage,
    Exposure,
    Profile,
    Report,
    validate_batch,
    validate_exposure,
)
from rule_replay.holdout.retry_protocol import QUOTA


class _History:
    """동일 주문에서 나온 조건 쌍과 판본별 조건을 따로 보관한다."""

    def __init__(self, history: tuple[Profile, ...]) -> None:
        self.pairs = set(history)
        self.v7 = {p.v7 for p in history}
        self.v8 = {p.v8 for p in history if p.v8 is not None}

    def classify(self, target: Profile) -> Exposure:
        if target in self.pairs:
            return "paired"
        if target.v7 in self.v7:
            return "recombined" if target.v8 in self.v8 else "v7_only"
        return "v8_only" if target.v8 in self.v8 else "unseen"


def classify_exposure(history: tuple[Profile, ...], target: Profile) -> Exposure:
    """후보의 두 판본이 과거에 함께 또는 따로 등장했는지 분류한다."""
    validate_exposure(history, target)
    return _History(history).classify(target)


def audit_holdout(
    history: tuple[Profile, ...], candidates: tuple[Candidate, ...], quota: int = QUOTA
) -> Report:
    """고정된 과거 자료와 모든 후보를 비교해 독립 검토 가능 여부를 판정한다."""
    validate_batch(history, candidates, quota)
    previous = _History(history)
    counts = {group: Counter() for group in STRATA}
    profiles = {group: set() for group in STRATA}
    statuses = Counter()
    novel = Counter()

    for row in candidates:
        exposure = previous.classify(row.profile)
        counts[row.group][exposure] += 1
        profiles[row.group].add(row.profile)
        statuses[row.status] += 1
        if exposure in ("v7_only", "unseen"):
            novel[row.profile.v8] += 1

    groups = tuple(
        Coverage(group, counts[group].total(), len(profiles[group]), **counts[group])
        for group in STRATA
    )
    if statuses["blocked"]:
        decision = "blocked"
    elif statuses["review"]:
        decision = "review"
    elif not novel or any(group.n != quota for group in groups):
        decision = "incomplete"
    else:
        decision = "ready"

    return Report(
        groups=groups,
        blocked=statuses["blocked"],
        review=statuses["review"],
        novel_v8=novel.total(),
        distinct_novel_v8=len(novel),
        decision=decision,
        release_evidence=False,
    )
