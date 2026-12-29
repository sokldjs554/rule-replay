"""Cross-check the learner's counter-based computation against direct removal."""

from itertools import product


def test_audit_omits_every_variant_of_one_source(client):
    report = client.post("/v1/audits/verdicts").json()
    assert report["release_evidence"] is False
    impact = report["influence"]
    assert impact["status"] == "robust"
    assert len(impact["rows"]) == 11
    assert min(impact["rows"], key=lambda r: r["gained"] - r["lost"]) == {
        "omitted": "R10",
        "remaining": 19,
        "gained": 5,
        "lost": 0,
    }
    for item in impact["rows"]:
        rows = [r for r in report["rows"] if r["reference"]["case_id"] != item["omitted"]]
        assert len(rows) == item["remaining"]
        assert item["gained"] == sum(r["previous"] != r["reference"]["expected"] for r in rows)
        assert item["lost"] == 0


def test_all_256_paired_outcomes_for_four_runs_with_one_repeated_order():
    from rule_replay.audit.influence import assess
    from rule_replay.audit.influence_inputs import Impact, Trial

    outcomes = list(product((False, True), repeat=2))
    seen = set()
    for pattern in product(outcomes, repeat=4):
        rows = tuple(Trial(str(i), case, *pattern[i]) for i, case in enumerate("CBCA"))
        actual = assess(rows)
        expected = []
        for omitted in "ABC":
            pairs = [(r.previous_ok, r.versioned_ok) for r in rows if r.case_id != omitted]
            expected.append(
                Impact(omitted, len(pairs), pairs.count((False, True)), pairs.count((True, False)))
            )
        assert actual.rows == tuple(expected)
        deltas = [r.gained - r.lost for r in expected]
        if pattern.count((False, True)) <= pattern.count((True, False)):
            assert actual.status == "no_gain"
        else:
            assert actual.status == ("robust" if min(deltas) > 0 else "fragile")
        assert assess(rows[::-1]) == actual
        seen.add(actual.status)
    assert seen == {"robust", "fragile", "no_gain"}
