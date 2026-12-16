"""Practice 11. Measure two reviewers' original judgments before arbitration."""

from dataclasses import dataclass
from typing import Literal

Label = Literal["승인", "거절", "검토"]


@dataclass(frozen=True)
class Agreement:
    paired: int
    missing: int
    observed: float | None
    expected: float | None
    kappa: float | None
    disputes: tuple[str, ...]


def measure(left: dict[str, Label | None], right: dict[str, Label | None]) -> Agreement:
    """Compare the two ballots for one policy version, aligned by case ID."""
    labels = ("승인", "거절", "검토")
    left_counts = dict.fromkeys(labels, 0)
    right_counts = dict.fromkeys(labels, 0)
    disputes = []
    missing = 0
    ids = left.keys() | right.keys()

    for case_id in ids:
        if not isinstance(case_id, str) or not case_id.strip():
            raise ValueError("사례 ID는 비어 있을 수 없습니다.")
        a, b = left.get(case_id), right.get(case_id)
        for vote in (a, b):
            if vote is not None and vote not in labels:
                raise ValueError("허용되지 않은 판정입니다.")
        if a is None or b is None:
            missing += 1
            continue

        left_counts[a] += 1
        right_counts[b] += 1
        if a != b:
            disputes.append(case_id)

    paired = len(ids) - missing
    if paired == 0:
        return Agreement(0, missing, None, None, None, ())

    matches = paired - len(disputes)
    chance = sum(left_counts[label] * right_counts[label] for label in labels)
    total = paired * paired
    observed = matches / paired
    expected = chance / total
    # 분자와 분모에 유효 쌍 수의 제곱을 곱해 마지막에 한 번만 나눈다.
    kappa = None if chance == total else (matches * paired - chance) / (total - chance)
    return Agreement(
        paired, missing, observed, expected, kappa, tuple(sorted(disputes))
    )
