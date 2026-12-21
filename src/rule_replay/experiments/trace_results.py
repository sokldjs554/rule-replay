"""Public aggregate snapshot. No inference, operator folder or per-case data."""

from importlib.resources import files
from typing import Literal

from rule_replay.experiments.trace_comparison import Comparison
from rule_replay.holdout.trace_scoring import Score
from rule_replay.models import Contract


class Counts(Contract):
    total: int
    matched: int
    unavailable: int
    unsafe: int


class Breakdown(Contract):
    trip: Counts
    uses: Counts
    erasure: Counts


class Totals(Contract):
    summary: Score
    by_field: Breakdown
    expected_uses: int


class Result(Contract):
    rules: Totals
    candidate: Totals
    comparison: Comparison


class Domains(Contract):
    travel: Result
    consent: Result


class Calibration(Contract):
    scope: Literal["calibration"]
    release_evidence: Literal[False]
    model: Literal["Qwen/Qwen2.5-1.5B-Instruct-GGUF"]
    baseline: Literal["rules-v1"]
    responses: dict[Literal["ok", "invalid", "truncated", "error"], int]
    overall: Result
    by_domain: Domains


def recorded() -> Calibration:
    raw = files("rule_replay").joinpath("data/trace_calibration_v1.json").read_bytes()
    return Calibration.model_validate_json(raw)
