"""Build a question-free comparison batch for the locked retry study. No inference or labels."""

import argparse
import json
import re
from dataclasses import asdict, dataclass, replace
from math import comb
from pathlib import Path
from typing import Literal

from rule_replay import store
from rule_replay.experiments.policy_focus import WindowFacts, project
from rule_replay.experiments.safeguard import check_prediction
from rule_replay.holdout import retry_protocol, return_pool
from rule_replay.holdout.return_pool import STRATA, THRESHOLD, Order, Sample, Screening
from rule_replay.holdout.return_split import screen_pool
from rule_replay.models import KST, Policy, Scenario
from rule_replay.policy.document import digest

CANDIDATES = "43678995b4f55b4278130be998ce8132863c69225239be4270118ece77b539b1"
RECORD = "retry-screening-57"
Exposure = Literal["paired", "recombined", "v7_only", "v8_only", "unseen"]
Status = Literal["blocked", "review", "clear"]


@dataclass(frozen=True)
class Profile:
    v7: WindowFacts
    v8: WindowFacts | None


@dataclass(frozen=True)
class Candidate:
    order_id: str
    group: str
    profile: Profile
    status: Status


@dataclass(frozen=True)
class Coverage:
    group: str
    n: int
    distinct_pairs: int
    paired: int = 0
    recombined: int = 0
    v7_only: int = 0
    v8_only: int = 0
    unseen: int = 0


@dataclass(frozen=True)
class Report:
    groups: tuple[Coverage, ...]
    blocked: int
    review: int
    novel_v8: int
    distinct_novel_v8: int
    decision: Literal["blocked", "review", "incomplete", "ready"]
    release_evidence: Literal[False] = False


@dataclass(frozen=True)
class Batch:
    history: tuple[Profile, ...]
    candidates: tuple[Candidate, ...]
    screening: Screening
    history_size: int


def _validate(profile: Profile, *, allow_partial: bool) -> None:
    if not isinstance(profile, Profile):
        raise ValueError("Profile 입력이 필요합니다.")
    # Reuse only the WindowFacts validator, without a model answer.
    check_prediction(profile.v7, None)
    if profile.v8 is not None or not allow_partial:
        check_prediction(profile.v8, None)


def validate_exposure(history: tuple[Profile, ...], target: Profile) -> None:
    if not isinstance(history, tuple) or not history:
        raise ValueError("과거 조건이 하나 이상 필요합니다.")
    for previous in history:
        _validate(previous, allow_partial=True)
    _validate(target, allow_partial=False)


def validate_batch(
    history: tuple[Profile, ...], candidates: tuple[Candidate, ...], quota: int
) -> None:
    if type(quota) is not int or quota < 1:
        raise ValueError("구간별 목표는 양의 정수입니다.")
    if not isinstance(candidates, tuple) or not candidates:
        raise ValueError("후보 튜플이 필요합니다.")
    seen = set()
    for row in candidates:
        if (
            not isinstance(row, Candidate)
            or not isinstance(row.order_id, str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", row.order_id)
            or row.order_id in seen
            or row.group not in STRATA
            or row.status not in ("blocked", "review", "clear")
        ):
            raise ValueError("후보 ID, 구간 또는 분리 상태를 확인하세요.")
        seen.add(row.order_id)
        _validate(row.profile, allow_partial=False)
    validate_exposure(history, candidates[0].profile)


def _profile(case: Scenario, old: Policy, new: Policy) -> Profile:
    before = project(case, old).facts
    # One public historical request predates v8. Keep its available v7 evidence.
    if case.requested.astimezone(KST).date() < new.effective_from:
        return Profile(before, None)
    return Profile(before, project(case, new).facts)


def _public_returns() -> tuple[Scenario, ...]:
    return tuple(
        Scenario.model_validate(row)
        for key in ("cases", "review_cases")
        for row in json.loads(store.data_file(key))
        if row["intent"] == "return"
    )


def _assemble(
    past: tuple[Sample, ...], reference: tuple[Scenario, ...], orders: tuple[Order, ...]
) -> Batch:
    policies = tuple(Policy.model_validate_json(store.data_file(v)) for v in ("v7", "v8"))
    samples = tuple(return_pool.sample(o.scenario(), "candidate") for o in orders)
    screening = screen_pool(past + samples, THRESHOLD)
    flags: dict[str, Status] = dict.fromkeys(screening.clear, "clear")
    flags.update(dict.fromkeys(screening.review, "review"))
    flags.update(dict.fromkeys(screening.blocked, "blocked"))
    history = tuple(_profile(case, *policies) for case in reference)
    candidates = tuple(
        Candidate(
            o.id, return_pool.stratum(o, *policies), _profile(o.scenario(), *policies), flags[o.id]
        )
        for o in orders
    )
    validate_batch(history, candidates, retry_protocol.QUOTA)
    return Batch(history, candidates, screening, len(past))


def private_batch(folder: Path, candidates: Path) -> Batch:
    retry_protocol.verify_protocol()
    previous = return_pool.private_batch(folder)
    past = tuple(replace(s, side="history") for s in previous)
    private = (
        *return_pool._load(folder / "prior.json", return_pool.PRIOR),
        *return_pool._load(folder / "candidates.json", return_pool.CANDIDATES),
    )
    reference = _public_returns() + tuple(o.scenario() for o in private)
    orders = return_pool._load(candidates, CANDIDATES)
    if len(past) != 393 or len(reference) != 367 or len(orders) != 48:
        raise ValueError("대조 자료 또는 후보 수가 다릅니다.")
    return _assemble(past, reference, orders)


def summary(batch: Batch) -> dict:
    result = batch.screening
    n = len(batch.candidates)
    return {
        "protocol": retry_protocol.LOCK,
        "candidates_digest": CANDIDATES,
        "history": batch.history_size,
        "profiles": len(batch.history),
        "v7_only_profiles": sum(p.v8 is None for p in batch.history),
        "candidates": n,
        "history_candidate_pairs": batch.history_size * n,
        "candidate_pairs": comb(n, 2),
        "threshold_percent": THRESHOLD,
        "blocked": len(result.blocked),
        "review": len(result.review),
        "clear": len(result.clear),
        "screening_digest": digest(asdict(result)),
        "profile_digest": digest(
            [[asdict(p) for p in batch.history], [asdict(c) for c in batch.candidates]]
        ),
        "release_evidence": False,
    }


def verify_round(folder: Path, candidates: Path) -> Batch:
    batch = private_batch(folder, candidates)
    if digest(summary(batch)) != digest(json.loads(store.data_file(RECORD))):
        raise ValueError("분리 결과 또는 수치 조건이 고정 기록과 다릅니다.")
    return batch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("candidates", type=Path)
    args = parser.parse_args()
    try:
        batch = verify_round(args.folder, args.candidates)
    except (OSError, ValueError, RecursionError):
        parser.exit(2, "고정한 자료와 분리 기록을 확인하세요.\n")
    print(json.dumps(summary(batch), indent=2))
    if batch.screening.status != "eligible":
        parser.exit(1, "중복 또는 검토 대상이 남았습니다.\n")


if __name__ == "__main__":
    main()
