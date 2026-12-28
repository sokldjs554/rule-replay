"""Verify the public attribution evidence against separately captured writes."""

import re
from collections import Counter
from dataclasses import replace

import pytest

from rule_replay.experiments import handoff_attribution_report as report
from rule_replay.experiments import handoff_attribution_trial as trial

PATH = "/v1/experiments/return-handoff-attribution"


@pytest.fixture(scope="module")
def cases():
    return trial.scenarios()


@pytest.fixture(scope="module")
def rows(cases):
    return {row.condition: row for row in report.project(cases).controls}


def test_read_only_and_anonymous(client, cases):
    response = client.get(PATH)
    assert response.status_code == 200
    assert response.json() == report.project(cases).model_dump(mode="json")
    assert response.json()["release_evidence"] is False
    assert client.post(PATH).status_code == 405
    assert not re.search("[a-f0-9]{64}", response.text)
    for key in (
        "ticket",
        "operation",
        "binding",
        "reviewer",
        "bundle",
        "approval",
        "change",
        "receipt",
    ):
        assert f'"{key}":' not in response.text


def test_writer_matches_real_transaction_without_guessing(rows):
    assert Counter(r.attribution.writer for r in rows.values()) == {
        "self": 4,
        "peer": 3,
        "unknown": 7,
        "disputed": 4,
    }
    for r in rows.values():
        a = r.attribution
        if a.writer in ("self", "peer"):
            assert r.writes == int(a.writer == "self")
            assert a.reason == ("current" if r.stored.revision == 2 else "superseded")
            assert r.observed.has_receipt and r.observed.source == "primary"
    assert rows["commit"].observed == rows["peer"].observed
    assert rows["commit"].writes == 1 and rows["peer"].writes == 0
    assert rows["back_to_five"].stored.percent == rows["commit"].stored.percent == 5
    assert rows["back_to_five"].attribution.reason == "superseded"


def test_no_backfill_from_private_truth(rows):
    for name in ("missing", "locked", "timeout"):
        r = rows[name]
        assert r.observed is None and r.stored.percent == 5 and r.writes == 1
        assert r.attribution.writer == "unknown" and r.attribution.reason == name
    assert rows["legacy"].observed.has_receipt is False
    assert rows["legacy"].writes == 1 and rows["legacy"].attribution.writer == "unknown"
    fault = rows["inconsistent"]
    assert fault.observed.percent == 0 and fault.stored.percent == 5
    assert fault.attribution.writer == "disputed"


def test_verify_private_input_even_when_public_counts_unchanged(cases):
    first = cases[0]
    changed = replace(first, ticket=replace(first.ticket, operation="d" * 64))
    with pytest.raises(ValueError, match="최초 요청"):
        report.project((changed, *cases[1:]))
    with pytest.raises(ValueError, match="최초 요청"):
        report.project(cases[:-1])


@pytest.mark.parametrize("fault", ["OBSERVATIONS", "FINGERPRINT", "resolve_once"])
def test_withhold_invalid_report(client, cases, monkeypatch, fault):
    monkeypatch.setattr(trial, "scenarios", lambda: cases)
    monkeypatch.setattr(report, fault, (lambda *_: None) if fault == "resolve_once" else "invalid")
    response = client.get(PATH)
    assert response.status_code == 503
    assert response.json() == {"detail": "전환 저장 주체를 검증할 수 없습니다."}
