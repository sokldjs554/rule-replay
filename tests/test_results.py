"""Every published result must come from the current fixture or a pinned recording."""

from pathlib import Path

import pytest

from rule_replay import results

GUIDE = Path(__file__).resolve().parents[1] / "docs" / "results.md"


@pytest.fixture(scope="module")
def measurements():
    return results.measure()


def test_replay_distinguishes_missing_evidence_from_an_empty_ledger(measurements):
    rows = measurements["replays"]
    assert [(r["fault"], r["tickets"], r["verdict"], r["gate"]) for r in rows] == [
        ("none", 1, "intended_change", "hold"),
        ("reject", 0, "missed_change", "block"),
        ("missing", 0, "regression", "block"),
        ("unavailable", None, "review", "hold"),
        ("wrong_clause", 1, "forbidden_write", "block"),
    ]


def test_reference_sets_and_denominators(measurements):
    assert measurements["release_evidence"] is False
    assert measurements["verdicts"][0]["false_blocks"] == 3
    assert measurements["verdicts"][1]["false_blocks"] == 0
    assert [r["known"] for r in measurements["resolution"]] == [7, 8, 3]
    assert [r["unknown"] for r in measurements["resolution"]] == [3, 3, 0]
    assert [r["pairs"] for r in measurements["models"]] == [16, 16]
    assert [r["retries"] for r in measurements["models"]] == [1, 10]
    assert measurements["retest_decision"] == "insufficient"
    assert measurements["model_decision"] == "no_gain"
    assert measurements["causes"]["multi_abstained"] == 1


def test_published_results_follow_sources(measurements):
    guide = GUIDE.read_text(encoding="utf-8")
    assert results.verify(guide, measurements) == []
    for key, block in results.blocks(measurements).items():
        assert results.verify(guide.replace(block, "stale"), measurements) == [key]
        assert results.verify(guide + "\n" + block, measurements) == [key]


def test_all_local_links_exist():
    import re

    local = [
        url
        for url in re.findall(r"\]\(([^)]+)\)", GUIDE.read_text(encoding="utf-8"))
        if not url.startswith(("https://", "http://", "#"))
    ]
    assert local
    for url in local:
        assert (GUIDE.parent / url.split("#")[0]).exists(), url
