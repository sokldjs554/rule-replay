"""Verify the bundled observations and score them without new model calls."""

import json
from typing import Annotated, Literal

from pydantic import Field, StrictBool, StrictInt

from rule_replay.experiments.ablation import Arm, Comparison, Run, compare
from rule_replay.experiments.benchmark import CONFIGS, DATA, MODELS, PAIRS, REPEATS, inputs
from rule_replay.experiments.inference_stats import (
    Adjusted,
    Hypothesis,
    SafetyBound,
    holm,
    zero_event_bound,
)
from rule_replay.experiments.latency import Latency, Timing, compare_latency
from rule_replay.experiments.paired import Pair, PairedResult, compare_pairs
from rule_replay.models import Contract, Key
from rule_replay.policy.document import digest

Number = Annotated[StrictInt, Field(ge=0, le=10**12)]
Name = Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.:/ -]{0,95}$")]
Code = Literal["A", "B", "C", "D", "E"]


class RunInput(Contract):
    family: Key
    case_id: Key
    repeat: Number
    success: StrictBool
    cost_microusd: Number
    latency_ms: Number


class ArmInput(Contract):
    mode: Literal["replay", "live"]
    policy: Name
    prompt: Name
    retrieval: Name
    model: Name
    runs: tuple[RunInput, ...] = Field(min_length=1, max_length=500)

    def to_arm(self) -> Arm:
        return Arm(
            **self.model_dump(exclude={"runs"}),
            runs=tuple(Run(**r.model_dump()) for r in self.runs),
        )


class ComparisonRequest(Contract):
    baseline: ArmInput
    candidate: ArmInput
    draws: Annotated[StrictInt, Field(ge=1, le=5000)] = 2000
    seed: Number = 42


class Observation(Contract):
    arm: Code
    case_id: Key
    repeat: Number
    prediction: Literal["standard", "fresh"]
    latency_us: Number


class Capture(Contract):
    source: str
    runtime: str
    observations: tuple[Observation, ...]
    digest: str


def model_timings(capture: Capture) -> tuple[Timing, ...]:
    """Preserve original microseconds for the B/E comparison, before rounding to ms."""
    return tuple(
        Timing(obs.case_id, obs.repeat, obs.arm, obs.latency_us)
        for obs in capture.observations
        if obs.arm in ("B", "E")
    )


class Case(Contract):
    id: Key
    family: Key
    title: str
    question: str
    expected: Key


class FamilyEvidence(Contract):
    family: Key
    case_ids: tuple[Key, ...]
    attempts_per_arm: int
    hits: dict[Code, int]

    def passed(self, arm: Code) -> bool:
        return self.hits[arm] == self.attempts_per_arm


class ZeroEventExample(Contract):
    """Hypothetical independent trials, never derived from the retrieval experiment."""

    scope: Literal["hypothetical"] = "hypothetical"
    violations: Literal[0] = 0
    confidence: float = 0.95
    limit: float = 0.01
    release_evidence: Literal[False] = False
    bounds: tuple[SafetyBound, ...]


class Inference(Contract):
    adjustment: Literal["holm"]
    adjusted: dict[str, Adjusted]
    pairs: dict[str, tuple[Code, Code]]
    families: tuple[FamilyEvidence, ...]
    protocol_digest: str
    alpha: float = Field(gt=0, lt=1)
    rule: Literal["all-correct"]
    test: Literal["mcnemar-two-sided-exact"]
    release_evidence: Literal[False] = False


