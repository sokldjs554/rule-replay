import csv
import io
import json
import os
import subprocess
import sys
from bisect import bisect_right
from dataclasses import replace

import pytest

from rule_replay.experiments import load_capture as load
from rule_replay.experiments.load_capture import Attempt, Stage
from rule_replay.experiments.load_profile import profile
from rule_replay.policy.document import digest

A = Attempt(1, 1, 10, 20, 202, 25, 50)
B = Attempt(2, 1, 15, 30, 202, 50, 100)


def test_occupied_worker_time_only_counts_inside_window():
    last = Attempt(1, 2, 30_000_000, 30_000_010, 202, 59_999_990, 60_000_090)
    after = Attempt(2, 2, 59_999_980, 60_000_000, 202, 60_000_100, 60_000_150)
    result = profile(2, (A, B, last, after), 60)
    assert result.worker_busy_us == 25 + 50 + 10
    assert result.mean_work_us == (25 + 50 + 100 + 50) / 4
    assert result.mean_wait_us == (5 + 20 + 29_999_980 + 100) / 4
    assert result.mean_submit_us == (10 + 15 + 10 + 20) / 4
    first, second = result.timeline
    assert (first.start_s, first.accepted, first.longest_wait) == (0, 2, B)
    assert (second.start_s, second.accepted, second.longest_wait) == (30, 2, last)


def test_empty_and_rejected_group_is_not_a_zero_duration_measurement():
    errors = tuple(Attempt(i, 1, 0, 1, code, -1, -1) for i, code in enumerate((0, 429, 503), 1))
    result = profile(3, errors, 60)
    assert result.stats.server_error_rate == 0.5
    assert result.stats.error_rate == 1
    assert (
        result.stats.throttled == result.stats.transport_errors == result.stats.server_errors == 1
    )
    assert result.worker_busy_us == 0
    assert result.mean_wait_us is result.mean_work_us is result.mean_submit_us is None
    assert all(b.longest_wait is None and b.accepted == 0 for b in result.timeline)


def test_tied_wait_uses_earlier_request():
    tied = replace(B, response_us=45)
    assert profile(2, (tied, A), 30).timeline[0].longest_wait == A


@pytest.mark.parametrize(
    "changes",
    [
        {"client": 0},
        {"sequence": -1},
        {"start_us": True},
        {"status": 201},
        {"start_us": -2},
        {"response_us": 9},
        {"worker_us": 19},
        {"finish_us": 24},
        {"status": 0},
        {"status": 429, "worker_us": -1},
        {"status": 500, "finish_us": -1},
        {"status": 600},
    ],
)
def test_invalid_observation(changes):
    with pytest.raises(ValueError):
        replace(A, **changes)


@pytest.mark.parametrize(
    "rows",
    [
        (A, A),
        (A, replace(B, sequence=2)),
        (A, replace(B, client=3)),
        (A, replace(B, worker_us=49)),
        (A, replace(B, start_us=100, response_us=100, worker_us=100)),
        (A, B, replace(A, sequence=2, worker_us=100, finish_us=101)),
    ],
)
def test_stage_invariants(rows):
    stage = Stage(clients=2, db_peak=2, verified=len(rows))
    with pytest.raises(ValueError):
        load.check_stage(rows, stage, 100)


def test_stale_ledger_is_rejected():
    stage = Stage(clients=2, db_peak=2, verified=1)
    with pytest.raises(ValueError):
        load.check_stage((A, B), stage, 100)


def test_peak_evidence_at_zero_excludes_immediate_dispatch_and_later_arrivals():
    rows = (
        Attempt(1, 1, 0, 0, 202, 0, 3),
        Attempt(2, 1, 0, 0, 202, 3, 5),
        Attempt(3, 1, 0, 0, 202, 5, 7),
        Attempt(4, 1, 1, 3, 202, 7, 9),
        Attempt(5, 1, 2, 30_000_000, 202, 30_000_010, 30_000_020),
    )
    result = profile(20, rows[::-1], 30)
    assert result.stats.first_peak_us == 0
    assert result.stats.peak_waiting == 2
    assert result.peak_requests == rows[1:3]
    assert (result.stats.completed, result.stats.drained) == (4, 1)


def test_transport_only_does_not_pass_the_http_target():
    result = profile(20, (Attempt(1, 1, 0, 10, 0, -1, -1),), 30)
    assert result.stats.error_rate == 1
    assert result.stats.server_error_rate is result.stats.meets_target is None
    assert result.stats.first_peak_us is None
    assert result.peak_requests == ()


