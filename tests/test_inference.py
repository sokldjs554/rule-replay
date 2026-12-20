"""Check the projection against the original observations, including partial regressions."""

from rule_replay.experiments import report
from rule_replay.policy.document import digest


def test_all_fixed_comparisons_share_the_complete_evidence(client):
    data = client.get("/v1/experiments/returns").json()
    plan = data["inference"]
    assert plan["release_evidence"] is False
    assert plan["rule"] == "all-correct" and plan["alpha"] == 0.05
    assert plan["pairs"] == {key: list(key) for key in ("BE", "AB", "BC", "BD")}
    assert plan["pairs"].keys() == data["paired_families"].keys() == data["comparisons"].keys()
    cases = {case["id"]: case for case in data["cases"]}
    assert sorted(i for f in plan["families"] for i in f["case_ids"]) == sorted(cases)
    for row in plan["families"]:
        assert all(cases[i]["family"] == row["family"] for i in row["case_ids"])
        assert row["hits"].keys() == data["configs"].keys()
        for arm, hits in row["hits"].items():
            runs = [
                o
                for o in data["capture"]["observations"]
                if o["case_id"] in row["case_ids"] and o["arm"] == arm
            ]
            assert len(runs) == row["attempts_per_arm"] == 3
            assert hits == sum(o["prediction"] == cases[o["case_id"]]["expected"] for o in runs)


def test_one_miss_changes_a_whole_family_but_not_the_protocol():
    base = report.recorded_report()
    raw = base.capture.model_dump(mode="json", exclude={"digest"})
    raw["observations"].reverse()
    replay = report.score_capture(raw | {"digest": digest(raw)})
    assert replay.inference == base.inference
    assert replay.paired_families == base.paired_families
    obs = next(o for o in raw["observations"] if o["case_id"] == "R10" and o["arm"] == "E")
    obs["prediction"] = "fresh"
    changed = report.score_capture(raw | {"digest": digest(raw)})
    assert changed.inference.protocol_digest == base.inference.protocol_digest
    assert changed.capture.digest != base.capture.digest
    row = next(f for f in changed.inference.families if f.family == "R10")
    assert row.hits["E"] == 2 and not row.passed("E")
    assert changed.paired_families["BE"].regressed == 3
    assert changed.paired_families["BE"].p_exact == 0.25
    for key in ("AB", "BC", "BD"):
        assert changed.paired_families[key] == base.paired_families[key]


def test_two_cases_in_one_family_have_one_vote(monkeypatch):
    base = report.recorded_report()
    selected, other, source = report.inputs()
    grouped = [c.model_copy(update={"family": "R00"}) if c.id == "R05" else c for c in selected]
    monkeypatch.setattr(report, "inputs", lambda: (grouped, other, source))
    result = report.score_capture(base.capture.model_dump())
    assert result.inference.protocol_digest != base.inference.protocol_digest
    f = next(f for f in result.inference.families if f.family == "R00")
    assert f.case_ids == ("R00", "R05") and f.attempts_per_arm == 6
    assert f.hits["B"] == 6 and f.hits["E"] == 0
    assert result.paired_families["BE"].regressed == 1
