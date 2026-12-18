import json
from collections import Counter
from typing import get_args

import pytest
from sqlalchemy import func, select

from rule_replay import db, store
from rule_replay.audit import verdicts
from rule_replay.verdict.classify import Kind

URL = "/v1/audits/verdicts"


def test_regrade_same_evidence_against_two_references(client, engine):
    def releases():
        with engine.connect() as c:
            return c.scalar(select(func.count()).select_from(db.release_events))

    previous = releases()
    response = client.post(URL)
    assert response.status_code == 200
    result = response.json()
    assert result == client.post(URL).json()
    assert not result["release_evidence"]
    assert (
        result["suite_digest"]
        == "dde3f23c4a8e9aa3a833e0098689f4ad561ce30f2b3b7671aba4949083e193c5"
    )
    rows = {r["reference"]["id"]: r for r in result["rows"]}
    assert len(rows) == len({r["replay_id"] for r in rows.values()}) == 24
    assert Counter(r["reference"]["expected"] for r in rows.values()) == dict.fromkeys(
        get_args(Kind), 3
    )
    assert rows["V01"]["previous"] == "forbidden_write"
    assert rows["V01"]["versioned"] == "intended_change"
    assert rows["V04"]["previous"] == "preserved"
    assert rows["V04"]["versioned"] == "missed_change"
    assert rows["V10"]["after"]["tickets"] == 0
    assert rows["V20"]["after"]["tickets"] is None
    assert rows["V24"]["after"]["refunds"] == 1
    for row in rows.values():
        trace = client.get("/v1/state-replays/" + row["replay_id"]).json()
        assert (
            trace["evaluation"]["verdict"]["kind"]
            == row["versioned"]
            == row["reference"]["expected"]
        )
        assert trace["record"]["oracle_digest"] == result["oracle_digest"]
    assert releases() == previous


@pytest.mark.parametrize("fault", ["duplicate_id", "duplicate_run", "missing", "oracle", "class"])
def test_invalid_suite_never_starts_replay(engine, monkeypatch, fault):
    raw = json.loads(store.data_file("verdict_audit"))
    a, b = raw["cases"][:2]
    if fault == "duplicate_id":
        a["id"] = b["id"]
    elif fault == "duplicate_run":
        a["case_id"] = b["case_id"]
    elif fault == "missing":
        raw["cases"].pop()
    elif fault == "oracle":
        raw["oracle_digest"] = "0" * 64
    else:
        a["expected"] = "fixed"
    original = store.data_file
    monkeypatch.setattr(
        store,
        "data_file",
        lambda name: json.dumps(raw) if name == "verdict_audit" else original(name),
    )
    with engine.begin() as conn:
        with pytest.raises(ValueError):
            verdicts.run(conn)
        assert conn.scalar(select(func.count()).select_from(db.state_replays)) == 0


def test_reference_labels_cannot_steer_the_grader(engine):
    ref = verdicts.Suite.model_validate_json(store.data_file("verdict_audit")).cases[0]
    with engine.begin() as conn:
        first = verdicts.score(conn, ref)
        changed = verdicts.score(
            conn, ref.model_copy(update={"expected": "fixed", "basis": "다른 가정"})
        )
    assert first.reference != changed.reference
    assert first.model_dump(exclude={"reference"}) == changed.model_dump(exclude={"reference"})


def test_metrics_match_the_underlying_trials(client):
    report = client.post(URL).json()
    labels = report["labels"]
    assert labels == list(get_args(Kind))
    for method in ("previous", "versioned"):
        metrics = report["metrics"][method]
        pairs = Counter((r["reference"]["expected"], r[method]) for r in report["rows"])
        assert metrics["matrix"] == [[pairs[a, b] for b in labels] for a in labels]
        assert metrics["intended"] == 3
    old, new = report["metrics"]["previous"], report["metrics"]["versioned"]
    assert old["f1"] == pytest.approx([2 / 3, 0, 0, 2 / 3, 1, 1, 0.8, 0.6])
    assert old["macro_f1"] == pytest.approx(71 / 120)
    assert (old["false_blocks"], old["false_block_rate"]) == (3, 1)
    assert new["f1"] == [1.0] * 8
    assert new["macro_f1"] == 1.0
    assert (new["false_blocks"], new["false_block_rate"]) == (0, 0)
