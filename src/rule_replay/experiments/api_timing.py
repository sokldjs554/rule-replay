"""Verify and inspect a serial, local evaluation benchmark without starting a worker."""

import gzip
import json
import zlib
from bisect import bisect_right
from dataclasses import dataclass
from functools import lru_cache
from importlib.resources import files
from typing import Annotated, Literal

from pydantic import Field, StrictInt

from rule_replay import store
from rule_replay.experiments.tail_latency import (
    SUBMIT_P95_US,
    SUBMIT_P99_US,
    Latency,
    RoundStats,
    Sample,
    summarize,
)
from rule_replay.models import Contract
from rule_replay.policy.document import digest

Metric = Literal["submit_us", "status_us", "completion_us"]
METRICS: tuple[Metric, ...] = ("submit_us", "status_us", "completion_us")
EDGES = (0, 5_000, 10_000, 20_000, 50_000, 100_000, 300_000, 800_000)
HEADER = "round,sequence,submit_us,status_us,completion_us"
DATA = files("rule_replay").joinpath("data")


class Metadata(Contract):
    protocol: Literal["evaluation-loopback-v1"] = Field(alias="schema")
    rounds: Literal[3]
    warmup_seconds: Literal[60]
    warmup_cycles: tuple[Annotated[StrictInt, Field(gt=0)], ...] = Field(
        min_length=3, max_length=3
    )
    count: Literal[10000]
    rpm: Literal[200000]
    python: str
    os: str
    machine: str
    sqlite: str
    fastapi: str
    uvicorn: str
    sqlalchemy: str
    trace: str
    digest: str


@dataclass(frozen=True)
class Bundle:
    info: Metadata
    csv_text: str
    samples: tuple[Sample, ...]


class Bucket(Contract):
    lower_us: int
    upper_us: int | None
    count: int
    slowest: Sample | None


class Series(Contract):
    round_id: int
    metric: Metric
    buckets: tuple[Bucket, ...]
    examples: dict[Literal["p50_us", "p95_us", "p99_us"], Sample]


class Report(Contract):
    info: Metadata
    series: tuple[Series, ...]
    round_stats: tuple[RoundStats, ...]
    submit_targets_us: dict[Literal["p95", "p99"], int]
    release_evidence: Literal[False] = False


def validate(raw: dict, text: str) -> Bundle:
    info = Metadata.model_validate(raw)
    if info.trace != digest([store.PROJECT, "trace", "sample"]) or info.digest != digest(
        [info.model_dump(by_alias=True, exclude={"digest"}), text]
    ):
        raise ValueError("Mismatched benchmark metadata or CSV")
    lines = text.splitlines()
    if len(lines) != 1 + info.count * info.rounds or lines[0] != HEADER:
        raise ValueError("Unexpected timing file shape")
    samples = []
    for index, line in enumerate(lines[1:]):
        cells = line.split(",")
        if len(cells) != 5 or not line.isascii() or not all(c.isdecimal() for c in cells):
            raise ValueError("Expected five unsigned integers")
        row = Sample(*map(int, cells))
        run, offset = divmod(index, info.count)
        if (row.round, row.sequence) != (run + 1, offset + 1):
            raise ValueError("Missing or out-of-order sample")
        if row.completion_us < row.submit_us + row.status_us:
            raise ValueError("Completion cannot be shorter than its two requests")
        samples.append(row)
    return Bundle(info, text, tuple(samples))


@lru_cache(maxsize=1)
def recorded() -> Bundle:
    try:
        info = json.loads(DATA.joinpath("api_timing.json").read_text(encoding="utf8"))
        text = gzip.decompress(DATA.joinpath("api_timing.csv.gz").read_bytes()).decode("ascii")
    except (OSError, EOFError, zlib.error) as exc:
        raise ValueError("Unreadable benchmark") from exc
    return validate(info, text)


def histogram(rows: tuple[Sample, ...], metric: Metric) -> tuple[Bucket, ...]:
    counts = [0] * len(EDGES)
    examples: list[Sample | None] = [None] * len(EDGES)
    for row in rows:
        value = getattr(row, metric)
        index = bisect_right(EDGES, value) - 1
        counts[index] += 1
        previous = examples[index]
        if previous is None or value > getattr(previous, metric):
            examples[index] = row
    return tuple(
        Bucket(
            lower_us=edge,
            upper_us=EDGES[i + 1] if i + 1 < len(EDGES) else None,
            count=counts[i],
            slowest=examples[i],
        )
        for i, edge in enumerate(EDGES)
    )


def series_for(rows: tuple[Sample, ...], metric: Metric, latency: Latency) -> Series:
    # Ties use the first request in CSV order. Keep the three times on that same request.
    def first(value: int) -> Sample:
        return next(row for row in rows if getattr(row, metric) == value)

    return Series(
        round_id=rows[0].round,
        metric=metric,
        buckets=histogram(rows, metric),
        examples={
            "p50_us": first(latency.p50_us),
            "p95_us": first(latency.p95_us),
            "p99_us": first(latency.p99_us),
        },
    )


def analyze(bundle: Bundle) -> Report:
    """Use the verified CSV order to link each round's statistics to its histogram."""
    size = bundle.info.count
    stats = summarize(bundle.samples, rounds=bundle.info.rounds, per_round=size)
    series = []
    for i, result in enumerate(stats):
        rows = bundle.samples[i * size : (i + 1) * size]
        for metric in METRICS:
            series.append(series_for(rows, metric, getattr(result, metric.removesuffix("_us"))))
    return Report(
        info=bundle.info,
        round_stats=stats,
        submit_targets_us={"p95": SUBMIT_P95_US, "p99": SUBMIT_P99_US},
        series=tuple(series),
    )


@lru_cache(maxsize=1)
def report() -> Report:
    return analyze(recorded())
