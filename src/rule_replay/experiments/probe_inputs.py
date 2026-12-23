"""Inputs and result types for the paired, offline question omission audit."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from rule_replay.experiments import policy_focus, return_inputs, return_probe, return_trial
from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.holdout.return_key import Version
from rule_replay.models import Outcome
from rule_replay.policy.document import digest

CAPTURE = "a77010c0290440141b67e511cf544c69607b795f880ba15297f2feda91e4db88"
Signal = Literal["missing", "drift", "recovered", "persistent", "regressed", "stable", "other"]


@dataclass(frozen=True)
class Trial:
    order_id: str
    version: Version
    facts: WindowFacts
    expected: Outcome
    original: Outcome | None
    repeat: Outcome | None
    omitted: Outcome | None


@dataclass(frozen=True)
class Finding:
    signal: Signal
    retained: Outcome | None
    shadow: Outcome | None
    unsafe: bool


@dataclass(frozen=True)
class Counts:
    missing: int = 0
    drift: int = 0
    recovered: int = 0
    persistent: int = 0
    regressed: int = 0
    stable: int = 0
    other: int = 0
    unsafe: int = 0


@dataclass(frozen=True)
class Audit:
    orders: int
    v7: Counts
    v8: Counts
    recovered_orders: int
    fully_recovered_orders: int
    decision: Literal["stop", "hold", "retest"]
    release_evidence: Literal[False] = False


def _read(path: Path) -> return_probe.Probe:
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 2097152:
            raise ValueError
        probe = return_probe.Probe.model_validate_json(path.read_bytes())
        if digest(probe.model_dump(mode="json")) != CAPTURE:
            raise ValueError
        return probe
    except (ValueError, OSError, RecursionError):
        raise ValueError("고정한 질문 제거 실험 기록을 확인하세요.") from None


def load_trials(
    folder: Path, ballots: Path, approved: Path, original: Path, capture: Path
) -> tuple[Trial, ...]:
    orders, policies = return_trial.inputs(folder)
    frozen = return_trial.predictions(return_inputs._capture(original), orders, policies)
    repeat, omitted = return_probe.predict(_read(capture), orders, policies)
    if len(frozen) != 96 or not frozen.keys() == repeat.keys() == omitted.keys():
        raise ValueError("비교할 주문이나 판본이 다릅니다.")
    labels = return_inputs._answers(folder, ballots, approved)
    if labels.keys() != frozen.keys():
        raise ValueError("정답표 범위가 다릅니다.")
    rows = []
    for order in orders:
        for policy in policies:
            key = (order.id, policy.version)
            facts = policy_focus.project(order.scenario(), policy).facts
            rows.append(
                Trial(*key, facts, labels[key], frozen[key][0], repeat[key][0], omitted[key][0])
            )
    return tuple(rows)


def main():
    """Check the locked pair without displaying any order, answer or experimental effect."""
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("folder", "ballots", "approved", "original", "capture"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    try:
        rows = load_trials(**vars(args))
    except (OSError, ValueError, RecursionError):
        parser.exit(2, "고정 입력 또는 비교 기록이 일치하지 않습니다.\n")
    print("orders", len({r.order_id for r in rows}), "pairs", len(rows))
    for name in ("original", "repeat", "omitted"):
        print(name, "readable", sum(getattr(r, name) is not None for r in rows))


if __name__ == "__main__":
    main()
