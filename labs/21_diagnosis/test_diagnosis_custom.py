from diagnosis import PLAN, Diagnosis, Probe, diagnose


def test_alternative_repairs_are_not_joint():
    probes = tuple(
        Probe(fixed, "pass" if "model" in fixed or "grader" in fixed else "fail") for fixed in PLAN
    )
    assert diagnose(probes) == Diagnosis("ambiguous", (("model",), ("grader",)))


def test_unknown_cannot_hide_a_contradiction():
    probes = []
    for fixed in PLAN:
        if fixed == ("policy",):
            result = "unknown"
        elif "retrieval" in fixed and fixed != ("retrieval", "tool"):
            result = "pass"
        else:
            result = "fail"
        probes.append(Probe(fixed, result))

    assert diagnose(tuple(probes)) == Diagnosis("inconsistent", ())
