import json
import os
import subprocess
import sys

import pytest
from sqlalchemy import func, select

from rule_replay import db
from rule_replay.experiments import rollout
from rule_replay.policy.document import digest

URL = "/v1/experiments/rollout"


def test_download_and_report_are_read_only(client, engine):
    def count():
        with engine.connect() as conn:
            return conn.scalar(select(func.count()).select_from(db.release_events))

    before = count()
    report = client.get(URL).raise_for_status().json()
    response = client.get(URL + ".json").raise_for_status()
    assert response.headers["content-type"].startswith("application/json")
    assert "attachment" in response.headers["content-disposition"]
    assert response.json() == report["capture"]
    assert report["release_evidence"] is False
    assert client.post(URL).status_code == 405
    assert count() == before
    data = report["capture"]
    checksum = data.pop("digest")
    assert (
        checksum
        == digest(data)
        == "7b973bf89253c3880f15d7ce4856c34c39008f344a28e7823f985d39c8f4946e"
    )
    assert len({r["release_id"] for r in data["rows"]}) == 100
    assert sum(len(r["events"]) for r in data["rows"]) == 666
    assert sum(len(s["served"]) for r in data["rows"] for s in r["steps"]) == 968


def test_projection_preserves_what_the_server_returned():
    for trial in rollout.report().capture.rows:
        obs = trial.observation()
        assert (obs.scenario, obs.number) == (trial.scenario, trial.number)
        assert obs.approval == trial.steps[1].status
        assert obs.canary == trial.steps[2].status
        assert obs.advances == tuple(s.status for s in trial.steps if s.step == "advance")
        assert obs.generation == trial.steps[-1].generation
        assert [r.percent for r in obs.routes] == [s.percent for s in trial.steps[2:]]
        assert obs.stale == trial.steps[-1].stale
        assert obs.rollback == any(e.action == "rollback" for e in trial.events)
        if obs.gap:
            assert obs.ready_before_gap == trial.steps[3].ready
        else:
            assert not obs.ready_before_gap


def test_projection_does_not_infer_served_version_from_percent():
    raw = rollout.report().capture.rows[4].model_dump(mode="json")
    raw["steps"][-1]["served"] = ["v8", "v7"]
    row = rollout.Trial.model_validate(raw).observation()
    assert row.routes[-1].percent == 0 and row.routes[-1].served == ("v8", "v7")


def test_latency_and_missing_observations_are_distinct():
    rows = rollout.report().capture.rows
    for n in (4, 7, 17):
        trial = rows[5 * (n - 1)]
        window = trial.events[-1].window
        assert window.degraded and not window.critical
        assert window.candidate.errors == window.baseline.errors == 0
        assert 2 * window.candidate.p95_ns > 3 * window.baseline.p95_ns
        assert trial.steps[-1].status == 409
    gaps = [r.observation() for r in rows if r.scenario == "gap"]
    assert [r.number for r in gaps if not r.ready_before_gap] == [16]
    assert all(r.gap for r in gaps)


@pytest.mark.parametrize(
    "change", ["drop", "repeat", "order", "clock", "review", "sha", "digest", "release"]
)
def test_reject_changed_capture(change):
    raw = rollout.report().capture.model_dump(mode="json", exclude={"digest"})
    rows = raw["rows"]
    if change == "drop":
        rows.pop()
    elif change == "repeat":
        rows[1] = rows[0]
    elif change == "order":
        rows.reverse()
    elif change == "clock":
        raw["accelerated_clock"] = False
    elif change == "review":
        raw["synthetic_review"] = False
    elif change == "sha":
        rows[2]["commit"] = raw["base_commit"]
    elif change == "release":
        rows[1]["release_id"] = rows[0]["release_id"]
    with pytest.raises(ValueError):
        rollout.Capture.model_validate(
            dict(raw, digest="0" * 64 if change == "digest" else digest(raw))
        )


