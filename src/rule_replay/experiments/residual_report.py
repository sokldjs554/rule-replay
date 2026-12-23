"""Audit recorded decisions and two offline sensitivity checks. Never route live orders."""

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Literal

from rule_replay import store
from rule_replay.experiments import independent_retry
from rule_replay.experiments.residual import audit_candidate, diagnose
from rule_replay.experiments.residual_inputs import Diagnosis, Summary, Trial, validate_trials
from rule_replay.experiments.retry_inputs import Scored
from rule_replay.models import Contract
from rule_replay.policy.document import digest

RECORD = "residual-58"
FINGERPRINT = "49fb20d25c1a6581e88429b8343f034a44e23547fd64e94503329d4df42a064f"


class VersionCounts(Contract):
    raw_correct: int
    guarded_correct: int
    attempts: int
    diagnoses: dict[Diagnosis, int]


class Simulation(Contract):
    v8_only: Summary
    both: Summary


class Report(Contract):
    dataset: Literal["residual-58"] = RECORD
    v7: VersionCounts
    v8: VersionCounts
    changed_orders: int
    changed_correct: int
    stable_correct: int
    observed: Summary
    simulated: Simulation
    release_evidence: Literal[False] = False


def _scenario(rows: tuple[Scored, ...], versions: tuple[str, ...]) -> Summary:
    # The counterfactual intervention sees the two responses, never the human label.
    trials = tuple(
        Trial(
            r,
            "승인"
            if r.version in versions
            and r.called
            and r.original == r.reply == "거절"
            and r.shadow == "검토"
            else r.shadow,
        )
        for r in rows
    )
    return audit_candidate(trials)


def summarize(rows: tuple[Scored, ...]) -> Report:
    trials = tuple(Trial(r, r.shadow) for r in rows)
    validate_trials(trials)
    observed = audit_candidate(trials)

    def counts(version):
        selected = [r for r in rows if r.version == version]
        return VersionCounts(
            raw_correct=sum(r.original == r.expected for r in selected),
            guarded_correct=sum(r.baseline.outcome == r.expected for r in selected),
            attempts=sum(r.called for r in selected),
            diagnoses=dict(Counter(diagnose(r) for r in selected)),
        )

    old = {r.order_id: r for r in rows if r.version == "v7"}
    new = {r.order_id: r for r in rows if r.version == "v8"}
    changed = {k for k in old if old[k].expected != new[k].expected}
    correct = {k for k in old if all(r.shadow == r.expected for r in (old[k], new[k]))}
    return Report(
        v7=counts("v7"),
        v8=counts("v8"),
        changed_orders=len(changed),
        changed_correct=len(correct & changed),
        stable_correct=len(correct - changed),
        observed=observed,
        simulated=Simulation(v8_only=_scenario(rows, ("v8",)), both=_scenario(rows, ("v7", "v8"))),
    )


def binding(data: dict) -> str:
    return digest([RECORD, independent_retry.FINGERPRINT, data])


def report() -> Report:
    data = json.loads(store.data_file(RECORD))
    if binding(data) != FINGERPRINT:
        raise ValueError("잔여 실패 집계가 달라졌습니다.")
    result = Report.model_validate(data)
    previous = independent_retry.report()
    for v in ("v7", "v8"):
        c = getattr(result, v)
        prior = previous["audit"][v]
        if (
            sum(c.diagnoses.values()) != prior["n"]
            or c.raw_correct != previous["metrics"][v]["raw_correct"]
            or c.attempts != prior["attempts"]
            or c.guarded_correct != prior["before_correct"]
            or c.diagnoses.get("correct", 0) != prior["after_correct"]
        ):
            raise ValueError("독립 평가와 잔여 실패 집계가 다릅니다.")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", nargs=3, type=Path, metavar=("HISTORY", "CANDIDATES", "RUN"))
    args = parser.parse_args()
    try:
        frozen = report()
        if args.verify:
            rows = independent_retry.verified_rows(*args.verify)
            if summarize(rows) != frozen:
                raise ValueError
    except (ValueError, OSError, RecursionError, KeyError, TypeError, StopIteration):
        parser.exit(2, "독립 평가 기록과 잔여 실패 집계를 확인하세요.\n")
    print(frozen.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
