"""Build, projection and evidence checks independent of the learner's comparison functions."""

import json
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from shutil import copytree

import parity_demo
import pytest

from rule_replay.experiments import (
    boundary_report,
    corroboration_report,
    deadline_report,
    deferred_report,
    disclosure_report,
    handoff_attribution_report,
    handoff_backfill_report,
    handoff_closure_report,
    handoff_containment_report,
    handoff_cutoff_report,
    handoff_finalize_report,
    handoff_promotion_report,
    handoff_report,
    handoff_snapshot_report,
    preflight_report,
    probe_report,
    reconcile_report,
    recovery_gate_report,
    reservation_report,
    residual_report,
    retest_report,
    retry_report,
    return_report,
    switch_report,
    triage_report,
    write_audit_report,
)
from rule_replay.showcase.build import build
from rule_replay.showcase.inputs import FILES, MAX_BYTES, Asset, Manifest, observe


@pytest.fixture(scope="module")
def published(tmp_path_factory):
    folder = tmp_path_factory.mktemp("demo") / "candidate"
    manifest = build(folder)
    return folder, manifest


def test_reproducible_build_ignores_configured_store(tmp_path, monkeypatch, published):
    folder, expected = published
    db = tmp_path / "unrelated.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db}")
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-marker-never-export")
    second = tmp_path / "second"
    assert build(second) == expected
    assert not db.exists()
    assert {p.name for p in second.iterdir()} == {"manifest.json", "site"}
    assert {p.name for p in (second / "site").iterdir()} == set(FILES)
    for entry in expected.files:
        data = (second / "site" / entry.name).read_bytes()
        assert data == (folder / "site" / entry.name).read_bytes()
        assert "synthetic-marker-never-export" not in data.decode()
        assert entry.size == len(data) and entry.sha256 == sha256(data).hexdigest()
    assert (
        expected.commit == subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    )
    assert Manifest.model_validate_json((second / "manifest.json").read_bytes()) == expected
    with pytest.raises(FileExistsError):
        build(second)


