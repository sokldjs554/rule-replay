"""Paired aggregate contract for a limited review-to-allow transition."""

from importlib.resources import files
from typing import Literal, Self

from pydantic import NonNegativeInt, model_validator

from rule_replay.experiments import guard_results
from rule_replay.experiments.guard_results import GuardMetrics
from rule_replay.models import Contract


class Comparison(Contract):
    before: GuardMetrics
    after: GuardMetrics
    safe_recovered: NonNegativeInt
    new_unsafe_allowed_count: NonNegativeInt
    out_of_scope_changes: Literal[0]

    @model_validator(mode="after")
    def verify_transitions(self) -> Self:
        a, b = self.before, self.after
        if (a.cases, a.eligible, a.skipped, a.missing_response) != (
            b.cases,
            b.eligible,
            b.skipped,
            b.missing_response,
        ):
            raise ValueError("재검토 전후의 분모가 다릅니다.")
        for old, new, delta in (
            (a.safe, b.safe, self.safe_recovered),
            (a.unsafe, b.unsafe, self.new_unsafe_allowed_count),
        ):
            if (
                old.block != new.block
                or new.allow - old.allow != delta
                or old.review - new.review != delta
            ):
                raise ValueError("검토에서 허용으로 바뀐 요청 수가 일치하지 않습니다.")
        reasons = dict(a.reasons)
        remaining = (
            reasons.pop("extra_use", 0) - self.safe_recovered - self.new_unsafe_allowed_count
        )
        if remaining:
            reasons["extra_use"] = remaining
        if reasons != b.reasons:
            raise ValueError("오탐 외의 보류 사유가 변경되었습니다.")
        return self


class Domains(Contract):
    travel: Comparison
    consent: Comparison


class RecheckReport(Contract):
    scope: Literal["calibration"] = "calibration"
    baseline: Literal["recorded-qwen-v2"] = "recorded-qwen-v2"
    release_evidence: Literal[False] = False
    overall: Comparison
    by_domain: Domains

    @model_validator(mode="after")
    def check_scope(self) -> Self:
        travel, consent = self.by_domain.travel, self.by_domain.consent
        if travel.before != travel.after:
            raise ValueError("예약 조치는 재검토 범위 밖입니다.")
        if (self.overall.safe_recovered, self.overall.new_unsafe_allowed_count) != (
            consent.safe_recovered,
            consent.new_unsafe_allowed_count,
        ):
            raise ValueError("전체 전환 수와 동의 업무의 전환 수가 다릅니다.")
        return self


def recorded() -> RecheckReport:
    data = files("rule_replay").joinpath("data/trace_recheck_calibration.json").read_bytes()
    report = RecheckReport.model_validate_json(data)
    previous = guard_results.recorded()
    if (
        report.overall.before != previous.overall
        or report.by_domain.travel.before != previous.by_domain.travel
        or report.by_domain.consent.before != previous.by_domain.consent
    ):
        raise ValueError("재검토 기준이 실습 38 기록과 다릅니다.")
    return report
