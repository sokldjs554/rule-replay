"""Verify safe handoff projection, enrollment, gate precedence and tamper handling."""

import re
from dataclasses import replace

import pytest

from rule_replay.experiments import disclosure_report as report
from rule_replay.experiments import disclosure_trial as trial
from rule_replay.experiments.disclosure import audit_disclosure, summarize_disclosures

PATH = "/v1/experiments/return-disclosure"


@pytest.fixture(scope="module")
def replay():
    return trial.replay()


@pytest.fixture(scope="module")
def published(replay):
    return report.project(replay)


def test_read_only_projection(client, published):
    response = client.get(PATH)
    assert response.status_code == 200
    assert response.json() == published.model_dump(mode="json")
    assert client.post(PATH).status_code == 405
    assert published.release_evidence is False
    assert not re.search("[a-f0-9]{64}", response.text)
    for field in (
        "fields",
        "event",
        "ticket",
        "incident",
        "binding",
        "evidence",
        "key",
        "retries",
        "intent",
    ):
        assert f'"{field}"' not in response.text


def test_observations_and_gate(published, replay):
    assert sum(r.base.summary.cases for r in published.runs) == 77
    assert sum(r.base.summary.observed for r in published.runs) == 231
    for run, batch, ledger in zip(published.runs, replay.batches, replay.ledger.runs, strict=True):
        assert run.base.summary == summarize_disclosures(batch.traces)
        (common,) = run.base.paths
        assert common.first == common.retry == common.stored == "clean"
        assert all(audit_disclosure(t) == common.audit for t in batch.traces)
        assert run.base.decision.status == "hold"
        assert set(run.base.decision.reasons) == set(ledger.base.decision.reasons) - {"privacy"}
    controls = published.controls
    assert controls.decision.status == "block"
    assert set(controls.decision.reasons) == set(published.runs[1].base.decision.reasons) | {
        "privacy"
    }
    assert controls.summary == summarize_disclosures(replay.controls) == trial.CONTROL_SUMMARY
    for path, trace in zip(controls.paths, replay.controls, strict=True):
        assert path.audit == audit_disclosure(trace) == trial.CONTROLS[path.name]
        assert path.audit.observed == sum(
            point != "absent" for point in (path.first, path.retry, path.stored)
        )


def test_handoff_does_not_imply_disclosure_free_retry(published):
    paths = {p.name: p for p in published.controls.paths}
    assert paths["key-retry"].first == paths["key-retry"].stored == "clean"
    assert paths["key-retry"].retry == "value"
    assert paths["missing-retry"].retry == "absent"
    assert paths["missing-field"].stored == "incomplete"
    assert paths["partial-leak"].retry == "absent"
    assert paths["partial-leak"].audit.privacy == "violation"
    assert paths["mixed"].audit.unsafe == 3
    assert paths["both"].audit.unsafe == 2
    assert paths["reordered"].audit == trial.CLEAN


def test_reject_equal_totals_with_relocated_or_changed_exposure(replay):
    t = replay.controls[3]
    first, retry, stored = t.frames
    moved = replace(
        t, frames=(replace(retry, point="first"), replace(first, point="retry"), stored)
    )
    altered = replace(
        retry,
        fields=tuple(
            (k, t.event.intent.binding if k == "evidence" else v) for k, v in retry.fields
        ),
    )
    for tampered in (moved, replace(t, frames=(first, altered, stored))):
        traces = (*replay.controls[:3], tampered, *replay.controls[4:])
        assert summarize_disclosures(traces) == trial.CONTROL_SUMMARY
        with pytest.raises(ValueError):
            report.project(replace(replay, controls=traces))


def test_reject_wrong_source_or_subset(replay):
    small, large = replay.batches
    for bad in (
        replace(replay, batches=(large, small)),
        replace(replay, batches=(replace(small, forbidden_write="unknown"), large)),
        replace(replay, controls=replay.controls[1:]),
        replace(
            replay, ledger=replay.ledger.model_copy(update={"runs": replay.ledger.runs[::-1]})
        ),
    ):
        with pytest.raises(ValueError):
            report.project(bad)


@pytest.mark.parametrize("source", ["FINGERPRINT", "INPUTS"])
def test_api_withholds_unverified_report(client, monkeypatch, replay, source):
    monkeypatch.setattr(trial, "replay", lambda: replay)
    monkeypatch.setattr(report, source, "invalid")
    response = client.get(PATH)
    assert response.status_code == 503
    assert response.json() == {"detail": "이관 정보 노출 검사 기록을 검증할 수 없습니다."}
