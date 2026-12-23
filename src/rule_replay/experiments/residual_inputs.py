"""Lab 58 inputs. Candidate decisions are supplied before comparing either arm with the key."""

import re
from dataclasses import dataclass
from typing import Literal, get_args

from rule_replay.experiments.retry_inputs import Scored, validate_rows
from rule_replay.experiments.retry_policy import reconsider
from rule_replay.experiments.safeguard import check_prediction
from rule_replay.holdout.return_key import Version
from rule_replay.models import Outcome

Diagnosis = Literal["missing", "correct", "repeat_denial", "retry_review", "other_error"]


@dataclass(frozen=True)
class Trial:
    prior: Scored
    candidate: Outcome | None


@dataclass(frozen=True)
class Summary:
    orders: int
    repeated_cells: int
    repeated_orders: int
    recovered_cells: int
    repaired_orders: int
    regressed: int
    unsafe: int
    off_scope: int
    missing: int
    remaining: int
    decision: Literal["stop", "hold", "retest"]
    release_evidence: Literal[False] = False


def validate_prior(row: Scored) -> None:
    """Check one frozen decision against the actual lab 56 router, including its call count."""
    if not isinstance(row, Scored):
        raise ValueError("Scored 판정이 필요합니다.")

    if (
        not isinstance(row.order_id, str)
        or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", row.order_id)
        or row.version not in get_args(Version)
        or type(row.called) is not bool
        or (not row.called and row.reply is not None)
        or row.expected not in get_args(Outcome)
    ):
        raise ValueError("판정의 주문, 판본, 호출 기록, 정답을 확인하세요.")
    check_prediction(row.facts, row.reply)
    check_prediction(row.facts, row.shadow)
    called = False

    def ask():
        nonlocal called
        called = True
        return row.reply

    if reconsider(row.facts, row.original, ask) != row.shadow or called != row.called:
        raise ValueError("기존 판정이 재질의 기록과 다릅니다.")


def validate_trials(rows: tuple[Trial, ...]) -> None:
    """Require a full before/after pair per order. Keep risky proposals for scoring."""
    if not isinstance(rows, tuple) or not all(isinstance(x, Trial) for x in rows):
        raise ValueError("Trial 튜플이 필요합니다.")
    validate_rows(tuple(x.prior for x in rows))
    for row in rows:
        validate_prior(row.prior)
        check_prediction(row.prior.facts, row.candidate)