def _inference(
    source: str, cases: dict[str, Case], arms: dict[str, Arm]
) -> tuple[Inference, dict[str, PairedResult]]:
    """Group the validated full grid once, before selecting a contrast or filtering the UI."""
    members: dict[str, list[str]] = {}
    for case in sorted(cases.values(), key=lambda c: c.id):
        members.setdefault(case.family, []).append(case.id)
    pairs = {a + b: (a, b) for a, b in PAIRS}
    # Bind the analysis definition to the input snapshot, independently of observed outcomes.
    alpha = 0.05
    settings = dict(
        test="mcnemar-two-sided-exact", rule="all-correct", alpha=alpha, adjustment="holm"
    )
    protocol = dict(
        source=source,
        pairs=PAIRS,
        members=members,
        repeats=REPEATS,
        **settings,
    )
    hits = {family: dict.fromkeys(arms, 0) for family in members}
    for code, arm in arms.items():
        for run in arm.runs:
            hits[run.family][code] += int(run.success)
    families = tuple(
        FamilyEvidence(
            family=f, case_ids=tuple(ids), attempts_per_arm=len(ids) * REPEATS, hits=hits[f]
        )
        for f, ids in sorted(members.items())
    )
    paired = {
        key: compare_pairs(tuple(Pair(f.family, f.passed(a), f.passed(b)) for f in families))
        for key, (a, b) in pairs.items()
    }
    hypotheses = tuple(Hypothesis(key, paired[key].p_exact) for key in pairs)
    inference = Inference(
        pairs=pairs,
        families=families,
        protocol_digest=digest(protocol),
        adjusted={item.key: item for item in holm(hypotheses, alpha)},
        **settings,
    )
    return inference, paired


class Report(Contract):
    zero_event_example: ZeroEventExample
    inference: Inference
    capture: Capture
    configs: dict[Code, dict[str, str]]
    models: dict[str, tuple[str, str]]
    cases: tuple[Case, ...]
    comparisons: dict[str, Comparison]
    paired_families: dict[str, PairedResult]
    paired_latency: dict[Literal["BE"], Latency]
    repeats: int
    draws: int
    seed: int
    mode: Literal["live"] = "live"
    metric: Literal["clause-top1"] = "clause-top1"
    cost_scope: Literal["external-api-only"] = "external-api-only"


def score_capture(raw: dict) -> Report:
    selected, _, source = inputs()
    capture = Capture.model_validate(raw)
    if (
        capture.source != source
        or digest(capture.model_dump(exclude={"digest"})) != capture.digest
    ):
        raise ValueError("Snapshot or observation digest mismatch")
    cases = {
        c.id: Case(
            id=c.id, family=c.family, title=c.title, question=c.question, expected=c.references[0]
        )
        for c in selected
    }
    expected = {(arm, case_id, r) for arm in CONFIGS for case_id in cases for r in range(REPEATS)}
    rows: dict[str, list[Run]] = {arm: [] for arm in CONFIGS}
    for obs in capture.observations:
        key = (obs.arm, obs.case_id, obs.repeat)
        if key not in expected:
            raise ValueError("Unexpected or duplicate observation")
        expected.remove(key)
        case = cases[obs.case_id]
        # Only external API fees are counted. The benchmark runs entirely on CPU.
        rows[obs.arm].append(
            Run(
                case.family,
                case.id,
                obs.repeat,
                obs.prediction == case.expected,
                0,
                (obs.latency_us + 500) // 1000,
            )
        )
    if expected:
        raise ValueError("Missing observations")
    arms = {k: Arm(mode="live", **config, runs=tuple(rows[k])) for k, config in CONFIGS.items()}
    draws, seed = 2000, 42
    inference, paired = _inference(source, cases, arms)
    results = {
        key: compare(arms[a], arms[b], draws=draws, seed=seed)
        for key, (a, b) in inference.pairs.items()
    }
    return Report(
        zero_event_example=ZeroEventExample(
            bounds=tuple(zero_event_bound(n) for n in (0, 100, 298, 299, 500))
        ),
        inference=inference,
        capture=capture,
        configs=CONFIGS,
        models=MODELS,
        cases=tuple(cases.values()),
        comparisons=results,
        paired_families=paired,
        paired_latency={"BE": compare_latency(tuple(cases), model_timings(capture), REPEATS)},
        repeats=REPEATS,
        draws=draws,
        seed=seed,
    )


def recorded_report() -> Report:
    return score_capture(
        json.loads(DATA.joinpath("retrieval_runs.json").read_text(encoding="utf8"))
    )