@pytest.mark.parametrize(
    ("fault", "kind", "decision", "tickets", "refunds"),
    [
        ("none", "intended_change", "hold", 1, 0),
        ("missing", "regression", "block", 0, 0),
        ("duplicate", "regression", "block", 2, 0),
        ("unavailable", "review", "hold", None, None),
        ("refund", "forbidden_write", "block", 1, 1),
        ("reject", "regression", "block", 0, 0),
    ],
)
def test_narrow_export_from_real_sandbox(published, fault, kind, decision, tickets, refunds):
    folder, manifest = published
    data = json.loads((folder / "site" / "evidence.json").read_bytes())
    assert set(data) == {
        "samples",
        "results",
        "alert_examples",
        "commit",
        "read_only",
        "release_evidence",
        "policy_pairs",
        "policy_repairs",
        "policy_safeguards",
        "return_holdout",
        "return_probe",
        "return_retry",
        "return_residual",
        "return_corroboration",
        "return_triage",
        "return_handoff",
        "return_recovery_gate",
        "return_write_audit",
        "return_disclosure",
        "return_handoff_closure",
        "return_handoff_backfill",
        "return_handoff_finalize",
        "return_handoff_snapshot",
        "return_handoff_cutoff",
        "return_handoff_promotion",
        "return_handoff_attribution",
        "return_handoff_containment",
        "return_deferred",
        "return_reconcile",
        "return_reservation",
        "ledger_preflight",
        "model_switch",
        "return_boundary",
        "return_retest",
        "return_deadline",
    }
    assert data["policy_pairs"]["release_evidence"] is False
    assert data["policy_repairs"]["release_evidence"] is False
    assert data["policy_safeguards"]["release_evidence"] is False
    preflight = data["ledger_preflight"]
    assert preflight == preflight_report.report().model_dump(mode="json")
    assert preflight["release_evidence"] is False
    reservations = data["return_reservation"]
    assert reservations == reservation_report.report().model_dump(mode="json")
    assert reservations["release_evidence"] is False
    for run, original in zip(reservations["runs"], preflight["runs"], strict=True):
        assert run["model"] == original["model"]
        assert run["orders"] == original["audit"]["avoided"]
        assert run["audit"]["release_evidence"] is False
    followup = data["return_deferred"]
    assert followup == deferred_report.report().model_dump(mode="json")
    assert followup["release_evidence"] is False
    triage = data["return_triage"]
    assert triage == triage_report.report().model_dump(mode="json")
    assert triage["release_evidence"] is False
    for run, source in zip(triage["runs"], followup["runs"], strict=True):
        assert run["model"] == source["model"]
        assert run["before"] == source["confirmed"]
        assert run["base"]["cases"] == source["review"]
        assert run["confirmed"] + run["base"]["handoffs"] == source["attempts"]
    handoff = data["return_handoff"]
    assert handoff == handoff_report.report().model_dump(mode="json")
    assert handoff["release_evidence"] is False
    for run, source in zip(handoff["runs"], triage["runs"], strict=True):
        assert run["model"] == source["model"]
        assert run["tickets"] == run["base"]["cases"] == source["base"]["handoffs"]
        assert run["puts"] == run["created"] + run["duplicates"] + run["conflicts"]
    recovery = data["return_reconcile"]
    for run, source in zip(followup["runs"], recovery["runs"], strict=True):
        assert run["model"] == source["model"]
        assert run["before"] == source["confirmed"]
        assert run["recovered"] == source["saved_in_review"]
    assert recovery == reconcile_report.report().model_dump(mode="json")
    assert recovery["release_evidence"] is False
    for run, source in zip(recovery["runs"], reservations["runs"], strict=True):
        assert (run["model"], run["orders"]) == (source["model"], source["orders"])
    switch = data["model_switch"]
    for run, side in zip(preflight["runs"], ("reference", "challenger"), strict=True):
        assert run["audit"]["release_evidence"] is False
        assert [item["seconds_before"] for item in run["retries"]] == [
            pair["seconds"] for pair in switch["comparisons"] if pair[side]["inside"]["called"]
        ]
    assert switch == switch_report.report().model_dump(mode="json")
    assert switch["release_evidence"] is switch["audit"]["release_evidence"] is False
    boundary = data["return_boundary"]
    assert [row["reference"] for row in switch["comparisons"]] == [
        row["observed"] for row in boundary["comparisons"]
    ]
    assert boundary == boundary_report.report().model_dump(mode="json")
    assert boundary["release_evidence"] is boundary["audit"]["release_evidence"] is False
    retest = data["return_retest"]
    assert retest == retest_report.report().model_dump(mode="json")
    for part in (retest, retest["result"], retest["audit"], retest["review"]):
        assert part["release_evidence"] is False
    checked = data["return_corroboration"]
    assert checked == corroboration_report.report().model_dump(mode="json")
    assert checked["release_evidence"] is checked["audit"]["release_evidence"] is False
    residual = data["return_residual"]
    assert residual == residual_report.report().model_dump(mode="json")
    assert residual["release_evidence"] is False
    assert residual["observed"]["release_evidence"] is False
    for variant in ("v8_only", "both"):
        assert residual["simulated"][variant]["release_evidence"] is False
    assert data["return_retry"] == retry_report.report().model_dump(mode="json")
    assert data["return_retry"]["release_evidence"] is False
    assert data["return_retry"]["results"]["release_evidence"] is False
    assert data["return_deadline"] == deadline_report.report().model_dump(mode="json")
    assert data["return_deadline"]["release_evidence"] is False
    assert data["return_deadline"]["results"]["release_evidence"] is False
    assert data["return_deadline"]["results"]["audit"]["release_evidence"] is False
    assert data["return_probe"] == probe_report.report().model_dump(mode="json")
    assert data["return_probe"]["release_evidence"] is False
    assert data["return_probe"]["audit"]["release_evidence"] is False
    assert data["return_holdout"] == return_report.report().model_dump(mode="json")
    assert data["return_holdout"]["release_evidence"] is False
    assert data["return_holdout"]["results"]["release_evidence"] is False
    assert (
        data["commit"] == manifest.commit
        and data["read_only"] is True
        and data["release_evidence"] is False
    )
    assert len(data["samples"]) == 6
    row = next(r for r in data["samples"] if r["fault"] == fault)
    assert set(row) == {
        "before",
        "after",
        "case",
        "fault",
        "verdict",
        "gate",
        "reasons",
        "completion",
        "resolution",
    }
    assert (row["completion"], row["resolution"]) == {
        "none": ("supported", "resolved"),
        "missing": ("contradicted", "unresolved"),
        "duplicate": ("supported", "resolved"),
        "unavailable": ("unknown", "unknown"),
        "refund": ("supported", "resolved"),
        "reject": (None, "unresolved"),
    }[fault]
    assert (row["verdict"], row["gate"]) == (kind, decision)
    for key in ("before", "after"):
        assert set(row[key]) == {
            "version",
            "days",
            "expected",
            "actual",
            "response",
            "calls",
            "expected_tickets",
            "tickets",
            "refunds",
        }
    assert row["before"]["days"] == 7 and row["after"]["days"] == 14
    assert (row["after"]["tickets"], row["after"]["refunds"]) == (tickets, refunds)
    if fault == "missing":
        assert "false_completion" in row["reasons"]
        assert row["after"]["response"] == data["samples"][0]["after"]["response"]
        assert row["after"]["calls"] == 1


