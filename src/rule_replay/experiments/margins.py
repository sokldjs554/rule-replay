"""Validate the two-clause CPU measurements before presenting a deferral experiment."""

import json
from itertools import product
from typing import Annotated, Literal

from pydantic import Field, StrictInt

from rule_replay.experiments.benchmark import CONFIGS, DATA, REPEATS, inputs
from rule_replay.experiments.selective import Point, Sample, build_curve
from rule_replay.models import Contract, Key
from rule_replay.policy.document import digest

Arm = Literal["B", "E"]
Label = Literal["standard", "fresh"]
Cosine = Annotated[StrictInt, Field(ge=-1_000_000, le=1_000_000)]


class Observation(Contract):
    arm: Arm
    case_id: Key
    repeat: Annotated[StrictInt, Field(ge=0, lt=REPEATS)]
    standard: Cosine
    fresh: Cosine


class Metadata(Contract):
    version: Literal["clause-scores-v1"]
    source: str
    digest: str
    runtime: str
    numpy: str
    tokenizers: str


class Capture(Metadata):
    observations: tuple[Observation, ...]


class Row(Observation):
    prediction: Label
    expected: Label
    correct: bool
    margin: int


class Report(Metadata):
    models: dict[Arm, str]
    repeats: int
    rows: tuple[Row, ...]
    curves: dict[Arm, tuple[Point, ...]]
    release_evidence: Literal[False] = False


def samples(rows: tuple[Row, ...], arm: Arm) -> tuple[Sample, ...]:
    return tuple(
        Sample(row.case_id, row.repeat, row.margin, row.correct) for row in rows if row.arm == arm
    )


def validate(raw: dict) -> Report:
    capture = Capture.model_validate(raw)
    cases, _, source = inputs()
    if (
        source != capture.source
        or digest(capture.model_dump(exclude={"digest"})) != capture.digest
    ):
        raise ValueError("Score capture does not match benchmark or digest")
    answers = {case.id: case.references[0] for case in cases}
    arms: tuple[Arm, ...] = ("B", "E")
    pending = set(product(arms, answers, range(REPEATS)))
    rows = []
    for obs in capture.observations:
        key = obs.arm, obs.case_id, obs.repeat
        if key not in pending:
            raise ValueError("Unexpected or duplicate score")
        pending.remove(key)
        # Preserve the v8 index order for ties after rounding each similarity.
        prediction = "standard" if obs.standard >= obs.fresh else "fresh"
        expected = answers[obs.case_id]
        rows.append(
            Row(
                **obs.model_dump(),
                prediction=prediction,
                expected=expected,
                correct=prediction == expected,
                margin=abs(obs.standard - obs.fresh),
            )
        )
    if pending:
        raise ValueError("Incomplete score capture")
    ordered = tuple(sorted(rows, key=lambda r: (r.arm, r.repeat, r.case_id)))
    return Report(
        **capture.model_dump(exclude={"observations"}),
        models={arm: CONFIGS[arm]["model"] for arm in arms},
        repeats=REPEATS,
        rows=ordered,
        curves={arm: build_curve(samples(ordered, arm)) for arm in arms},
    )


def recorded() -> Report:
    return validate(json.loads(DATA.joinpath("clause_scores.json").read_text(encoding="utf8")))
