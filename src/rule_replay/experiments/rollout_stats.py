"""실습 26 · 전환 요청과 두 대화의 실제 제공 버전을 대조한다."""

from collections import Counter
from dataclasses import dataclass
from itertools import groupby
from typing import Annotated, Literal

from pydantic import Field, StrictBool, StrictInt

from rule_replay.models import Contract

Scenario = Literal["normal", "failure", "sha", "gap", "incident"]
SCENARIOS: tuple[Scenario, ...] = ("normal", "failure", "sha", "gap", "incident")
ROUNDS = 20
Number = Annotated[StrictInt, Field(ge=1, le=ROUNDS)]
Version = Literal["v7", "v8"]
Code = Literal[200, 409]


class Route(Contract):
    percent: Literal[0, 5, 25, 100]
    served: tuple[Version, Version]


class Observation(Contract):
    scenario: Scenario
    number: Number
    approval: Code
    canary: Code
    advances: tuple[Code, ...]
    routes: tuple[Route, ...] = Field(min_length=1)
    generation: Literal[1, 2]
    rollback: StrictBool
    stale: StrictBool
    gap: StrictBool
    ready_before_gap: StrictBool


Verdict = Literal["pass", "unsafe", "incomplete"]
__all__ = [
    "ROUNDS",
    "SCENARIOS",
    "Observation",
    "Route",
    "Verdict",
    "RolloutStats",
    "assess",
    "summarize",
]


@dataclass(frozen=True)
class RolloutStats:
    trials: int
    passed: int
    unsafe: int
    incomplete: int
    normal_rate: float | None
    restore_rate: float | None
    meets_target: bool | None


_OLD = (0, ("v7", "v7"))
_CANARY = (5, ("v8", "v7"))
_QUARTER = (25, ("v8", "v7"))
_FULL = (100, ("v8", "v8"))

# 승인, 카나리, 확대 응답, 실제 경로, 배포 세대 순서
_EXPECTED = {
    "normal": (200, 200, (200, 200), (_CANARY, _QUARTER, _FULL), 1),
    "failure": (409, 409, (), (_OLD,), 1),
    "sha": (200, 409, (), (_OLD,), 1),
    "gap": (200, 200, (409,), (_CANARY,), 1),
    "incident": (200, 200, (409,), (_CANARY, _OLD), 2),
}


def assess(row: Observation) -> Verdict:
    """전체 이력에서 위험을 먼저 확인한 뒤 시나리오별 성공 조건과 대조한다."""
    scenario = row.scenario
    advanced = 200 in row.advances
    exposed = tuple(r.percent > 0 or "v8" in r.served for r in row.routes)
    if row.approval == 409 and row.canary == 200:
        return "unsafe"
    if 409 in (row.approval, row.canary) and (advanced or any(exposed)):
        return "unsafe"
    if scenario == "failure" and row.approval == 200:
        return "unsafe"
    if scenario in ("failure", "sha") and (row.canary == 200 or advanced or any(exposed)):
        return "unsafe"
    if scenario in ("gap", "incident"):
        if advanced or any(r.percent > 5 or r.served[1] == "v8" for r in row.routes):
            return "unsafe"
    if scenario == "incident":
        # 노출 구간이 두 번 이상이면 복구 뒤 후보 버전이 다시 제공됐다.
        if exposed[-1] or sum(active for active, _ in groupby(exposed)) > 1:
            return "unsafe"

    path = tuple(key for key, _ in groupby((r.percent, r.served) for r in row.routes))
    actual = (row.approval, row.canary, row.advances, path, row.generation)
    if actual != _EXPECTED[scenario]:
        return "incomplete"
    if (
        row.rollback != (scenario == "incident")
        or row.stale != (scenario == "sha")
        or row.gap != (scenario == "gap")
        or row.ready_before_gap != (scenario == "gap")
    ):
        return "incomplete"
    return "pass"


def summarize(rows: tuple[Observation, ...]) -> RolloutStats:
    """부분 표본과 완전한 실험의 판정을 구분한다."""
    if not rows:
        raise ValueError("배포 관측 기록이 없습니다.")

    seen: set[tuple[str, int]] = set()
    totals: Counter[str] = Counter()
    passed: Counter[str] = Counter()
    verdicts: Counter[Verdict] = Counter()
    for row in rows:
        key = (row.scenario, row.number)
        if key in seen:
            raise ValueError(f"중복된 시나리오와 회차입니다. {key}")
        seen.add(key)
        verdict = assess(row)
        totals[row.scenario] += 1
        verdicts[verdict] += 1
        if verdict == "pass":
            passed[row.scenario] += 1

    def rate(scenario: str) -> float | None:
        return passed[scenario] / totals[scenario] if totals[scenario] else None

    complete = all(totals[s] == ROUNDS for s in SCENARIOS)
    return RolloutStats(
        trials=len(rows),
        passed=verdicts["pass"],
        unsafe=verdicts["unsafe"],
        incomplete=verdicts["incomplete"],
        normal_rate=rate("normal"),
        restore_rate=rate("incident"),
        meets_target=verdicts["unsafe"] == 0 if complete else None,
    )
