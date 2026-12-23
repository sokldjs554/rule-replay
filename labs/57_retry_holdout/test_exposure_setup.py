"""Only the preparation path runs in CI before submission. No private assets are required."""

import json
from dataclasses import fields, replace
from datetime import datetime, timedelta

import pytest
from exposure_demo import CANDIDATES, HISTORY, days

from rule_replay import store
from rule_replay.holdout import retry_pool as pool
from rule_replay.holdout import retry_protocol as protocol
from rule_replay.holdout import return_pool
from rule_replay.models import KST
from rule_replay.policy.document import digest


def test_locked_sources_and_public_counts():
    protocol.verify_protocol()
    record = json.loads(store.data_file(pool.RECORD))
    assert record["protocol"] == protocol.LOCK
    assert record["candidates_digest"] == pool.CANDIDATES
    assert record["threshold_percent"] == 85
    assert record["history"] == 393
    assert record["candidates"] == len(pool.STRATA) * protocol.QUOTA == 48
    assert record["history_candidate_pairs"] == 393 * 48
    assert record["candidate_pairs"] == 48 * 47 // 2
    assert record["profiles"] == 367 and record["v7_only_profiles"] == 1
    assert record["blocked"] == record["review"] == 0 and record["clear"] == 48
    assert record["release_evidence"] is False
    assert set(record) == {
        "protocol",
        "candidates_digest",
        "history",
        "profiles",
        "v7_only_profiles",
        "candidates",
        "history_candidate_pairs",
        "candidate_pairs",
        "threshold_percent",
        "blocked",
        "review",
        "clear",
        "screening_digest",
        "profile_digest",
        "release_evidence",
    }


@pytest.mark.parametrize(
    "module",
    [
        "policy_focus",
        "policy_capture",
        "deadline_trial",
        "retry_policy",
        "retry_inputs",
        "safeguard",
        "document",
        "return_pool",
        "return_split",
    ],
)
def test_source_drift_stops_round(monkeypatch, tmp_path, module):
    path = tmp_path / "changed.py"
    path.write_text("# changed", encoding="utf8")
    monkeypatch.setattr(getattr(protocol, module), "__file__", str(path))
    with pytest.raises(ValueError):
        protocol.verify_protocol()


@pytest.mark.parametrize("attr,value", [("MODEL", "1.5B"), ("QUOTA", 7), ("BASE", "other")])
def test_changed_plan(monkeypatch, attr, value):
    monkeypatch.setattr(protocol, attr, value)
    with pytest.raises(ValueError):
        protocol.verify_protocol()


def test_policy_drift(monkeypatch):
    read = store.data_file
    doc = json.loads(read("v8"))
    doc["transition"] = "existing_orders"
    monkeypatch.setattr(store, "data_file", lambda k: json.dumps(doc) if k == "v8" else read(k))
    with pytest.raises(ValueError):
        protocol.verify_protocol()


def test_no_answers_or_text_in_learner_input():
    assert [f.name for f in fields(pool.Candidate)] == ["order_id", "group", "profile", "status"]
    assert [f.name for f in fields(pool.Profile)] == ["v7", "v8"]
    pool.validate_batch(HISTORY, CANDIDATES, 1)
    assert tuple(r.group for r in CANDIDATES) == pool.STRATA


@pytest.mark.parametrize(
    "patch",
    [
        {"elapsed": True},
        {"elapsed": -1},
        {"limit": 0},
        {"limit": False},
        {"unit": "hours"},
        {"inclusive": 1},
        {"applicability": "other"},
    ],
)
def test_bad_window(patch):
    bad = replace(days(2), v7=replace(days(2).v7, **patch))
    with pytest.raises(ValueError):
        pool.validate_exposure((bad,), days(2))
    with pytest.raises(ValueError):
        pool.validate_exposure(HISTORY, bad)


@pytest.mark.parametrize("bad", [None, (), [], (None,), (pool.Profile(None, None),)])
def test_bad_history(bad):
    with pytest.raises(ValueError):
        pool.validate_batch(bad, CANDIDATES, 1)


