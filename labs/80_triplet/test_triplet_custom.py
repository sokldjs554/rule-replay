"""세 요소 교체의 순서 독립성과 미확인 결과의 우선순위를 검증한다."""

from itertools import combinations

from triplet import judge

from rule_replay.audit.diagnosis import FACTORS, PLAN, Diagnosis, Probe

CONDITIONS = PLAN + tuple(combinations(FACTORS, 3))


def test_shuffled_triplet_keeps_factor_order():
    target = ("retrieval", "model", "tool")
    probes = tuple(Probe(fixed, "pass" if fixed == target else "fail") for fixed in CONDITIONS)
    shuffled = tuple(Probe(p.fixed[1:] + p.fixed[:1], p.result) for p in reversed(probes))

    expected = Diagnosis("joint", (target,))
    assert judge(probes) == expected
    assert judge(shuffled) == expected


def test_two_successes_with_unknown_are_inconclusive():
    outcomes = {
        ("retrieval", "model", "tool"): "pass",
        ("model", "policy", "grader"): "pass",
        ("tool", "policy", "grader"): "unknown",
    }
    probes = tuple(Probe(fixed, outcomes.get(fixed, "fail")) for fixed in CONDITIONS)

    assert judge(probes) == Diagnosis("unknown")
