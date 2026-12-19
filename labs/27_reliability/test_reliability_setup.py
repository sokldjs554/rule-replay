import json

import pytest
from reliability_demo import read_votes, samples, sheet
from reliability_stats import IDS, METHODS, MODES

from rule_replay.audit.reliability import run


def test_conditions():
    report = run()
    assert not report.release_evidence
    assert len({c.replay_id for c in report.cases}) == 10
    for method in METHODS:
        rows = samples(report, method, {})
        assert [(r.id, r.mode) for r in rows] == [(i, m) for i in IDS for m in MODES]
        assert all(r.human is None for r in rows)


def test_blank_does_not_disclose_grades(tmp_path):
    report = run()
    blank = sheet(report)
    assert all("trials" not in c and c["human"] is None for c in blank["cases"])
    blank["cases"][0]["human"] = "hold"
    path = tmp_path / "local.json"
    path.write_text(json.dumps(blank), encoding="utf-8")
    votes = read_votes(report, path)
    for method in METHODS:
        rows = samples(report, method, votes)
        assert [(r.id, r.mode, r.human) for r in rows if r.human] == [("G01", "control", "hold")]


@pytest.mark.parametrize("bad", ["answer", "vote", "digest", "duplicate"])
def test_bad_sheet(tmp_path, bad):
    report = run()
    raw = sheet(report)
    if bad == "duplicate":
        raw["cases"].append(raw["cases"][0])
    elif bad == "digest":
        raw["digest"] = "old"
    else:
        raw["cases"][0]["answer" if bad == "answer" else "human"] = "changed"
    path = tmp_path / "local.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(ValueError):
        read_votes(report, path)
