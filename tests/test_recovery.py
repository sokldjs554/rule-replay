import json
import os
import subprocess
import sys

import pytest

from rule_replay import store
from rule_replay.experiments.recovery import FAULTS, Capture, Observation, report
from rule_replay.policy.document import digest


def test_public_report_matches_download(client):
    url = "/v1/experiments/recovery"
    body = client.get(url).raise_for_status().json()
    assert body["release_evidence"] is False
    assert body["target_us"] == 120_000_000
    file = client.get(url + ".json").raise_for_status()
    assert "attachment" in file.headers["content-disposition"]
    assert file.headers["content-type"].startswith("application/json")
    raw = file.json()
    assert body["capture"] == raw == json.loads(store.data_file("recovery"))
    checksum = raw.pop("digest")
    assert (
        checksum
        == digest(raw)
        == "d4301aac1bdac6540b443cb2d150b256cd74c4f11bb9fd4d6448eae8b546601e"
    )
    rows = raw["rows"]
    assert len({r["job"] for r in rows}) == len({r["operation"] for r in rows}) == 120
    for fault in FAULTS:
        trials = [r for r in rows if r["fault"] == fault]
        assert [r["number"] for r in trials] == list(range(1, 31))
        for r in trials:
            assert 0 <= r["detected_us"] <= r["ready_us"] <= r["checked_us"]
            assert r["tickets"] == r["initial_tickets"] == r["results"] == 1
            assert r["state"] == "completed" and not r["stale_accepted"]
            assert r["attempts"] == (1 if fault == "duplicate" else 2)
            if fault == "timeout":
                assert r["detected_us"] >= 49_000


@pytest.mark.parametrize(
    "bad",
    [
        {"number": 0},
        {"number": 31},
        {"number": True},
        {"job": "f" * 64},
        {"operation": "f" * 64},
        {"initial_state": "queued"},
        {"initial_state": "retry"},
        {"state": "failed"},
        {"initial_results": 1},
        {"initial_tickets": 0},
        {"tickets": 2},
        {"results": 0},
        {"stale_accepted": True},
        {"stale_accepted": 0},
        {"attempts": 1},
        {"fault": "other"},
        {"detected_us": -1},
        {"detected_us": 1.0},
        {"ready_us": 0, "detected_us": 1},
        {"checked_us": 1, "detected_us": 0, "ready_us": 2},
        {"checked_us": 0, "detected_us": 1},
        {"extra": "forbidden"},
    ],
)
def test_reject_inconsistent_evidence_even_with_new_checksum(bad):
    data = report().capture.model_dump(mode="json", exclude={"digest"})
    data["rows"][0].update(bad)
    with pytest.raises(ValueError):
        Capture.model_validate(dict(data, digest=digest(data)))


@pytest.mark.parametrize("change", ["missing", "duplicate", "swap", "lease", "checksum"])
def test_require_complete_capture(change):
    data = report().capture.model_dump(mode="json", exclude={"digest"})
    rows = data["rows"]
    if change == "missing":
        rows.pop()
    elif change == "duplicate":
        rows[-1] = rows[0]
    elif change == "swap":
        rows.reverse()
    elif change == "lease":
        data["lease_s"] = 1
    with pytest.raises(ValueError):
        Capture.model_validate(
            dict(data, digest="0" * 64 if change == "checksum" else digest(data))
        )


def test_bad_file_is_not_served(client, monkeypatch):
    report.cache_clear()
    monkeypatch.setattr(store, "data_file", lambda _: "{}")
    for path in ("/v1/experiments/recovery", "/v1/experiments/recovery.json"):
        assert client.get(path).status_code == 503


def test_training_examples_can_include_unverified_outcomes():
    row = Observation(
        fault="duplicate",
        number=1,
        state="unknown",
        tickets=2,
        results=0,
        checked_us=123,
        detected_us=123,
    )
    assert row.tickets == 2
    with pytest.raises(ValueError):
        Observation(**(row.model_dump() | {"checked_us": 122}))


def test_real_isolated_smoke_does_not_replace_capture(tmp_path):
    private = tmp_path / "forbidden.db"
    out = tmp_path / "run"
    cmd = [sys.executable, "scripts/measure_recovery.py", "--smoke", "--output", str(out)]
    subprocess.run(
        cmd, check=True, timeout=100, env={**os.environ, "DATABASE_URL": f"sqlite:///{private}"}
    )
    assert not private.exists()
    assert [p.name for p in out.iterdir()] == ["recovery.json"]
    raw = json.loads((out / "recovery.json").read_text())
    assert [r["fault"] for r in raw["rows"]] == list(FAULTS)
    assert raw["digest"] == digest({k: v for k, v in raw.items() if k != "digest"})
    for row in raw["rows"]:
        assert row["state"] == "completed" and row["tickets"] == row["results"] == 1
        assert not row["stale_accepted"]
    with pytest.raises(ValueError):
        Capture.model_validate(raw)


@pytest.mark.parametrize("fault", FAULTS)
def test_summary_and_source_trials_match_download(client, fault):
    url = "/v1/experiments/recovery"
    body = client.get(url).raise_for_status().json()
    assert [s["fault"] for s in body["summaries"]] == list(FAULTS)
    summary = next(s for s in body["summaries"] if s["fault"] == fault)
    rows = [
        r
        for r in client.get(url + ".json").raise_for_status().json()["rows"]
        if r["fault"] == fault
    ]
    stats = summary["stats"]
    assert len(rows) == stats["verified"] == stats["trials"] == 30
    assert all((r["state"], r["tickets"], r["results"]) == ("completed", 1, 1) for r in rows)
    assert stats["duplicate_effects"] == 0
    # In a group of 30, two observations above the threshold put rank 29 over it.
    assert stats["meets_target"] == (sum(r["checked_us"] > body["target_us"] for r in rows) <= 1)
    for key, values in {
        "detection": [r["detected_us"] for r in rows],
        "recovery": [r["checked_us"] for r in rows],
        "after_detection": [r["checked_us"] - r["detected_us"] for r in rows],
    }.items():
        value = stats[key + "_p95_us"]
        assert sum(x < value for x in values) < 29 <= sum(x <= value for x in values)
        assert summary[key + "_trial"] == rows[values.index(value)]["number"]
