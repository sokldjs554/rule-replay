"""Phase timings for successful jobs, grouped by the start time of the POST."""

from functools import lru_cache
from typing import Literal

from rule_replay.experiments.load_capture import Attempt, Metadata, recorded
from rule_replay.experiments.load_stats import LoadStats, summarize
from rule_replay.models import Contract

SLICE_SECONDS = 30


class Slice(Contract):
    start_s: int
    accepted: int
    longest_wait: Attempt | None


class Profile(Contract):
    clients: int
    stats: LoadStats
    peak_requests: tuple[Attempt, ...]
    # Means include the entire lifetime of accepted jobs, even if they finish late.
    mean_submit_us: float | None
    mean_wait_us: float | None
    mean_work_us: float | None
    worker_busy_us: int
    timeline: tuple[Slice, ...]


class Report(Contract):
    info: Metadata
    slice_seconds: int
    profiles: tuple[Profile, ...]
    release_evidence: Literal[False] = False


def profile(clients: int, rows: tuple[Attempt, ...], seconds: int) -> Profile:
    slices: list[list[Attempt]] = [[] for _ in range(0, seconds, SLICE_SECONDS)]
    submit = wait = work = busy = 0
    window_us = seconds * 1_000_000
    stats = summarize(rows, clients=clients, window_us=window_us)
    count = stats.accepted
    peak = stats.first_peak_us
    waiting = []
    for row in rows:
        if row.status != 202:
            continue
        slices[row.start_us // (SLICE_SECONDS * 1_000_000)].append(row)
        if peak is not None and row.response_us <= peak < row.worker_us:
            waiting.append(row)
        submit += row.response_us - row.start_us
        wait += row.worker_us - row.response_us
        work += row.finish_us - row.worker_us
        busy += max(0, min(window_us, row.finish_us) - row.worker_us)
    return Profile(
        clients=clients,
        stats=stats,
        peak_requests=tuple(sorted(waiting, key=lambda r: (r.response_us, r.client, r.sequence))),
        mean_submit_us=submit / count if count else None,
        mean_wait_us=wait / count if count else None,
        mean_work_us=work / count if count else None,
        worker_busy_us=busy,
        timeline=tuple(
            Slice(
                start_s=i * SLICE_SECONDS,
                accepted=len(group),
                longest_wait=max(
                    group,
                    key=lambda r: (
                        r.worker_us - r.response_us,
                        -r.start_us,
                        -r.client,
                        -r.sequence,
                    ),
                    default=None,
                ),
            )
            for i, group in enumerate(slices)
        ),
    )


@lru_cache(maxsize=1)
def report() -> Report:
    bundle = recorded()
    return Report(
        info=bundle.info,
        slice_seconds=SLICE_SECONDS,
        profiles=tuple(
            profile(s.clients, rows, bundle.info.seconds)
            for s, rows in zip(bundle.info.stages, bundle.groups, strict=True)
        ),
    )