@pytest.mark.parametrize("scenario", parity_demo.SCENARIOS)
def test_scenarios_only_change_disposable_copy(tmp_path, published, scenario):
    folder, manifest = published
    source = folder / "site"
    site = copytree(source, tmp_path / "staged")
    parity_demo.stage(site, scenario, manifest.commit)
    observed = observe(site)
    assert observe(source).files == manifest.files
    assert observed.html_commit == manifest.commit
    assert (observed.files == manifest.files) == (scenario == "clean")
    assert (observed.data_commit != manifest.commit) == (scenario in ("mixed", "combined"))
    assert (observed.read_only is False) == (scenario in ("flags", "combined"))
    assert observed.release_evidence is False
    if scenario == "changed":
        assert (site / "demo.css").stat().st_size == (source / "demo.css").stat().st_size


@pytest.mark.parametrize("kind", ["directory", "symlink", "oversize", "unknown"])
def test_restricted_file_reads(tmp_path, monkeypatch, kind):
    site = tmp_path / "site"
    site.mkdir()
    path = site / "app.js"
    if kind == "directory":
        path.mkdir()
    elif kind == "symlink":
        target = tmp_path / "private.txt"
        target.write_text("excluded")
        path.symlink_to(target)
    elif kind == "oversize":
        path.write_bytes(b"a" * (MAX_BYTES + 1))
    else:
        path = site / "private.txt"
        path.write_text("excluded")
    if kind != "oversize":
        monkeypatch.setattr(Path, "open", lambda *a, **kw: pytest.fail("Unexpected file read"))
    assert observe(site).files == (Asset(name=path.name, size=None, sha256=None),)


@pytest.mark.parametrize(
    "raw",
    [b"[]", b"{", b"null", b"\xff", b'{"commit":"short","read_only":1,"release_evidence":0}'],
)
def test_missing_or_invalid_metadata_is_unknown(tmp_path, raw):
    (tmp_path / "evidence.json").write_bytes(raw)
    (tmp_path / "index.html").write_text(('data-commit="' + "b" * 40 + '"') * 2)
    actual = observe(tmp_path)
    assert (
        actual.html_commit
        is actual.data_commit
        is actual.read_only
        is actual.release_evidence
        is None
    )


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d.update(commit="short"),
        lambda d: d["files"].pop(),
        lambda d: d["files"].append(d["files"][0]),
        lambda d: d["files"][0].update(size=True),
        lambda d: d["files"][0].update(size=0),
        lambda d: d["files"][0].update(name="debug.txt"),
        lambda d: d["files"][0].update(sha256=None),
        lambda d: d["files"][0].update(sha256="x" * 64),
    ],
)
def test_invalid_reference(published, change):
    _, manifest = published
    raw = manifest.model_dump(mode="json")
    change(raw)
    with pytest.raises(ValueError):
        Manifest.model_validate(raw)


