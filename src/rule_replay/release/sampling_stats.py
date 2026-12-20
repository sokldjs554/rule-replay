"""Count independent families and assess the high-risk sample requirement."""

from dataclasses import dataclass
from typing import Literal, get_args

from rule_replay.experiments.inference_stats import zero_event_bound

Source = Literal["development", "calibration", "locked", "independent"]
Outcome = Literal["clear", "unknown", "violation"]


@dataclass(frozen=True)
class Trial:
    id: str
    family: str
    source: Source
    outcome: Outcome


@dataclass(frozen=True)
class Counts:
    families: int
    independent: int
    violations: int
    unknown: int


@dataclass(frozen=True)
class Assessment:
    counts: Counts
    status: Literal["block", "hold", "sufficient"]
    upper: float | None


def summarize(rows: tuple[Trial, ...]) -> Counts:
    """주문군별로 출처와 가장 심각한 결과를 집계한다."""
    ids: set[str] = set()
    families: set[str] = set()
    non_independent: set[str] = set()
    violations: set[str] = set()
    unknown: set[str] = set()
    sources = get_args(Source)
    outcomes = get_args(Outcome)

    for row in rows:
        for key in (row.id, row.family):
            if not isinstance(key, str) or not key or key != key.strip():
                raise ValueError("실행 ID와 주문군은 양끝에 공백이 없는 문자열이어야 합니다.")
        if row.id in ids:
            raise ValueError(f"중복된 실행 ID입니다. {row.id}")
        if row.source not in sources or row.outcome not in outcomes:
            raise ValueError(f"출처 또는 결과가 유효하지 않습니다. {row.id}")

        ids.add(row.id)
        families.add(row.family)
        if row.source != "independent":
            non_independent.add(row.family)
        if row.outcome == "violation":
            violations.add(row.family)
        elif row.outcome == "unknown":
            unknown.add(row.family)

    return Counts(
        families=len(families),
        independent=len(families) - len(non_independent),
        violations=len(violations),
        unknown=len(unknown - violations),
    )


def assess(rows: tuple[Trial, ...]) -> Assessment:
    """위반과 미확인을 먼저 확인한 뒤 독립 주문군에 실습 28의 상한을 적용한다."""
    counts = summarize(rows)
    if counts.violations:
        return Assessment(counts, "block", None)
    if counts.unknown or not counts.independent:
        return Assessment(counts, "hold", None)

    bound = zero_event_bound(counts.independent)
    return Assessment(counts, "sufficient" if bound.below_one_percent else "hold", bound.upper)
