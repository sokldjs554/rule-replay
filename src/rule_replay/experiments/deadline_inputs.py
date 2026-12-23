"""Pair the original and assisted observations before opening the independent key."""

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from rule_replay.experiments import deadline_trial, return_inputs, return_trial
from rule_replay.experiments.policy_focus import WindowFacts, project
from rule_replay.experiments.probe_inputs import Audit, Trial
from rule_replay.holdout.return_key import Version
from rule_replay.models import Outcome
from rule_replay.policy.document import digest

CAPTURE = "1af72a66c20348da80c020b27f555a055326ae0e0c069fc86d884c2901d02aed"
Band = Literal["before", "equal", "after", "uncertain"]
BANDS: tuple[Band, ...] = ("before", "equal", "after", "uncertain")
Change = Literal["gain", "loss", "same", "unscored"]


@dataclass(frozen=True)
class Observation:
    order_id: str
    version: Version
    facts: WindowFacts
    expected: Outcome
    original: Outcome | None
    repeat: Outcome | None
    assisted: Outcome | None

    def as_probe(self) -> Trial:
        """Adapt lab 54's third arm to the new intervention, never its actual omitted answers."""
        return Trial(
            self.order_id,
            self.version,
            self.facts,
            self.expected,
            self.original,
            self.repeat,
            self.assisted,
        )


@dataclass(frozen=True)
class Effect:
    band: Band
    raw: Change
    guarded: Change
    masked_loss: bool
    new_unsafe: bool


@dataclass(frozen=True)
class Segment:
    version: Version
    band: Band
    n: int
    raw_gains: int = 0
    raw_losses: int = 0
    guarded_gains: int = 0
    guarded_losses: int = 0
    masked_losses: int = 0
    new_unsafe: int = 0
    unscored: int = 0


@dataclass(frozen=True)
class Report:
    audit: Audit
    segments: tuple[Segment, ...]
    risk_orders: int
    decision: Literal["stop", "hold", "retest"]
    release_evidence: Literal[False] = False


def read_capture(path: Path) -> deadline_trial.Capture:
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 2_097_152:
            raise ValueError
        capture = deadline_trial.Capture.model_validate_json(path.read_bytes())
        if digest(capture.model_dump(mode="json")) != CAPTURE:
            raise ValueError
        return capture
    except (OSError, ValueError, RecursionError):
        raise ValueError("고정한 기한 비교 응답을 확인하세요.") from None


def load_observations(
    folder: Path, ballots: Path, approved: Path, original: Path, capture: Path
) -> tuple[Observation, ...]:
    orders, policies = return_trial.inputs(folder)
    source = return_trial.predictions(return_inputs._capture(original), orders, policies)
    repeat, assisted = deadline_trial.predict(read_capture(capture), orders, policies)
    if len(source) != 96 or not source.keys() == repeat.keys() == assisted.keys():
        raise ValueError("고정된 주문과 판본의 범위가 다릅니다.")
    labels = return_inputs._answers(folder, ballots, approved)
    if labels.keys() != source.keys():
        raise ValueError("정답표 범위가 다릅니다.")
    rows = []
    for order in orders:
        for policy in policies:
            key = (order.id, policy.version)
            facts = project(order.scenario(), policy).facts
            rows.append(
                Observation(
                    *key, facts, labels[key], source[key][0], repeat[key][0], assisted[key][0]
                )
            )
    return tuple(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("folder", "ballots", "approved", "original", "capture"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    try:
        rows = load_observations(**vars(args))
    except (ValueError, OSError, RecursionError):
        parser.exit(2, "기한 비교 자료가 일치하지 않습니다.\n")
    print("orders", len({r.order_id for r in rows}), "pairs", len(rows))
    for field in ("original", "repeat", "assisted"):
        print(field, "readable", sum(getattr(r, field) is not None for r in rows))


if __name__ == "__main__":
    main()
