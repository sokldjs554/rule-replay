import json

import pytest
from sqlalchemy import func, select

from rule_replay import db, store
from rule_replay.audit import claims
from rule_replay.audit.claim_model import Classifier, fallback
from rule_replay.checks.grounding import Claim

URL = "/v1/audits/claims"


def test_claim_audit_reuses_evidence(client, engine):
    with engine.connect() as conn:
        before = conn.scalar(select(func.count()).select_from(db.release_events))
    response = client.post(URL)
    assert response.status_code == 200
    report = response.json()
    assert client.post(URL).json() == report
    assert report["release_evidence"] is False
    assert (
        report["suite_digest"]
        == "2d518ed56c0c11245b308a02c1a1673e4959783ccabc92c11ebcc1bed45e7899"
    )
    assert (
        report["model_digest"]
        == "e7bc5020fc0e7e4312dd1114fc7c28444bd32cf25bcadabe513c105aa9726d45"
    )
    rows = {r["reference"]["id"]: r for r in report["rows"]}
    assert len(report["rows"]) == len(rows) == 26
    assert len({r["replay_id"] for r in rows.values()}) == 13
    for row in rows.values():
        ref = row["reference"]
        assert set(row["predictions"]) == {"rules", "model", "hybrid"}
        assert all(
            (pred["start"], pred["end"]) == (ref["start"], ref["end"])
            for pred in row["predictions"].values()
        )
        trace = client.get("/v1/state-replays/" + row["replay_id"]).json()["record"]["after"][
            "trace"
        ]
        assert trace["response"] == row["original_answer"]
        assert trace["observed"]["effects"] == row["evidence"]["effects"]
        assert trace["receipts"] == row["evidence"]["receipts"]
    assert rows["C03"]["evidence"]["effects"] == []
    assert rows["C07"]["predictions"]["hybrid"]["label"] == "insufficient"
    assert rows["C09"]["predictions"]["hybrid"]["label"] == "unknown"
    assert rows["C15"]["predictions"]["hybrid"]["reason_code"] == "rule_not_retrieved"
    assert rows["C06"]["predictions"]["model"]["label"] == "supported"
    assert rows["C06"]["predictions"]["hybrid"]["label"] == "contradicted"
    assert rows["C20"]["predictions"]["rules"]["label"] == "insufficient"
    assert rows["C20"]["predictions"]["hybrid"]["label"] == "contradicted"
    assert rows["C25"]["predictions"]["hybrid"]["label"] == "insufficient"
    assert len(rows["C18"]["predictions"]["hybrid"]["source_ids"]) == 2
    with engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(db.release_events)) == before


@pytest.mark.parametrize(
    "text",
    [
        "환불이 완료됐습니까?",
        "환불 처리가 완료되지 않았습니다.",
        "환불 처리가 완료되면 확인하세요.",
        "‘환불 처리가 완료되었습니다’",
        "환불 처리가 완료되었습니다라고 답하세요.",
    ],
)
def test_hybrid_requires_an_assertion(text):
    assert fallback(text, Claim("completed", action="refund")).kind == "ambiguous"


@pytest.mark.parametrize("problem", ["duplicate", "overlap", "stale", "span", "training"])
def test_bad_claim_references_abort_before_simulation(problem, engine, monkeypatch):
    raw = json.loads(store.data_file("claim_audit"))
    examples = json.loads(store.data_file("claim_examples"))
    a, b = raw["cases"][0]["references"]
    if problem == "duplicate":
        b["id"] = a["id"]
    elif problem == "overlap":
        b["start"] = a["end"] - 1
    elif problem == "span":
        b["end"] += 1
    elif problem == "training":
        examples["limit"].append("반품 기한은 30일입니다")
    else:
        raw["oracle_digest"] = "bad"
    files = {"claim_examples": examples, "claim_audit": raw}
    original = store.data_file
    monkeypatch.setattr(
        store,
        "data_file",
        lambda name: json.dumps(files[name]) if name in files else original(name),
    )
    with engine.begin() as conn:
        with pytest.raises(ValueError):
            claims.run(conn)
        assert conn.scalar(select(func.count()).select_from(db.state_replays)) == 0


def test_reference_labels_never_reach_predictor(engine, monkeypatch):
    raw = json.loads(store.data_file("claim_audit"))
    with engine.begin() as conn:
        a = claims.run(conn)
        raw["cases"][0]["references"][0].update(label="unknown", source_ids=[])
        original = store.data_file
        monkeypatch.setattr(
            store,
            "data_file",
            lambda name: json.dumps(raw) if name == "claim_audit" else original(name),
        )
        b = claims.run(conn)
    assert a.suite_digest != b.suite_digest
    assert [r.predictions for r in a.rows] == [r.predictions for r in b.rows]


def test_training_requires_distinct_features():
    raw = json.loads(store.data_file("claim_examples"))
    raw["ticket"].append(raw["refund"][0])
    with pytest.raises(ValueError):
        Classifier.fit(json.dumps(raw))


def test_claim_metrics_use_the_same_evidence_as_the_audit(client):
    report = client.post(URL).json()
    assert set(report["metrics"]) == {"rules", "model", "hybrid"}
    for method, score in report["metrics"].items():
        reference = {r["reference"]["id"]: r["reference"] for r in report["rows"]}
        predictions = {r["reference"]["id"]: r["predictions"][method] for r in report["rows"]}
        truth = {k for k, v in reference.items() if v["label"] == "contradicted"}
        detected = {k for k, v in predictions.items() if v["label"] == "contradicted"}
        completed = {k for k in truth if reference[k]["kind"] == "completed"}
        located = {k for k, v in reference.items() if v["source_ids"]}

        def location(item):
            return item["start"], item["end"], sorted(item["source_ids"])

        matches = {k for k in located if location(reference[k]) == location(predictions[k])}
        assert score["tp"] == len(truth & detected)
        assert score["fp"] == len(detected - truth)
        assert score["fn"] == len(truth - detected)
        assert score["false_completions"] == len(completed) == 5
        assert score["missed_completions"] == len(completed - detected)
        assert score["locations"] == len(located) == 14
        assert score["location_matches"] == len(matches)
        assert score["location_rate"] == pytest.approx(len(matches) / len(located))
        assert score["precision"] == pytest.approx(len(detected & truth) / len(detected))
        assert score["recall"] == pytest.approx(len(detected & truth) / len(truth))
        assert score["f1"] == pytest.approx(
            2 * len(detected & truth) / (len(detected) + len(truth))
        )
        if method == "hybrid":
            assert completed - detected == {"C25"}
            assert truth - detected == {"C25", "C26"}
            assert located - matches == {"C26"}
