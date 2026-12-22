"""Screening integration checks use public controls or stand-ins only."""

import json
import sys
from itertools import combinations

import pytest

from rule_replay import store
from rule_replay.holdout import return_pool as pool
from rule_replay.holdout import return_screening as audit
from rule_replay.holdout import return_split as split


def test_every_relevant_pair_once(monkeypatch):
    rows = pool.practice()
    pairs = []
    original = split.compare_orders

    def track(a, b):
        pairs.append(frozenset((a.id, b.id)))
        return original(a, b)

    monkeypatch.setattr(split, "compare_orders", track)
    summary = audit.summarize(rows)
    expected = {
        frozenset((a.id, b.id))
        for a, b in combinations(rows, 2)
        if "candidate" in (a.side, b.side)
    }
    assert len(pairs) == len(expected) == 405
    assert set(pairs) == expected
    assert summary["history_candidate_pairs"] == 390
    assert summary["candidate_pairs"] == 15
    assert summary["status"] == "blocked"
    assert (summary["blocked"], summary["review"], summary["clear"]) == (3, 2, 1)
    assert (summary["links"], summary["groups"]) == (4, 2)


def test_default_boundary_and_shared_history():
    # 20 distinct pairs in each question, with 17 in common.
    prefix = "abcdefghijklmnopqr"
    rows = (
        pool.Sample("H1", "history", "H1", None, prefix + "stu"),
        pool.Sample("P1", "candidate", "P1", None, prefix + "xyz"),
        pool.Sample("P2", "candidate", "H1", None, "반품"),
    )
    result = split.screen_pool(rows)
    assert result.groups == (("H1", "P1", "P2"),)
    assert result.blocked == ("P2",)
    assert result.review == ("P1",)
    assert result.links[0] == pool.Link("H1", "P1", (), 17, 40)
    assert split.screen_pool(rows, 86).clear == ("P1",)


def test_pinned_aggregate_matches_commitment():
    record = json.loads(store.data_file(audit.RECORD))
    assert record["protocol"] == pool.commitment()
    assert record["release_evidence"] is False
    assert record["screening"] == {
        "history": 345,
        "candidates": 48,
        "history_candidate_pairs": 16560,
        "candidate_pairs": 1128,
        "threshold_percent": 85,
        "blocked": 0,
        "review": 0,
        "clear": 48,
        "groups": 0,
        "links": 0,
        "status": "eligible",
        "screening_digest": "fa00a387fa400a2a5d59dce1ede7e0a67f03d4618937b18bd6a80a4adc0f3bec",
    }


def test_changed_result_rejected(monkeypatch, tmp_path):
    monkeypatch.setattr(pool, "private_batch", lambda _: pool.practice())
    with pytest.raises(ValueError, match="분리 기록"):
        audit.verify_round(tmp_path)


@pytest.mark.parametrize("case,code", [("same", 1), ("close", 1), ("clean", 0)])
def test_cli_reports_only_aggregates(case, code, tmp_path, monkeypatch, capsys):
    old = pool.Sample("PRIVATE1", "history", "OLD", None, "abcdefghijk")
    text = {"same": old.question, "close": "abcdefghijz", "clean": "다른사례"}[case]
    new = pool.Sample("PRIVATE2", "candidate", "NEW", None, text)
    monkeypatch.setattr(pool, "private_batch", lambda _: (old, new))
    record = audit.private_record(tmp_path)
    monkeypatch.setattr(store, "data_file", lambda _: json.dumps(record))
    monkeypatch.setattr(sys, "argv", ["return_screening", str(tmp_path)])
    if code:
        with pytest.raises(SystemExit) as stop:
            audit.main()
        assert stop.value.code == code
    else:
        audit.main()
    output = capsys.readouterr()
    assert json.loads(output.out) == record
    assert all(
        value not in output.out + output.err for value in (old.id, new.id, old.question, text)
    )


def test_bad_private_input_does_not_leak(tmp_path, monkeypatch, capsys):
    (tmp_path / "prior.json").write_text('["SENSITIVE_INPUT"]')
    monkeypatch.setattr(sys, "argv", ["return_screening", str(tmp_path)])
    with pytest.raises(SystemExit) as stop:
        audit.main()
    assert stop.value.code == 2
    output = capsys.readouterr()
    assert output.out == ""
    assert "SENSITIVE_INPUT" not in output.err
