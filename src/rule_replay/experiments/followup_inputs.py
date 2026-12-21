"""Read the 5% checkpoint of the public rollout drill. No release operations."""

from dataclasses import dataclass
from typing import Literal, get_args

from rule_replay.experiments import rollout
from rule_replay.experiments.rollout_stats import Verdict, assess
from rule_replay.release import monitor

MIN_WINDOWS = monitor.MIN_WINDOWS
MIN_CANDIDATES = monitor.MIN_CANDIDATES
MAX_EXTRA = 7
Goal = Literal["normal", "gap"]
Signal = Literal["steady", "latency", "errors", "both", "missing", "critical"]
Action = Literal["recheck", "probe_gap", "observe", "hold", "rollback"]
Tail = Literal["none", "steady", "slow", "errors", "critical", "missing", "rebuild"]


@dataclass(frozen=True)
class Arm:
    count: int
    errors: int
    p95_ns: int

    def __post_init__(self):
        if (
            any(type(v) is not int for v in (self.count, self.errors, self.p95_ns))
            or self.count <= 0
            or not 0 <= self.errors <= self.count
            or self.p95_ns < 0
        ):
            raise ValueError("표본 수, 오류 수와 p95를 확인하세요.")


@dataclass(frozen=True)
class Reading:
    slot: int
    baseline: Arm | None
    candidate: Arm | None
    critical: bool = False

    def __post_init__(self):
        if type(self.slot) is not int or self.slot < 1 or type(self.critical) is not bool:
            raise ValueError("관측 번호와 중대 위반 여부를 확인하세요.")
        for arm in (self.baseline, self.candidate):
            if arm is not None and not isinstance(arm, Arm):
                raise ValueError("측정값은 Arm 또는 None이어야 합니다.")


@dataclass(frozen=True)
class Study:
    goal: Goal
    history: tuple[Reading, ...]
    extra: tuple[Reading, ...] = ()
    budget: int = 1

    def __post_init__(self):
        if self.goal not in get_args(Goal):
            raise ValueError("정상 전환 또는 관측 중단 실험만 지원합니다.")
        if type(self.budget) is not int or not 0 <= self.budget <= MAX_EXTRA:
            raise ValueError("추가 관측 예산은 0~7 사이의 정수여야 합니다.")
        if not isinstance(self.history, tuple) or len(self.history) != MIN_WINDOWS:
            raise ValueError("최초 관측 6구간을 튜플로 전달하세요.")
        if not isinstance(self.extra, tuple) or len(self.extra) > MAX_EXTRA:
            raise ValueError("추가 관측은 최대 7구간입니다.")
        for i, reading in enumerate(self.history + self.extra, 1):
            if not isinstance(reading, Reading) or reading.slot != i:
                raise ValueError(
                    "관측 번호는 1부터 연속이어야 합니다. 공백은 None으로 표시하세요."
                )


@dataclass(frozen=True)
class Plan:
    action: Action
    signal: Signal
    slot: int
    windows: int
    candidates: int


@dataclass(frozen=True)
class Checkpoint:
    goal: Goal
    history: tuple[Reading, ...]
    original_verdict: Verdict
    original_ready: bool


def _arm(value: monitor.Metrics | None) -> Arm | None:
    return None if value is None else Arm(value.count, value.errors, value.p95_ns)


def _checkpoint(trial: rollout.Trial) -> Checkpoint:
    """Cut before the first advance or intentional gap. Do not expose saved labels to the planner."""
    step = trial.steps[3]
    if (
        trial.scenario not in get_args(Goal)
        or step.step != "sampled"
        or step.status != 200
        or step.percent != 5
        or step.served != ("v8", "v7")
        or step.generation != 1
        or step.decision != "pass"
        or step.stale
    ):
        raise ValueError("검증된 5% 표본 수집 시점을 찾을 수 없습니다.")
    readings = []
    for event in trial.events[trial.steps[2].revision : step.revision]:
        w = event.window
        if event.action != "observe" or not w or w.percent != 5 or w.mode != "normal":
            raise ValueError("다른 단계의 관측이 섞였습니다.")
        readings.append(Reading(w.slot, _arm(w.baseline), _arm(w.candidate), w.critical))
    study = Study(trial.scenario, tuple(readings))
    return Checkpoint(study.goal, study.history, assess(trial.observation()), step.ready)


def checkpoints() -> dict[str, Checkpoint]:
    return {
        f"{trial.scenario}-{trial.number:02}": _checkpoint(trial)
        for trial in rollout.report().capture.rows
        if trial.scenario in get_args(Goal)
    }


def simulate(point: Checkpoint, tail: Tail = "none", budget: int = 1) -> Study:
    """Attach explicitly hypothetical readings only. Never splice in the actual next event."""
    baseline = Arm(1140, 0, 3000)
    candidate = Arm(60, 0, 3600)
    steady = Reading(7, baseline, candidate)
    missing = Reading(7, None, None)
    options = {
        "none": (),
        "steady": (steady,),
        "slow": (Reading(7, baseline, Arm(60, 0, 4501)),),
        "errors": (Reading(7, baseline, Arm(60, 2, 3600)),),
        "critical": (Reading(7, baseline, candidate, True),),
        "missing": (missing,),
        "rebuild": (missing,) + tuple(Reading(i, baseline, candidate) for i in range(8, 14)),
    }
    if tail not in get_args(Tail):
        raise ValueError("지원하지 않는 가상 관측입니다.")
    return Study(point.goal, point.history, options[tail], budget)