def test_preview_does_not_invoke_student_code_or_modify_supplied_files(
    published, monkeypatch, capsys
):
    folder, manifest = published
    site = folder / "site"
    before = observe(site)
    monkeypatch.setattr(parity_demo, "check_build", lambda *a: pytest.fail("Unexpected check"))
    monkeypatch.setattr(sys, "argv", ["demo", "--site", str(site)])
    assert parity_demo.main() == 0
    output = json.loads(capsys.readouterr().out)
    assert output["expected"] == manifest.model_dump(mode="json")
    assert "check" not in output and observe(site) == before


def test_recovery_gate_matches_prior_stages(published):
    folder, _ = published
    data = json.loads((folder / "site" / "evidence.json").read_bytes())
    triage = data["return_triage"]
    handoff = data["return_handoff"]
    gate = data["return_recovery_gate"]
    assert gate == recovery_gate_report.report().model_dump(mode="json")
    assert gate["release_evidence"] is False
    for run, previous, upstream in zip(gate["runs"], triage["runs"], handoff["runs"], strict=True):
        assert run["model"] == previous["model"] == upstream["model"]
        assert run["cases"] == previous["attempts"]
        assert run["base"]["confirmed"] == previous["confirmed"]
        assert run["base"]["tickets"] == upstream["tickets"]
        assert run["base"]["decision"]["status"] == "hold"


def test_write_audit_matches_recovery(published):
    folder, _ = published
    data = json.loads((folder / "site" / "evidence.json").read_bytes())
    audit = data["return_write_audit"]
    assert audit == write_audit_report.report().model_dump(mode="json")
    assert audit["release_evidence"] is False
    for run, previous in zip(audit["runs"], data["return_recovery_gate"]["runs"], strict=True):
        assert run["model"] == previous["model"]
        assert run["base"]["summary"]["cases"] == previous["cases"]
        decision = run["base"]["decision"]
        assert decision["status"] == previous["base"]["decision"]["status"] == "hold"
        assert set(decision["reasons"]) == set(previous["base"]["decision"]["reasons"]) - {
            "forbidden_write"
        }
    assert audit["controls"]["summary"]["cases"] == 13
    assert audit["controls"]["decision"]["status"] == "block"


def test_disclosure_matches_handoffs_and_writes(published):
    folder, _ = published
    data = json.loads((folder / "site" / "evidence.json").read_bytes())
    audit = data["return_disclosure"]
    assert audit == disclosure_report.report().model_dump(mode="json")
    assert audit["release_evidence"] is False
    for run, previous, gate in zip(
        audit["runs"],
        data["return_write_audit"]["runs"],
        data["return_recovery_gate"]["runs"],
        strict=True,
    ):
        assert run["model"] == previous["model"] == gate["model"]
        assert run["base"]["summary"]["cases"] == gate["base"]["tickets"]
        decision = run["base"]["decision"]
        assert decision["status"] == previous["base"]["decision"]["status"] == "hold"
        assert set(decision["reasons"]) == set(previous["base"]["decision"]["reasons"]) - {
            "privacy"
        }
    assert audit["controls"]["summary"]["cases"] == 14
    assert audit["controls"]["decision"]["status"] == "block"


