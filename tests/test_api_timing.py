import csv
import io
import json
import os
import subprocess
import sys
from functools import lru_cache

import pytest

from rule_replay.experiments import api_timing
from rule_replay.policy.document import digest


@lru_cache
def source():
    bundle = api_timing.recorded()
    return bundle.info.model_dump(mode="json", by_alias=True), bundle.csv_text


def test_download_is_the_verified_source_and_all_buckets_reconcile(client):
    url = "/v1/experiments/api-timing"
    report = client.get(url).raise_for_status().json()
    download = client.get(url + ".csv").raise_for_status()
    assert "attachment" in download.headers["content-disposition"]
    assert download.headers["content-type"].startswith("text/csv")
    meta, text = source()
    assert report["info"] == meta
    assert meta["digest"] == "632aef4bf84ed509d6c8bd85d60d42577a6766294f94fb9cc03cde9b43e554b8"
    assert download.text == text
    assert report["release_evidence"] is False
    records = list(csv.DictReader(io.StringIO(text)))
    assert len(records) == 30_000
    assert len(report["series"]) == 9
    assert {(s["round_id"], s["metric"]) for s in report["series"]} == {
        (i, m) for i in range(1, 4) for m in ("submit_us", "status_us", "completion_us")
    }
    for series in report["series"]:
        key = series["metric"]
        samples = [r for r in records if int(r["round"]) == series["round_id"]]
        buckets = series["buckets"]
        assert [b["lower_us"] for b in buckets] == [
            0,
            5000,
            10000,
            20000,
            50000,
            100000,
            300000,
            800000,
        ]
        assert [b["upper_us"] for b in buckets] == [b["lower_us"] for b in buckets[1:]] + [None]
        assert sum(b["count"] for b in buckets) == 10_000
        for b in buckets:
            group = [
                r
                for r in samples
                if int(r[key]) >= b["lower_us"]
                and (b["upper_us"] is None or int(r[key]) < b["upper_us"])
            ]
            assert b["count"] == len(group)
            if not group:
                assert b["slowest"] is None
                continue
            slowest = max(group, key=lambda r: int(r[key]))
            assert b["slowest"] == {k: int(v) for k, v in slowest.items()}


@pytest.mark.parametrize(
    "change",
    [
        "hash",
        "warmup",
        "rounds",
        "count",
        "trace",
        "header",
        "gap",
        "duplicate",
        "negative",
        "decimal",
        "short",
        "extra",
        "formula",
        "overlap",
    ],
)
def test_invalid_bundle_is_rejected(change):
    info, text = source()
    meta = info.copy()
    lines = text.splitlines()
    if change == "hash":
        meta["digest"] = "0" * 64
    elif change == "warmup":
        meta["warmup_seconds"] = 59
    elif change == "rounds":
        meta["rounds"] = 2
    elif change == "count":
        meta["count"] = 9999
    elif change == "trace":
        meta["trace"] = "a" * 64
    elif change == "header":
        lines[0] = lines[0].replace("submit_us", "submit_ms")
    elif change == "gap":
        lines[1] = "1,3,5,5,11"
    elif change == "duplicate":
        lines[2] = lines[1]
    elif change == "negative":
        lines[1] = "1,1,-1,1,3"
    elif change == "decimal":
        lines[1] = "1,1,1.5,1,3"
    elif change == "short":
        lines.pop()
    elif change == "extra":
        lines.append("4,1,1,1,2")
    elif change == "formula":
        lines[1] = "1,1,=1,1,2"
    elif change == "overlap":
        lines[1] = "1,1,5000,2000,6999"
    text = "\n".join(lines) + "\n"
    if change != "hash":
        meta.pop("digest")
        meta["digest"] = digest([meta, text])
    with pytest.raises(ValueError):
        api_timing.validate(meta, text)


def test_exact_edges_and_first_tie():
    values = [0, 4999, 5000, 5000, 300000, 800000]
    rows = tuple(api_timing.Sample(1, i, v, 0, v) for i, v in enumerate(values, 1))
    bins = api_timing.histogram(rows, "submit_us")
    assert [b.count for b in bins] == [2, 2, 0, 0, 0, 0, 1, 1]
    assert bins[1].slowest == rows[2]


def test_smoke_run_uses_a_private_database_and_cannot_replace_a_full_capture(tmp_path):
    target = tmp_path / "smoke"
    protected = tmp_path / "untouched.db"
    subprocess.run(
        [sys.executable, "scripts/measure_api.py", "--smoke", "--output", str(target)],
        env={
            **os.environ,
            "DATABASE_URL": f"sqlite:///{protected}",
            "RR_REGISTRY_RPM": "1",
            "RR_EVALUATE_TOKEN": "local-test",
        },
        check=True,
        timeout=60,
    )
    assert not protected.exists()
    assert sorted(p.name for p in target.iterdir()) == ["metadata.json", "samples.csv"]
    info = json.loads((target / "metadata.json").read_text())
    text = (target / "samples.csv").read_text()
    assert info["warmup_cycles"] == [0]
    assert len(text.splitlines()) == 4
    with pytest.raises(ValueError):
        api_timing.validate(info, text)
    checksum = info.pop("digest")
    assert digest([info, text]) == checksum


def test_measured_percentiles_match_empirical_ranks_and_real_samples(client):
    report = client.get("/v1/experiments/api-timing").raise_for_status().json()
    assert report["submit_targets_us"] == {"p95": 300_000, "p99": 800_000}
    assert report["release_evidence"] is False
    assert [s["round_id"] for s in report["round_stats"]] == [1, 2, 3]
    rows = [{k: int(v) for k, v in r.items()} for r in csv.DictReader(io.StringIO(source()[1]))]
    for series in report["series"]:
        metric = series["metric"]
        run = series["round_id"]
        data = [r for r in rows if r["round"] == run]
        summary = report["round_stats"][run - 1]
        assert summary["meets_target"] is True
        for p in (50, 95, 99):
            key = f"p{p}_us"
            value = summary[metric.removesuffix("_us")][key]
            less = sum(r[metric] < value for r in data)
            at_most = sum(r[metric] <= value for r in data)
            assert less * 100 < p * len(data) <= at_most * 100
            assert series["examples"][key] == next(r for r in data if r[metric] == value)


def test_report_does_not_pool_a_missed_target_with_other_rounds():
    info, text = source()
    lines = text.splitlines()
    # Only round 2 exceeds the p99 limit. The p95 limit still holds.
    for seq in range(1, 102):
        lines[10_000 + seq] = f"2,{seq},800001,1,800002"
    text = "\n".join(lines) + "\n"
    meta = info.copy()
    meta.pop("digest")
    meta["digest"] = digest([meta, text])
    report = api_timing.analyze(api_timing.validate(meta, text))
    assert [s.meets_target for s in report.round_stats] == [True, False, True]
    assert report.round_stats[1].submit.p95_us < 300_000
    assert report.round_stats[1].submit.p99_us == 800_001
    assert report.release_evidence is False