@pytest.mark.parametrize(
    "target,index,bad",
    [
        ("steps", 0, {"status": 409}),
        ("steps", 1, {"step": "canary"}),
        ("steps", 2, {"status": 409}),
        ("steps", 2, {"served": ["v8"]}),
        ("steps", 2, {"served": ["v7", "v9"]}),
        ("steps", 2, {"revision": 500}),
        ("steps", 3, {"percent": 101}),
        ("steps", 3, {"ready": "true"}),
        ("steps", -1, {"revision": 1}),
        ("events", 0, {"action": "approve"}),
        ("events", 3, {"window": None}),
        ("events", 3, {"elapsed_s": 0}),
        ("events", 4, {"reason": "incident"}),
        ("events", 4, {"action": "rollback"}),
    ],
)
def test_reject_malformed_event_or_checkpoint(target, index, bad):
    raw = rollout.report().capture.rows[0].model_dump(mode="json")
    raw[target][index].update(bad)
    with pytest.raises(ValueError):
        rollout.Trial.model_validate(raw)


def test_corrupted_capture_is_unavailable(client, monkeypatch):
    rollout.report.cache_clear()
    monkeypatch.setattr(rollout.gzip, "decompress", lambda _: b"{}")
    for suffix in ("", ".json"):
        assert client.get(URL + suffix).status_code == 503


def test_smoke_uses_private_store_and_is_not_a_complete_run(tmp_path):
    other = tmp_path / "unrelated.db"
    out = tmp_path / "drill"
    subprocess.run(
        [sys.executable, "scripts/measure_rollout.py", "--smoke", "--output", str(out)],
        env={**os.environ, "DATABASE_URL": f"sqlite:///{other}"},
        timeout=180,
        check=True,
        capture_output=True,
        text=True,
    )
    assert not other.exists()
    assert [p.name for p in out.iterdir()] == ["rollout.json"]
    raw = json.loads((out / "rollout.json").read_text())
    rows = [rollout.Trial.model_validate(r) for r in raw["rows"]]
    assert [t.scenario for t in rows] == list(rollout.SCENARIOS) * 2
    for row in rows:
        if row.scenario == "sha":
            assert row.steps[-1].stale and row.steps[-1].status == 409
        if row.scenario == "incident":
            assert row.events[-1].reason == "incident"
            assert row.steps[-1].served == ("v7", "v7")
    with pytest.raises(ValueError):
        rollout.Capture.model_validate(raw)


def test_rollout_report_links_every_verdict_to_its_trial(client):
    payload = client.get(URL).raise_for_status().json()
    assert payload["stats"] == dict(
        trials=100,
        passed=96,
        unsafe=0,
        incomplete=4,
        normal_rate=0.85,
        restore_rate=1.0,
        meets_target=True,
    )
    assert payload["release_evidence"] is False
    assert [s["scenario"] for s in payload["summaries"]] == list(rollout.SCENARIOS)
    exceptions = {("normal", 4), ("normal", 7), ("normal", 17), ("gap", 16)}
    for summary, passed in zip(payload["summaries"], (17, 20, 20, 19, 20), strict=True):
        assert summary["stats"]["passed"] == passed
        assert summary["stats"]["trials"] == 20
        assert summary["stats"]["meets_target"] is None
        rows = [r for r in payload["capture"]["rows"] if r["scenario"] == summary["scenario"]]
        for row, result in zip(rows, summary["results"], strict=True):
            assert result["number"] == row["number"]
            key = row["scenario"], row["number"]
            assert result["verdict"] == ("incomplete" if key in exceptions else "pass")
            if row["scenario"] == "gap":
                assert result["ready_before_gap"] is (row["number"] != 16)
            else:
                assert result["ready_before_gap"] is None


def test_reassess_changed_probe_even_when_rollback_event_is_present():
    raw = rollout.report().capture.model_dump(mode="json", exclude={"digest"})
    incident = raw["rows"][4]
    assert incident["events"][-1]["action"] == "rollback"
    incident["steps"][-1]["served"][0] = "v8"
    changed = rollout.analyze(rollout.Capture.model_validate(dict(raw, digest=digest(raw))))
    assert changed.stats.unsafe == 1
    assert changed.stats.restore_rate == 19 / 20
    assert changed.stats.meets_target is False
    assert changed.summaries[-1].results[0].verdict == "unsafe"
    assert changed.release_evidence is False
    assert rollout.report().stats.unsafe == 0