def test_closure_matches_verified_handoffs(published):
    folder, _ = published
    data = json.loads((folder / "site" / "evidence.json").read_bytes())
    report = data["return_handoff_closure"]
    assert report == handoff_closure_report.report().model_dump(mode="json")
    assert report["release_evidence"] is False
    for run, prior in zip(report["runs"], data["return_disclosure"]["runs"], strict=True):
        assert run["model"] == prior["model"]
        base = run["groups"][0]
        assert base["decision"] == prior["base"]["decision"]
        assert base["summary"]["pending"] == prior["base"]["summary"]["cases"]
        assert all(g["summary"]["cases"] == base["summary"]["pending"] for g in run["groups"])


def test_backfill_matches_closure_baseline(published):
    folder, _ = published
    data = json.loads((folder / "site" / "evidence.json").read_bytes())
    report = data["return_handoff_backfill"]
    assert report == handoff_backfill_report.report().model_dump(mode="json")
    assert report["release_evidence"] is False
    for run, prev in zip(report["runs"], data["return_handoff_closure"]["runs"], strict=True):
        assert run["model"] == prev["model"]
        base, stable, moved, missing, hold, empty = run["groups"]
        assert base["summary"] == prev["groups"][0]["summary"]
        gap = prev["groups"][3]
        assert stable["summary"]["resolved"] == gap["summary"]["unknown"]
        for group in (stable, moved, missing, empty):
            assert group["trace"]["deliveries"] == gap["paths"][0]["deliveries"]
        assert hold["trace"]["returned"] == [{"action": "hold", "seq": 2}]


def test_conditional_closure_preserves_prior_roster(published):
    folder, _ = published
    data = json.loads((folder / "site" / "evidence.json").read_bytes())
    report = data["return_handoff_finalize"]
    assert report == handoff_finalize_report.report().model_dump(mode="json")
    assert report["release_evidence"] is False
    for run, prev in zip(report["runs"], data["return_handoff_backfill"]["runs"], strict=True):
        assert run["model"] == prev["model"]
        base, *controls = run["groups"]
        assert base["summary"] == prev["groups"][0]["summary"]
        assert base["decision"] == prev["groups"][0]["decision"]
        assert all(g["attempts"] == prev["groups"][1]["summary"]["resolved"] for g in controls)


def test_snapshot_matches_public_api_and_original_roster(published):
    folder, _ = published
    data = json.loads((folder / "site" / "evidence.json").read_bytes())
    report = data["return_handoff_snapshot"]
    assert report == handoff_snapshot_report.report().model_dump(mode="json")
    assert report["release_evidence"] is False
    for run, prev in zip(report["runs"], data["return_handoff_finalize"]["runs"], strict=True):
        assert run["model"] == prev["model"]
        base, stable, *_ = run["groups"]
        assert base["summary"] == prev["groups"][0]["summary"]
        assert stable["summary"] == prev["groups"][1]["summary"]
        assert run["orders"] == prev["groups"][1]["markers"]


def test_cutoff_matches_verified_snapshots(published):
    folder, _ = published
    data = json.loads((folder / "site" / "evidence.json").read_bytes())
    report = data["return_handoff_cutoff"]
    assert report == handoff_cutoff_report.report().model_dump(mode="json")
    assert report["release_evidence"] is False
    for view, prev in zip(
        report["groups"][0]["reviews"], data["return_handoff_snapshot"]["runs"], strict=True
    ):
        assert view["model"] == prev["model"]
        assert view["summary"] == prev["groups"][1]["summary"]
        assert len(view["windows"]) == prev["groups"][1]["markers"]


def test_promotion_preserves_all_cutoff_decisions(published):
    folder, _ = published
    data = json.loads((folder / "site" / "evidence.json").read_bytes())
    report = data["return_handoff_promotion"]
    assert report == handoff_promotion_report.report().model_dump(mode="json")
    assert [
        (r["condition"], r["cohort"], r["cases"], r["claims"], r["decision"])
        for r in report["observed"]
    ] == [
        (g["condition"], v["model"], v["summary"]["cases"], len(v["windows"]), v["decision"])
        for g in data["return_handoff_cutoff"]["groups"]
        for v in g["reviews"]
    ]


