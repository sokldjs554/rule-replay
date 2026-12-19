"""Read verified local concurrency traces. No worker or HTTP client runs on the read path."""

import gzip
import json
import re
import zlib
from dataclasses import dataclass
from functools import lru_cache
from importlib.resources import files
from typing import Annotated, Literal

from pydantic import Field, StrictInt

from rule_replay.models import Contract
from rule_replay.policy.document import digest

LEVELS = (1, 5, 20, 50, 100)
HEADER = "clients,client,sequence,start_us,response_us,status,worker_us,finish_us"
DATA = files("rule_replay").joinpath("data")
ROW = re.compile(r"[0-9]+(?:,[0-9]+){5}(?:,(?:-1|[0-9]+)){2}")
Positive = Annotated[StrictInt, Field(gt=0)]


@dataclass(frozen=True, slots=True)
class Attempt:
    client: int
    sequence: int
    start_us: int
    response_us: int
    status: int
    worker_us: int
    finish_us: int

    def __post_init__(self):
        fields = (
            self.client,
            self.sequence,
            self.start_us,
            self.response_us,
            self.status,
            self.worker_us,
            self.finish_us,
        )
        if any(type(v) is not int for v in fields):
            raise ValueError("Expected integer attempt fields")
        if min(self.client, self.sequence) < 1 or not 0 <= self.start_us <= self.response_us:
            raise ValueError("Invalid request coordinates")
        if self.status == 202:
            if not self.response_us <= self.worker_us <= self.finish_us:
                raise ValueError("Invalid worker times")
        elif self.status in (0, 429) or 500 <= self.status <= 599:
            if (self.worker_us, self.finish_us) != (-1, -1):
                raise ValueError("Rejected requests cannot have worker times")
        else:
            raise ValueError("Unexpected response code")


class Stage(Contract):
    clients: Positive
    db_peak: Positive
    verified: Annotated[StrictInt, Field(ge=0)]


class Metadata(Contract):
    protocol: Literal["load-loopback-v1"]
    seconds: Literal[300]
    stages: tuple[Stage, ...]
    rpm: Literal[200000]
    delay_ms: Literal[10]
    workers: Literal[1]
    python: str
    os: str
    machine: str
    sqlite: str
    fastapi: str
    uvicorn: str
    sqlalchemy: str
    digest: str


@dataclass(frozen=True)
class Bundle:
    info: Metadata
    csv_text: str
    groups: tuple[tuple[Attempt, ...], ...]


def check_stage(rows: tuple[Attempt, ...], stage: Stage, window_us: int):
    # A sender posts its next request only once the previous attempt has ended.
    last: dict[int, Attempt] = {}
    completed = []
    for r in rows:
        if r.start_us >= window_us or r.client > stage.clients:
            raise ValueError("Unexpected load stage")
        previous = last.get(r.client)
        if r.sequence != (previous.sequence + 1 if previous else 1):
            raise ValueError("Missing or duplicate sequence")
        if previous and r.start_us < max(previous.finish_us, previous.response_us):
            raise ValueError("Overlapping requests from one client")
        last[r.client] = r
        if r.status == 202:
            completed.append(r)
    if len(last) != stage.clients or len(completed) != stage.verified:
        raise ValueError("Incomplete stage or worker ledger mismatch")
    if stage.db_peak > stage.clients + 1:
        raise ValueError("Impossible connection count")
    end = 0
    for r in sorted(completed, key=lambda x: (x.worker_us, x.finish_us)):
        if r.worker_us < end:
            raise ValueError("Overlapping single-worker jobs")
        end = r.finish_us


def validate(raw: dict, text: str) -> Bundle:
    info = Metadata.model_validate(raw)
    if tuple(s.clients for s in info.stages) != LEVELS:
        raise ValueError("Mismatched stage plan")
    if digest([info.model_dump(exclude={"digest"}), text]) != info.digest:
        raise ValueError("Mismatched load metadata or CSV")
    lines = iter(text.splitlines())
    if next(lines, None) != HEADER:
        raise ValueError("Unexpected load header")
    data: dict[int, list[Attempt]] = {n: [] for n in LEVELS}
    for line in lines:
        if not ROW.fullmatch(line):
            raise ValueError("Invalid load record")
        clients, *fields = map(int, line.split(","))
        if clients not in data:
            raise ValueError("Unknown client count")
        data[clients].append(Attempt(*fields))
    groups = tuple(tuple(rows) for rows in data.values())
    for stage, rows in zip(info.stages, groups, strict=True):
        check_stage(rows, stage, info.seconds * 1_000_000)
    return Bundle(info, text, groups)


@lru_cache(maxsize=1)
def recorded() -> Bundle:
    try:
        info = json.loads(DATA.joinpath("load.json").read_text(encoding="utf8"))
        text = gzip.decompress(DATA.joinpath("load.csv.gz").read_bytes()).decode("ascii")
    except (OSError, EOFError, zlib.error) as exc:
        raise ValueError("Unreadable load capture") from exc
    return validate(info, text)