def check_recorded_stats(summary, records, seconds):
    """Cross-check every reported field from the downloaded CSV via interval ranks."""
    window = seconds * 1_000_000
    accepted = [r for r in records if r["status"] == 202]
    completed = sum(r["finish_us"] < window for r in accepted)
    starts = sorted(r["response_us"] for r in accepted if r["response_us"] < window)
    ends = sorted(r["worker_us"] for r in accepted)
    # Only arrivals can set a new high. Departures at t no longer wait at t.
    depths = {t: bisect_right(starts, t) - bisect_right(ends, t) for t in starts}
    peak = max(depths.values(), default=0)
    first = min(t for t, depth in depths.items() if depth == peak) if peak else None
    assert summary["stats"] == {
        "attempts": len(records),
        "accepted": len(accepted),
        "completed": completed,
        "drained": len(accepted) - completed,
        "completed_rps": completed / seconds,
        "peak_waiting": peak,
        "first_peak_us": first,
        "server_errors": 0,
        "transport_errors": 0,
        "throttled": 0,
        "error_rate": 0,
        "server_error_rate": 0,
        "meets_target": True if summary["clients"] == 20 else None,
    }
    assert len(summary["peak_requests"]) == peak
    assert summary["peak_requests"] == sorted(
        [r for r in accepted if first is not None and r["response_us"] <= first < r["worker_us"]],
        key=lambda r: (r["response_us"], r["client"], r["sequence"]),
    )


def test_download_matches_all_stage_measurements(client):
    path = "/v1/experiments/load"
    report = client.get(path).raise_for_status().json()
    assert report["release_evidence"] is False
    info = report["info"]
    assert (info["seconds"], info["delay_ms"], info["workers"]) == (300, 10, 1)
    csv_file = client.get(path + ".csv").raise_for_status()
    assert csv_file.headers["content-type"].startswith("text/csv")
    assert "attachment" in csv_file.headers["content-disposition"]
    checksum = info.pop("digest")
    assert checksum == "2d7db67c22e6e00b185832fb9ec351cfffd63639da6ac9de3f5d80fbda590ae3"
    assert digest([info, csv_file.text]) == checksum
    assert [p["clients"] for p in report["profiles"]] == [1, 5, 20, 50, 100]
    groups = {}
    for row in csv.DictReader(io.StringIO(csv_file.text)):
        level = int(row.pop("clients"))
        groups.setdefault(level, []).append({k: int(v) for k, v in row.items()})
    for stage, summary in zip(info["stages"], report["profiles"], strict=True):
        level = stage["clients"]
        records = groups[level]
        check_recorded_stats(summary, records, info["seconds"])
        assert summary["clients"] == level
        assert {r["client"] for r in records} == set(range(1, level + 1))
        accepted = [r for r in records if r["status"] == 202]
        assert len(accepted) == stage["verified"] > 0
        assert 0 < summary["worker_busy_us"] <= 300_000_000
        duration = sum(r["finish_us"] - r["start_us"] for r in accepted) / len(accepted)
        assert sum(
            summary[k] for k in ("mean_submit_us", "mean_wait_us", "mean_work_us")
        ) == pytest.approx(duration)
        assert [s["start_s"] for s in summary["timeline"]] == list(range(0, 300, 30))
        for s in summary["timeline"]:
            group = [
                r
                for r in accepted
                if s["start_s"] <= r["start_us"] / 1_000_000 < s["start_s"] + 30
            ]
            assert s["accepted"] == len(group)
            if group:
                sample = s["longest_wait"]
                assert sample in group
                assert sample["worker_us"] - sample["response_us"] == max(
                    r["worker_us"] - r["response_us"] for r in group
                )
            else:
                assert s["longest_wait"] is None


@pytest.mark.parametrize(
    "change", ["hash", "header", "formula", "duration", "levels", "missing", "empty"]
)
def test_broken_capture(change):
    bundle = load.recorded()
    info = bundle.info.model_dump(mode="json")
    text = bundle.csv_text
    if change == "hash":
        info["digest"] = "0" * 64
    elif change == "header":
        text = text.replace("status", "status_us")
    elif change == "formula":
        text = text.replace("\n1,", "\n=1,", 1)
    elif change == "duration":
        info["seconds"] = 299
    elif change == "levels":
        info["stages"].reverse()
    elif change == "missing":
        text = text.replace(text.splitlines()[1] + "\n", "", 1)
    elif change == "empty":
        text = ""
    if change != "hash":
        info.pop("digest")
        info["digest"] = digest([info, text])
    with pytest.raises(ValueError):
        load.validate(info, text)


def test_smoke_is_private_and_not_publishable(tmp_path):
    target = tmp_path / "smoke"
    protected = tmp_path / "untouched.db"
    subprocess.run(
        [sys.executable, "scripts/measure_load.py", "--smoke", "--output", str(target)],
        env={**os.environ, "DATABASE_URL": f"sqlite:///{protected}", "RR_READ_TOKEN": "test"},
        timeout=60,
        check=True,
    )
    assert not protected.exists()
    assert sorted(p.name for p in target.iterdir()) == ["metadata.json", "samples.csv"]
    meta = json.loads((target / "metadata.json").read_text())
    assert all(s["verified"] > 0 for s in meta["stages"])
    text = (target / "samples.csv").read_text()
    checksum = meta.pop("digest")
    assert digest([meta, text]) == checksum
    with pytest.raises(ValueError):
        load.validate(dict(meta, digest=checksum), text)


def test_rate_limit_probe():
    output = subprocess.check_output([sys.executable, "scripts/check_load.py"], timeout=60)
    probe = json.loads(output)
    assert probe["statuses"] == {"202": 5, "429": 15}
    assert probe["verified"] == 5
