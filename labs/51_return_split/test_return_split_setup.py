"""Verify public fixtures and private-round handling using synthetic stand-ins."""

import json
from dataclasses import asdict
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from rule_replay import store
from rule_replay.holdout import return_pool as pool
from rule_replay.models import KST
from rule_replay.policy.document import digest


def order(**changes):
    purchased = datetime(2026, 12, 2, 23, 58, tzinfo=KST)
    fields = dict(
        id="one",
        family="alpha",
        question="반품을 신청합니다",
        product="general",
        purchase=purchased,
        receipt=purchased + timedelta(minutes=1),
        requested=purchased + timedelta(minutes=2),
    )
    return pool.Order(**(fields | changes))


def test_public_practice_only(monkeypatch):
    read = store.data_file

    def limited(name):
        assert name in ("cases", "review_cases", "whys_cases")
        return read(name)

    monkeypatch.setattr(store, "data_file", limited)
    monkeypatch.setattr(pool, "_load", lambda *_: pytest.fail("비공개 자료를 읽었습니다."))
    rows = pool.practice()
    assert len(rows) == len({r.id for r in rows}) == 71
    assert sum(r.side == "candidate" for r in rows) == 6
    assert sum(r.timeline is None for r in rows if r.side == "history") == 25
    assert all(set(asdict(r)) == {"id", "family", "side", "question", "timeline"} for r in rows)


def test_practice_controls():
    rows = {r.id: r for r in pool.practice()}
    assert rows["R10"].family == rows["LAB1"].family
    assert rows["R10"].timeline == rows["LAB2"].timeline
    assert rows["LAB3"].question == rows["R10"].question + "!"


def test_precommitted_round():
    assert pool.THRESHOLD == 85
    assert pool.plan_digest(focused=True) == pool.PLAN
    assert pool.commitment() == "5d5f0d586ca0ff17559175776d02605f617c7c8b0cac7453acb8cc34fc4e3999"


def test_timeline_ignores_aliases_and_timezone():
    a = order()
    b = order(
        id="two",
        family="beta",
        question="문의 변경",
        purchase=a.purchase.astimezone(UTC),
        receipt=a.receipt.astimezone(UTC),
        requested=a.requested.astimezone(UTC),
    )
    first = pool.sample(a.scenario(), "candidate")
    assert first.timeline == pool.sample(b.scenario(), "history").timeline
    assert len(first.timeline) == 64


@pytest.mark.parametrize("field", ["purchase", "receipt", "requested", "product"])
def test_signature_binds_all_events_and_product(field):
    a = order()
    changed = "fresh" if field == "product" else getattr(a, field) + timedelta(seconds=1)
    b = order(**{field: changed})
    assert (
        pool.sample(a.scenario(), "candidate").timeline
        != pool.sample(b.scenario(), "history").timeline
    )


@pytest.mark.parametrize(
    "extra",
    [
        {"expected": "거절"},
        {"answer": "검토"},
        {"model": "0.5B"},
        {"reviewer": "someone"},
        {"references": []},
        {"split": "dev"},
        {"id": ""},
        {"question": "a"},
        {"receipt": "2026-12-01T00:00:00+09:00"},
        {"purchase": "2026-12-02T10:15:00"},
    ],
)
def test_reject_invalid_private_schema(extra):
    with pytest.raises(ValidationError):
        order(**extra)


def test_calendar_and_second_ranges():
    start = order().purchase
    rows = tuple(order(requested=start + timedelta(days=n, minutes=1)) for n in (7, 8, 14, 15))
    rows += (order(purchase=start - timedelta(days=4)),)
    rows += tuple(
        order(product="fresh", requested=order().receipt + timedelta(seconds=n))
        for n in (172800, 172801)
    )
    assert tuple(pool.coverage(rows).values()) == (1, 2, 1, 1, 1, 1)
    assert (
        pool.coverage((order(requested=start + timedelta(days=7, minutes=2)),))["general_8_14"]
        == 1
    )


@pytest.mark.parametrize("name", ["cases", "review_cases", "whys_cases"])
def test_public_source_drift(monkeypatch, name):
    read = store.data_file
    doc = json.loads(read(name))
    doc[0]["question"] += "!"
    monkeypatch.setattr(store, "data_file", lambda k: json.dumps(doc) if k == name else read(k))
    with pytest.raises(ValueError, match="공개"):
        pool.history()


def test_pinned_input_rejected_if_modified(tmp_path):
    path = tmp_path / "local.json"
    rows = [order().model_dump(mode="json")]
    path.write_text(json.dumps(rows), encoding="utf8")
    assert pool._load(path, digest(rows)) == (order(),)
    path.write_text('[{"question":"never log this"}]', encoding="utf8")
    with pytest.raises(ValueError, match="비공개") as err:
        pool._load(path, digest(rows))
    assert "never log" not in str(err.value)


def test_cannot_substitute_public_cases_for_missing_round(tmp_path):
    with pytest.raises(ValueError, match="비공개"):
        pool.private_batch(tmp_path)


def test_invalid_private_payload_redacted(tmp_path):
    path = tmp_path / "sample.json"
    rows = [{"answer": "private-marker"}]
    path.write_text(json.dumps(rows), encoding="utf8")
    with pytest.raises(ValueError, match="비공개") as err:
        pool._load(path, digest(rows))
    assert "private-marker" not in str(err.value)


def test_wrong_version_rejected(monkeypatch):
    read = store.data_file
    monkeypatch.setattr(
        store, "data_file", lambda k: read(k).replace("14일", "13일") if k == "v8" else read(k)
    )
    with pytest.raises(ValueError, match="고정 정책"):
        pool.coverage((order(),))
