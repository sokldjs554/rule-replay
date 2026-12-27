"""Publish verified logical intervals without ticket identifiers or order records."""

from dataclasses import asdict
from typing import Literal

from rule_replay.experiments import handoff_cutoff_trial as trial
from rule_replay.experiments.handoff_closure_inputs import Finding, Summary
from rule_replay.experiments.handoff_cutoff import audit_cutoff, certify_span
from rule_replay.experiments.preflight_inputs import Model
from rule_replay.models import Contract
from rule_replay.policy.document import digest
from rule_replay.release.gate import Decision

OBSERVATIONS = "ad82033999a555b237d043bb66ed1e6058d6bc6301d5728a587b752985f12027"
FINGERPRINT = "903f300a178e546b09c16e20ea9006c544f9bee73526cc560a0a6e96ad47ca4b"


class Window(Contract):
    start: int | None
    end: int | None
    finding: Finding


class Review(Contract):
    model: Model
    windows: tuple[Window, ...]
    summary: Summary
    decision: Decision


class Group(Contract):
    condition: str
    cutoff: int
    start: int | None
    end: int | None
    reviews: tuple[Review, Review]


class Report(Contract):
    dataset: Literal["return-handoff-cutoff-76"] = "return-handoff-cutoff-76"
    groups: tuple[Group, ...]
    release_evidence: Literal[False] = False


def _group(run: trial.Trial, name: str) -> Group:
    schedule = run.schedules[name]
    coverage, reviews = trial.check(run, name, audit_cutoff)
    rows = {r.incident: r for r in schedule.rows}
    windows = {}
    for guard, finding in zip(run.guards, coverage.findings, strict=True):
        key = guard.ticket.incident
        row = rows[key]
        span = certify_span(guard, row.first, row.last)
        windows[key] = Window(start=span.start, end=span.end, finding=finding)

    # Preserve the joint interval. Only the simulated gate decisions are per model.
    results = []
    for source, (summary, decision) in zip(run.sources, reviews, strict=True):
        keys = set(source.roster)
        selected = tuple(w for k, w in windows.items() if k in keys)
        if (
            len(selected) != source.orders
            or len(selected) != summary.resolved + summary.unsupported
        ):
            raise ValueError("종결 주장과 검증 대상 명단이 다릅니다.")
        results.append(
            Review(model=source.model, windows=selected, summary=summary, decision=decision)
        )
    return Group(
        condition=name,
        cutoff=schedule.cutoff,
        start=coverage.start,
        end=coverage.end,
        reviews=tuple(results),
    )


def project(run: trial.Trial) -> Report:
    if digest(asdict(run)) != OBSERVATIONS:
        raise ValueError("심사 시각 또는 원본 조회 기록이 다릅니다.")
    result = Report(groups=tuple(_group(run, name) for name in run.schedules))
    if digest(result.model_dump(mode="json")) != FINGERPRINT:
        raise ValueError("공통 구간 또는 모델별 합성 배포 심사가 다릅니다.")
    return result


def report() -> Report:
    return project(trial.replay())


if __name__ == "__main__":
    print(report().model_dump_json(indent=2))
