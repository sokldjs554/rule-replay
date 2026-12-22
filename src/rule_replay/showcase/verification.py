"""Verify responses against one trusted commit, stopping at the first final decision."""

import json
from collections.abc import Iterable, Iterator
from dataclasses import asdict
from time import sleep
from typing import Literal

from rule_replay.showcase.build import revision
from rule_replay.showcase.delivery import MAX_ROUNDS, Probe, Target, collect
from rule_replay.showcase.delivery_check import classify_round, summarize
from rule_replay.showcase.inputs import Manifest


def observations(expected: Manifest, target: Target) -> Iterator[Probe]:
    for index in range(MAX_ROUNDS):
        if index and target.loopback_port is None:
            sleep(2)
        yield collect(expected, target)


def report(
    expected: Manifest,
    probes: Iterable[Probe],
    *,
    source: Literal["https", "loopback"],
    check: bool = True,
) -> int:
    """The report contains no response bodies, request URLs, or cookies."""
    history = []
    rounds = []
    decision = None
    for probe in probes:
        if probe.commit != expected.commit or revision() != expected.commit:
            raise ValueError("관측 중 기준 커밋이 변경됐습니다.")
        history.append(probe)
        row = asdict(probe)
        rounds.append(row)
        if check:
            row["result"] = asdict(classify_round(probe))
            decision = summarize(tuple(history))
            if decision.state != "pending":
                break
        elif source == "https":
            break
    if not rounds:
        raise ValueError("수집한 응답이 없습니다.")
    print(
        json.dumps(
            {
                "source": source,
                "commit": expected.commit,
                "rounds": rounds,
                "decision": asdict(decision) if decision else None,
            },
            indent=2,
        )
    )
    if not check or decision.state == "verified":
        return 0
    return 1 if decision.state == "blocked" else 2
