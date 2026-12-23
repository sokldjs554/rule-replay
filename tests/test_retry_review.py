"""Exercise reviewer isolation with synthetic inputs and a separate test-only key."""

import json
from dataclasses import asdict, replace
from datetime import datetime, timedelta
from itertools import product
from zipfile import ZipFile

import pytest

from rule_replay import store
from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.holdout import retry_pool as pool
from rule_replay.holdout import retry_review as review
from rule_replay.holdout import return_key as key
from rule_replay.holdout.exposure import audit_holdout, classify_exposure
from rule_replay.models import KST
from rule_replay.policy.document import digest


def test_exposure_against_row_intersections():
    variants = tuple(WindowFacts(i, 14, "days", True, "confirmed") for i in (2, 4, 9))
    past = tuple(pool.Profile(a, b) for a, b in product(variants, (*variants, None)))
    for history in product(past, repeat=2):
        for a, b in product(variants, repeat=2):
            old = {i for i, p in enumerate(history) if a == p.v7}
            new = {i for i, p in enumerate(history) if b == p.v8}
            expected = {
                (True, True): "recombined",
                (True, False): "v7_only",
                (False, True): "v8_only",
                (False, False): "unseen",
            }[bool(old), bool(new)]
            assert classify_exposure(history, pool.Profile(a, b)) == (
                "paired" if old & new else expected
            )


def test_public_totals_are_consistent():
    record = json.loads(store.data_file(review.RECORD))
    screening = json.loads(store.data_file(pool.RECORD))
    assert record["screening"] == digest(screening)
    result = record["exposure"]
    assert record["release_evidence"] is result["release_evidence"] is False
    assert result["decision"] == "ready"
    groups = result["groups"]
    assert tuple(row["group"] for row in groups) == pool.STRATA
    assert all(row["n"] == 8 for row in groups)
    assert sum(row["paired"] for row in groups) == 30
    assert sum(row["v7_only"] + row["unseen"] for row in groups) == result["novel_v8"] == 18
    assert result["distinct_novel_v8"] == 18


@pytest.fixture
def batch():
    t = datetime(2027, 2, 1, 1, 30, tzinfo=KST)
    orders = tuple(
        pool.Order(
            id=f"FixtureId{i}",
            family=f"FixtureFamily{i}",
            product="general",
            question=f"검증용 합성 주문 {i}",
            purchase=t,
            receipt=t,
            requested=t + timedelta(days=i),
        )
        for i in range(48)
    )
    return key.Batch("fixture-only", orders, key.RETRY_PROTOCOL)


def test_offline_packets_are_distinct_and_reversible(batch, tmp_path):
    target = tmp_path / "review"
    key.export(batch, target)
    paths = []
    for seat in ("a", "b"):
        name = f"Rule-Replay-57-{seat.upper()}"
        with ZipFile(target / f"{name}.zip") as z:
            assert z.namelist() == [name + ".html"] and z.testzip() is None
            html = z.read(name + ".html").decode()
        assert "FixtureId" not in html and "FixtureFamily" not in html
        assert "default-src 'none'" in html and '"retry-key-"' in html
        assert "progress-retry-key-" in html and "return-key-" not in html
        packet = key.packet(batch, seat)
        assert len(packet["orders"]) == 48
        assert all(set(r) == {"key", "product", "question", "times"} for r in packet["orders"])
        answers = [dict(key=r["key"], v7=None, v8="검토") for r in packet["orders"]]
        sheet = key.Sheet(
            protocol=batch.protocol,
            form=packet["form"],
            seat=seat,
            kind="final",
            answers=tuple(reversed(answers)),
        )
        path = tmp_path / f"retry-key-{seat}.json"
        path.write_text(sheet.model_dump_json())
        paths.append(path)
    assert not set(key.mapping(batch, "a")) & set(key.mapping(batch, "b"))
    assert len(key.paired_votes(batch, *paths)) == 96
    with pytest.raises(ValueError):
        key.paired_votes(batch, *reversed(paths))
    with pytest.raises(ValueError):
        key.paired_votes(replace(batch, protocol=key.PROTOCOL), *paths)
    with pytest.raises(FileExistsError):
        key.export(batch, target)


@pytest.mark.parametrize("field", ["protocol", "form", "kind", "seat"])
def test_reject_cross_round_or_progress(batch, tmp_path, field):
    pack = key.packet(batch, "a")
    sheet = {k: pack[k] for k in ("protocol", "form", "seat")}
    sheet.update(
        kind="final", answers=[dict(key=r["key"], v7=None, v8="검토") for r in pack["orders"]]
    )
    sheet[field] = {"protocol": key.PROTOCOL, "form": "old", "kind": "progress", "seat": "b"}[
        field
    ]
    path = tmp_path / "attempt.json"
    path.write_text(json.dumps(sheet))
    with pytest.raises(ValueError):
        key.read_sheet(batch, "a", path)


@pytest.mark.parametrize("failure", ["blocked", "review", "incomplete", "changed"])
def test_gate_prevents_packet_from_unapproved_batch(monkeypatch, tmp_path, failure):
    facts = WindowFacts(5, 7, "days", True, "confirmed")
    profile = pool.Profile(facts, replace(facts, limit=14))
    previous = (pool.Profile(facts, None),)
    rows = tuple(pool.Candidate(str(i), g, profile, "clear") for i, g in enumerate(pool.STRATA))
    if failure in {"blocked", "review"}:
        rows = (replace(rows[0], status=failure), *rows[1:])
    screening = pool.Screening((), (), (), (), (), "eligible")
    data = pool.Batch(previous, rows, screening, 1)
    record = review.summarize(data)
    assert record["exposure"] == asdict(audit_holdout(previous, rows))
    if failure == "changed":
        record["exposure"]["decision"] = "ready"
    monkeypatch.setattr(pool, "verify_round", lambda *_: data)
    monkeypatch.setattr(store, "data_file", lambda *_: json.dumps(record))
    monkeypatch.setattr(review.return_pool, "_load", lambda *_: pytest.fail("bad gate"))
    with pytest.raises(ValueError):
        review.load_round(tmp_path, tmp_path)


def test_export_checkout_boundaries(tmp_path):
    base = tmp_path / "outer"
    marker = base / ".git"
    marker.mkdir(parents=True)
    (marker / "HEAD").write_text("ref: refs/heads/main")
    assert review.in_checkout(base / "out")
    worktree = tmp_path / "worktree"
    worktree.mkdir()
    (worktree / ".git").write_text("gitdir: somewhere")
    assert review.in_checkout(worktree / "out")
