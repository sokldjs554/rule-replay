"""실습 15 · 반복 실행의 전체 통과율과 정책 판정 전환율."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Trial:
    case_id: str
    repeat: int
    decision: Literal["승인", "거절", "검토"] | None
    status: Literal["pass", "fail", "unknown"]


@dataclass(frozen=True)
class Consistency:
    cases: int
    all_pass: int
    failed: int
    incomplete: int
    pass_k: float | None
    comparable: int
    flips: int
    flip_rate: float | None


def analyze_consistency(
    case_ids: tuple[str, ...], trials: tuple[Trial, ...], k: int
) -> Consistency:
    """예정된 사례와 실제 반복 기록을 대조한다. 세부 기준은 README를 참고한다."""
    if type(k) is not int or k not in (3, 5):
        raise ValueError("반복 횟수는 정수 3 또는 5여야 합니다.")

    def normalize(value: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("사례 ID는 비어 있지 않은 문자열이어야 합니다.")
        return value.strip()

    groups: dict[str, dict[int, Trial]] = {}
    for raw_id in case_ids:
        case_id = normalize(raw_id)
        if case_id in groups:
            raise ValueError(f"중복된 사례 ID {case_id}")
        groups[case_id] = {}

    for trial in trials:
        case_id = normalize(trial.case_id)
        if case_id not in groups:
            raise ValueError(f"예정에 없는 사례 {case_id}")
        runs = groups[case_id]
        repeat = trial.repeat
        if type(repeat) is not int or not 1 <= repeat <= k:
            raise ValueError(f"회차는 1부터 {k}까지의 정수여야 합니다.")
        if repeat in runs:
            raise ValueError(f"{case_id}의 {repeat}회차가 중복되었습니다.")
        if trial.status not in ("pass", "fail", "unknown"):
            raise ValueError("잘못된 검증 결과입니다.")
        if trial.decision is None:
            if trial.status != "unknown":
                raise ValueError("검증 결과가 미확인일 때만 판정을 생략할 수 있습니다.")
        elif trial.decision not in ("승인", "거절", "검토"):
            raise ValueError("잘못된 정책 판정입니다.")
        runs[repeat] = trial

    all_pass = failed = comparable = flips = 0
    for runs in groups.values():
        if any(run.status == "fail" for run in runs.values()):
            failed += 1
        elif len(runs) == k and all(run.status == "pass" for run in runs.values()):
            all_pass += 1

        for repeat, current in runs.items():
            previous = runs.get(repeat - 1)
            if previous is None or previous.decision is None or current.decision is None:
                continue
            comparable += 1
            if previous.decision != current.decision:
                flips += 1

    cases = len(groups)
    return Consistency(
        cases=cases,
        all_pass=all_pass,
        failed=failed,
        incomplete=cases - all_pass - failed,
        pass_k=all_pass / cases if cases else None,
        comparable=comparable,
        flips=flips,
        flip_rate=flips / comparable if comparable else None,
    )
