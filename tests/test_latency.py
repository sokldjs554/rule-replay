"""Independent checks using explicit slots and the empirical distribution."""

import json
from itertools import product

from rule_replay.experiments.benchmark import DATA
from rule_replay.experiments.latency import Latency, Timing, compare_latency
from rule_replay.experiments.report import score_capture
from rule_replay.policy.document import digest


def test_missing_zero_and_unknown_are_distinct():
    missing = object()
    for slots in product((missing, None, 0, 7), repeat=6):
        rows = tuple(
            Timing("A", i // 2, "BE"[i % 2], value)
            for i, value in enumerate(slots)
            if value is not missing
        )
        deltas = sorted(
            e - b
            for b, e in zip(slots[::2], slots[1::2], strict=True)
            if isinstance(e, int) and isinstance(b, int)
        )
        n = len(deltas)
        # At most three pairs: nearest-rank p50 is the lower median, p95 and p99 are max.
        high = deltas[-1] if n else None
        assert compare_latency(("A",), rows[::-1], 3) == Latency(
            3,
            n,
            3 - n,
            deltas.count(-7),
            deltas.count(0),
            deltas.count(7),
            deltas[(n - 1) // 2] if n else None,
            high,
            high,
        ), slots


def test_percentile_boundaries_for_one_to_two_hundred_pairs():
    cases = tuple(str(i) for i in range(40))
    rows = []
    for n in range(1, 201):
        case, repeat = divmod(n - 1, 5)
        rows.extend([Timing(str(case), repeat, "E", n), Timing(str(case), repeat, "B", 101)])
        result = compare_latency(cases, tuple(rows), 5)
        for p in (50, 95, 99):
            value = getattr(result, f"p{p}_delta_us")
            # First value whose empirical cumulative probability reaches p%.
            assert value == next(i - 101 for i in range(1, n + 1) if 100 * i >= p * n)


def test_report_uses_microseconds_before_rounding_and_only_the_model_pair():
    raw = json.loads(DATA.joinpath("retrieval_runs.json").read_text(encoding="utf8"))
    raw["observations"].reverse()
    for obs in raw["observations"]:
        obs["latency_us"] = {"B": 1001, "E": 1000}.get(obs["arm"], 999999)
    raw.pop("digest")
    raw["digest"] = digest(raw)
    report = score_capture(raw)
    assert report.paired_latency == {"BE": Latency(33, 33, 0, 33, 0, 0, -1, -1, -1)}
    assert (
        report.comparisons["BE"].baseline.p95_ms == report.comparisons["BE"].candidate.p95_ms == 1
    )
