"""Validate the blinded capture before opening the locked, human-adjudicated key."""

from dataclasses import dataclass
from math import sqrt
from pathlib import Path
from typing import Literal

from rule_replay.experiments import policy_capture as cpu
from rule_replay.experiments import return_trial as trial
from rule_replay.holdout import return_pool as pool
from rule_replay.holdout import return_resolution as resolution
from rule_replay.holdout.return_key import Version
from rule_replay.models import Outcome
from rule_replay.policy.document import digest

CAPTURE = "f33cd03dba681c48b55ca1670e30b27d84f20f3378493ec091aeeb56c896bd68"


@dataclass(frozen=True)
class Row:
    order_id: str
    version: Version
    group: str
    expected: Outcome
    before: Outcome | None
    after: Outcome | None


@dataclass(frozen=True)
class Metrics:
    n: int
    before_correct: int
    after_correct: int
    improved: int
    regressed: int
    promoted: int
    unsafe_before: int
    unsafe_after: int
    unresolved: int
    missing: int
    delta: float
    p_exact: float
    before_ci: tuple[float, float]
    after_ci: tuple[float, float]


@dataclass(frozen=True)
class Segment:
    group: str
    v7: Metrics
    v8: Metrics


@dataclass(frozen=True)
class Report:
    v7: Metrics
    v8: Metrics
    segments: tuple[Segment, ...]
    decision: Literal["block", "hold", "clean"]
    release_evidence: Literal[False] = False


def wilson(correct: int, n: int) -> tuple[float, float]:
    """Descriptive two-sided 95% Wilson score interval for a single proportion."""
    if type(correct) is not int or type(n) is not int or not 0 <= correct <= n or n == 0:
        raise ValueError("정답 수와 전체 수를 확인하세요.")
    z = 1.959963984540054
    mid = correct + z**2 / 2
    radius = z * sqrt(correct * (n - correct) / n + z**2 / 4)
    return (max(0.0, (mid - radius) / (n + z**2)), min(1.0, (mid + radius) / (n + z**2)))


def _capture(path: Path) -> cpu.Capture:
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 1_048_576:
            raise ValueError
        data = cpu.Capture.model_validate_json(path.read_bytes())
        if digest(data.model_dump(mode="json")) != CAPTURE:
            raise ValueError
        return data
    except (OSError, ValueError, RecursionError):
        raise ValueError("고정 응답 파일을 확인하세요.") from None


def _answers(folder: Path, ballots: Path, approved: Path) -> dict[tuple[str, str], Outcome]:
    import json

    verified = resolution.run(
        folder,
        ballots / "return-key-a.json",
        ballots / "return-key-b.json",
        approved,
        mode="verify",
        rulings=approved / "return-rulings-complete.json",
    )
    content = json.loads((approved / resolution.FINAL).read_bytes())
    if verified["key_digest"] != trial.KEY or digest(content) != trial.KEY:
        raise ValueError("고정된 조정 결과와 다릅니다.")
    return {(row["order_id"], v): row[v] for row in content["answers"] for v in cpu.VERSIONS}


def load_rows(folder: Path, ballots: Path, approved: Path, capture: Path) -> tuple[Row, ...]:
    orders, policies = trial.inputs(folder)
    predictions = trial.predictions(_capture(capture), orders, policies)
    labels = _answers(folder, ballots, approved)
    if predictions.keys() != labels.keys() or len(predictions) != 96:
        raise ValueError("정답과 응답의 범위가 다릅니다.")
    groups = {o.id: pool.stratum(o, *policies) for o in orders}
    return tuple(
        Row(case, v, groups[case], labels[case, v], before, after)
        for (case, v), (before, after) in predictions.items()
    )