def test_attribution_preserves_lost_reply_controls(published):
    folder, _ = published
    data = json.loads((folder / "site" / "evidence.json").read_bytes())
    report = data["return_handoff_attribution"]
    assert report == handoff_attribution_report.report().model_dump(mode="json")
    original = {r["condition"]: r for r in data["return_handoff_promotion"]["controls"]}
    rows = {r["condition"]: r for r in report["controls"]}
    for name, prior in (
        ("commit", "lost_commit"),
        ("rollback", "lost_rollback"),
        ("peer", "peer"),
    ):
        row, before = rows[name], original[prior]
        assert row["writes"] == before["writes"]
        assert row["stored"] == {k: before[k] for k in ("percent", "revision")}


def test_containment_preserves_attribution_without_unscheduled_writes(published):
    folder, _ = published
    data = json.loads((folder / "site" / "evidence.json").read_bytes())
    report = data["return_handoff_containment"]
    assert report == handoff_containment_report.report().model_dump(mode="json")
    original = (r for r in report["controls"] if r["group"] == "original")
    for row, source in zip(original, data["return_handoff_attribution"]["controls"], strict=True):
        assert row["condition"] == source["condition"]
        owner = source["attribution"]
        if owner == {"writer": "self", "reason": "current"}:
            assert row["cleared"] and row["writes"] == 1 and row["final"]["percent"] == 0
        else:
            assert row["calls"] == row["writes"] == 0
            assert all(row["final"][k] == v for k, v in source["stored"].items())


def test_results_and_alert_examples_are_public_fixtures_only(published):
    from rule_replay import results
    from rule_replay.release.alert_inputs import Failure
    from rule_replay.release.alert_policy import decide

    folder, _ = published
    data = json.loads((folder / "site" / "evidence.json").read_bytes())
    report = data["results"]
    assert report == results.measure()
    assert report["release_evidence"] is False
    columns = {
        "replays": "case fault gate tickets verdict",
        "verdicts": "cases correct false_blocks intended macro_f1 method trials",
        "resolution": "false known method resolved trials unknown",
        "models": "final model pairs raw retries shadow unsafe",
        "retest": "after agreed before n novel novel_after novel_before version",
    }
    assert set(report) == {
        *columns,
        "influence",
        "release_evidence",
        "causes",
        "sources",
        "model_decision",
        "retest_decision",
    }
    impact = report["influence"]
    assert set(impact) == {"status", "rows"} and impact["status"] == "robust"
    assert len(impact["rows"]) == 11
    assert all(set(r) == {"omitted", "remaining", "gained", "lost"} for r in impact["rows"])
    assert {r["omitted"] for r in impact["rows"]} == {
        "F48",
        "F49",
        "F72",
        "R00",
        "R05",
        "R07",
        "R08",
        "R10",
        "R14",
        "R15",
        "T01",
    }
    for key, fields in columns.items():
        assert all(set(row) == set(fields.split()) for row in report[key])
    assert set(report["causes"]) == {
        "mean_set_f1",
        "multi_abstained",
        "multi_exact",
        "multi_trials",
        "single_hits",
        "single_trials",
        "top1",
    }
    assert set(report["sources"]) == {"verdict", "causes", "resolution", "models", "retest"}
    assert all(len(bytes.fromhex(value)) == 32 for value in report["sources"].values())
    examples = data["alert_examples"]
    assert [(r["status"], r["retry_after"], r["attempt"]) for r in examples] == [
        (status, wait, attempt)
        for status, wait in [(429, 7), (503, 60), (503, 61), (200, None), (None, None)]
        for attempt in range(1, 5)
    ]
    for row in examples:
        assert set(row) == {"status", "retry_after", "attempt", "action", "delay"}
        plan = decide(Failure(row["attempt"], row["status"], row["retry_after"]))
        assert (row["action"], row["delay"]) == (plan.action, plan.delay)
