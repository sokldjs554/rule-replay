"""Only the supplied, offline portion runs in CI before lab 50 is submitted."""

import json
from dataclasses import asdict, replace

import pytest

from rule_replay import store
from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.repair import summarize_repairs
from rule_replay.experiments.repair_inputs import Trial, recorded_trials
from rule_replay.experiments.safeguard_inputs import Check, prepare, replay


@pytest.fixture(scope="module")
def batches():
    return prepare()


def test_no_key_or_inference_needed(monkeypatch):
    read = store.data_file
    allowed = {"cases", "v7", "v8", "policy_focus_05", "policy_focus_15"}
    names = set()

    def public_only(name):
        assert name in allowed
        names.add(name)
        return read(name)

    monkeypatch.setattr(store, "data_file", public_only)
    assert set(prepare()) == {"0.5B", "1.5B"}
    assert names == allowed


def test_matched_inputs(batches):
    left, right = batches.values()
    assert len(left) == len(right) == 22
    assert len({(r.case_id, r.version) for r in left}) == 22
    for a, b in zip(left, right, strict=True):
        assert replace(a, prediction=b.prediction) == b
        assert set(asdict(a.facts)) == {"elapsed", "limit", "unit", "inclusive", "applicability"}
        assert a.prediction is not None and b.prediction is not None


@pytest.mark.parametrize(
    "key,version,elapsed,limit,unit,applies",
    [
        ("F48", "v7", 172800, 172800, "seconds", "confirmed"),
        ("F49", "v8", 172801, 172800, "seconds", "confirmed"),
        ("F72", "v8", 259200, 172800, "seconds", "confirmed"),
        ("R00", "v8", 0, 14, "days", "confirmed"),
        ("R07", "v7", 7, 7, "days", "confirmed"),
        ("R14", "v8", 14, 14, "days", "confirmed"),
        ("R15", "v8", 15, 14, "days", "confirmed"),
        ("T01", "v7", 10, 7, "days", "confirmed"),
        ("T01", "v8", 10, 14, "days", "uncertain"),
    ],
)
def test_normalized_evidence(batches, key, version, elapsed, limit, unit, applies):
    facts = {(r.case_id, r.version): r.facts for r in batches["0.5B"]}
    assert facts[key, version] == WindowFacts(elapsed, limit, unit, True, applies)


@pytest.mark.parametrize("name", ["cases", "v7", "v8", "policy_focus_05", "policy_focus_15"])
def test_tampering_stops_before_callback(monkeypatch, name):
    read = store.data_file
    doc = json.loads(read(name))
    if name == "cases":
        doc[0]["title"] += "!"
    elif name in ("v7", "v8"):
        doc["text"] += " "
    else:
        doc["responses"][0]["text"] += " "
    monkeypatch.setattr(
        store, "data_file", lambda key: json.dumps(doc) if key == name else read(key)
    )
    with pytest.raises(ValueError):
        replay(lambda *_: pytest.fail("검증 실패 전에 판정 함수를 호출했습니다."))


def test_blind_phase_finishes_before_scoring(monkeypatch, batches):
    read = store.data_file
    calls = []

    def guarded_read(name):
        if name in {"oracle", "policy_qwen_05", "policy_qwen_15"}:
            assert len(calls) == 44
        return read(name)

    def probe(facts, prediction):
        calls.append((facts, prediction))
        return Check(prediction, "unchanged")

    monkeypatch.setattr(store, "data_file", guarded_read)
    result = replay(probe)
    assert calls == [(r.facts, r.prediction) for batch in batches.values() for r in batch]
    for model, batch in result.items():
        assert len(batch.checks) == 22 and len(batch.rows) == 11
        assert tuple(Trial(r.baseline, r.focused) for r in batch.rows) == recorded_trials(model)
        for row in batch.rows:
            assert row.focused == row.guarded
            assert batch.checks[row.focused.case_id, "v7"].outcome == row.guarded.old
            assert batch.checks[row.focused.case_id, "v8"].outcome == row.guarded.new


def test_callback_outputs_are_bound_to_version_and_model(batches):
    inputs = [row for batch in batches.values() for row in batch]
    markers = iter(
        [
            Check(None, "missing") if i % 3 else Check("검토", "uncertain")
            for i in range(len(inputs))
        ]
    )
    result = replay(lambda *_: next(markers))
    for i, (model, row) in enumerate((m, r) for m, b in batches.items() for r in b):
        recorded = result[model].checks[row.case_id, row.version]
        assert recorded.outcome == (None if i % 3 else "검토")
        pair = next(x.guarded for x in result[model].rows if x.guarded.case_id == row.case_id)
        assert recorded.outcome == (pair.old if row.version == "v7" else pair.new)


@pytest.mark.parametrize("bad", [None, "거절", Check("기타", "unchanged"), Check(None, "bad")])
def test_fail_on_invalid_callback(bad):
    with pytest.raises(ValueError, match="반환 형식"):
        replay(lambda *_: bad)


@pytest.mark.parametrize(
    "model,n,losses", [("0.5B", 7, ("F72", "R10", "R15", "T01")), ("1.5B", 5, ("T01",))]
)
def test_unchanged_reference(model, n, losses):
    summary = summarize_repairs(recorded_trials(model))
    assert len(summary.recovered) == n and summary.regressed == losses
    assert summary.action == "block"
