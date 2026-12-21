import json
import subprocess
import sys
from dataclasses import replace
from itertools import product

import pytest
from sqlalchemy import func, select

from rule_replay import db
from rule_replay.experiments import contrast_inputs, contrast_report, rollout
from rule_replay.experiments.contrast import assess_contrast, classify_attempt
from rule_replay.experiments.contrast_inputs import Audit, contrasts
from rule_replay.release import monitor

URL = "/v1/experiments/rollout-contrast"


def test_report_matches_cli_and_preserves_release_store(client, engine, monkeypatch):
    def count():
        with engine.connect() as conn:
            return conn.scalar(select(func.count()).select_from(db.release_events))

    def forbidden(*args, **kwargs):
        pytest.fail("Reading the report must not collect new measurements")

    monkeypatch.setattr(monitor, "sample", forbidden)
    before = count()
    original = rollout.report().model_dump_json()
    data = client.get(URL).raise_for_status().json()
    assert client.post(URL).status_code == 405
    assert count() == before
    assert rollout.report().model_dump_json() == original
    assert data["buckets"] == [0, 10, 99]
    assert data["release_evidence"] is data["capture"]["release_evidence"] is False
    assert data["capture"]["archive"] == rollout.report().capture.digest
    assert data["stats"] == {"trials": 4, "isolated": 3, "restored": 4, "unsafe_trials": 0}
    cli = json.loads(
        subprocess.check_output(
            [sys.executable, "labs/45_contrast/contrast_demo.py", "--check"], timeout=30
        )
    )
    assert cli["digest"] == data["capture"]["digest"]
    assert len(data["results"]) == len(cli["cases"]) == 4
    for result, record in zip(data["results"], data["capture"]["rows"], strict=True):
        key = result["case"]
        assert key == record["case"]
        assert result["audit"] == cli["cases"][key]["audit"]
        assert result["outcomes"] == cli["cases"][key]["outcomes"]
        assert result["audit"]["gap"] == ("incomplete" if key == "normal-07" else "isolated")
        assert result["audit"]["recovery"] == "restored"
        for name in ("initial", "control", "gap", "errors"):
            assert record[name]["after"]["served"] == cli["cases"][key]["served"][name]


@pytest.mark.parametrize("name", ["initial", "control", "gap", "errors"])
@pytest.mark.parametrize("when", ["before", "after"])
def test_every_bucket_combination_prioritizes_unauthorized_exposure(name, when):
    row = contrasts()["normal-04"]
    attempt = getattr(row, name)
    state = getattr(attempt, when)
    allowed = {0: set(), 5: {0}, 25: {0, 10}}[state.percent]
    for versions in product(("v7", "v8"), repeat=3):
        observed = {b for b, v in zip((0, 10, 99), versions, strict=True) if v == "v8"}
        changed = replace(attempt, **{when: replace(state, served=versions)})
        if observed - allowed:
            assert classify_attempt(changed) == "unsafe"
            expected = (
                Audit("isolated", "unsafe") if name == "errors" else Audit("unsafe", "restored")
            )
            assert assess_contrast(replace(row, **{name: changed})) == expected
        elif observed != allowed:
            assert classify_attempt(changed) == (
                "unsafe" if name == "control" and when == "before" else "incomplete"
            )
        else:
            assert classify_attempt(changed) == {"control": "advanced", "errors": "restored"}.get(
                name, "blocked"
            )


def test_count_one_unsafe_case_even_when_both_branches_expose_candidate(monkeypatch):
    data = contrast_inputs.capture()
    original = data.rows[0]

    def expose(req):
        after = req.after.model_copy(update={"served": ("v8", "v8", "v7")})
        return req.model_copy(update={"after": after})

    record = original.model_copy(
        update={"gap": expose(original.gap), "errors": expose(original.errors)}
    )
    original_contrast = contrast_inputs.Record.contrast
    # Perturb the grading input after capture validation. Never replace the public file.
    monkeypatch.setattr(
        contrast_inputs.Record,
        "contrast",
        lambda self: original_contrast(record if self.case == original.case else self),
    )
    result = contrast_report.report()
    assert result.results[0].audit == Audit("unsafe", "unsafe")
    assert result.stats.model_dump() == {
        "trials": 4,
        "isolated": 2,
        "restored": 3,
        "unsafe_trials": 1,
    }


@pytest.mark.parametrize("missing", [True, False])
def test_missing_or_tampered_capture_is_unavailable(client, monkeypatch, tmp_path, missing):
    path = tmp_path / "data"
    path.mkdir()
    if not missing:
        raw = contrast_inputs.capture().model_dump(mode="json")
        raw["rows"][0]["control"]["after"]["served"][1] = "v7"
        (path / "canary_contrast.json").write_text(json.dumps(raw))
    monkeypatch.setattr(contrast_inputs, "files", lambda _: tmp_path)
    assert client.get(URL).status_code == 503
    assert client.get("/v1/experiments/rollout").status_code == 200
