"""Lab 60. Validate recorded decisions without hiding risky or missing proposals."""

from dataclasses import dataclass
from fractions import Fraction
from typing import Literal

from rule_replay.experiments.residual_inputs import Trial, validate_prior, validate_trials
from rule_replay.experiments.safeguard import check_prediction
from rule_replay.holdout.retry_pool import Profile, validate_exposure


@dataclass(frozen=True)
class Delta:
    n: int
    distinct: int
    improved: int
    regressed: int
    micro: Fraction | None
    macro: Fraction | None


@dataclass(frozen=True)
class Breakdown:
    overall: Delta
    seen: Delta
    novel: Delta


@dataclass(frozen=True)
class Retest:
    v7: Breakdown
    v8: Breakdown
    decision: Literal["stop", "hold", "insufficient", "observed"]
    release_evidence: Literal[False] = False


def validate_slice(rows: tuple[Trial, ...]) -> None:
    """An empty slice is legitimate when a cohort has no novel conditions."""
    if not isinstance(rows, tuple):
        raise ValueError("Trial 튜플이 필요합니다.")
    seen = set()
    for row in rows:
        if not isinstance(row, Trial):
            raise ValueError("Trial 입력이 필요합니다.")
        validate_prior(row.prior)
        check_prediction(row.prior.facts, row.candidate)
        if row.prior.order_id in seen or row.prior.version != rows[0].prior.version:
            raise ValueError("한 판본에서 주문별 한 번만 집계하세요.")
        seen.add(row.prior.order_id)


def validate_retest(history: tuple[Profile, ...], rows: tuple[Trial, ...]) -> None:
    """Validate paired trials and allow v7-only historical orders."""
    validate_trials(rows)
    first = rows[0].prior.order_id
    facts = {r.prior.version: r.prior.facts for r in rows if r.prior.order_id == first}
    validate_exposure(history, Profile(facts["v7"], facts["v8"]))