@pytest.mark.parametrize("bad", [True, 0, -1, 1.0, "2"])
def test_bad_quota(bad):
    with pytest.raises(ValueError):
        pool.validate_batch(HISTORY, CANDIDATES, bad)


@pytest.mark.parametrize(
    "patch",
    [
        {"status": "eligible"},
        {"group": "extra"},
        {"order_id": ""},
        {"order_id": "bad id"},
        {"order_id": "a" * 41},
        {"profile": HISTORY[2]},
        {"profile": None},
    ],
)
def test_bad_candidate(patch):
    with pytest.raises(ValueError):
        pool.validate_batch(HISTORY, (replace(CANDIDATES[0], **patch),), 1)


@pytest.fixture
def orders():
    start = datetime(2027, 1, 10, 23, 59, 59, tzinfo=KST)
    return tuple(
        pool.Order(
            id=f"Ex{i}",
            family=f"Family{i}",
            product=kind,
            question=text,
            purchase=start,
            receipt=start + timedelta(seconds=1),
            requested=start + timedelta(seconds=duration),
        )
        for i, (kind, text, duration) in enumerate(
            [
                ("general", "종이 상자를 반품하려고 합니다", 1),
                ("fresh", "냉장 식재료에 곰팡이가 났어요", 172801),
                ("fresh", "바질이 다 시들었습니다", 172802),
            ]
        )
    )


def test_public_timing_and_partial_history(orders):
    result = pool._assemble(return_pool.history(), pool._public_returns(), orders)
    assert len(result.history) == 39
    assert sum(p.v8 is None for p in result.history) == 1
    assert [r.profile.v7.elapsed for r in result.candidates] == [1, 172800, 172801]
    assert [r.group for r in result.candidates] == [pool.STRATA[i] for i in [0, 4, 5]]


def test_old_candidates_are_treated_as_history(orders):
    first, second, third = orders
    old = return_pool.sample(first.scenario(), "history")
    copied = second.model_copy(update={"question": first.question + "!"})
    result = pool._assemble((old,), (first.scenario(),), (copied, third))
    assert [r.status for r in result.candidates] == ["blocked", "clear"]
    assert result.screening.blocked == (second.id,)


def test_review_preserves_all_candidates(orders):
    first, second, third = orders
    first = first.model_copy(update={"question": "ABCDEFGHIJK"})
    second = second.model_copy(update={"question": "ABCDEFGHIJZ"})
    batch = pool._assemble(
        (return_pool.sample(first.scenario(), "history"),), (first.scenario(),), (third, second)
    )
    assert [r.status for r in batch.candidates] == ["clear", "review"]


@pytest.mark.parametrize("value", ["corrupt", "[]", '[{"private":"do-not-print"}]'])
def test_changed_inputs_do_not_leak(tmp_path, value):
    path = tmp_path / "test.json"
    path.write_text(value)
    with pytest.raises(ValueError) as exc:
        return_pool._load(path, pool.CANDIDATES)
    assert "do-not-print" not in str(exc.value)


def test_evidence_changes_detected(monkeypatch, tmp_path, orders):
    batch = pool._assemble(return_pool.history(), pool._public_returns(), orders)
    monkeypatch.setattr(pool, "private_batch", lambda *args: batch)
    doc = pool.summary(batch)
    monkeypatch.setattr(store, "data_file", lambda key: json.dumps(doc))
    assert pool.verify_round(tmp_path, tmp_path) == batch
    doc["profile_digest"] = digest([])
    with pytest.raises(ValueError):
        pool.verify_round(tmp_path, tmp_path)


def test_lock_checked_before_input_access(monkeypatch, tmp_path):
    monkeypatch.setattr(protocol, "LOCK", "changed")
    monkeypatch.setattr(return_pool, "private_batch", lambda path: pytest.fail("private read"))
    with pytest.raises(ValueError):
        pool.private_batch(tmp_path, tmp_path)
