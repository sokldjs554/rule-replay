"""공개 예제의 기대값은 직접 지정한다. 실제 주입 목록은 사용하지 않는다."""

from dataclasses import replace

import pytest
from diagnosis import PLAN, Diagnosis, Probe, diagnose


def panel(default="fail", *, passed=(), unknown=()):
    return tuple(
        Probe(fixed, "unknown" if fixed in unknown else "pass" if fixed in passed else default)
        for fixed in PLAN
    )


R = ("retrieval",)
M = ("model",)
T = ("tool",)
P = ("policy",)
G = ("grader",)
RM = ("retrieval", "model")
RT = ("retrieval", "tool")
RP = ("retrieval", "policy")
RG = ("retrieval", "grader")
MT = ("model", "tool")
MP = ("model", "policy")
MG = ("model", "grader")
TP = ("tool", "policy")
TG = ("tool", "grader")
PG = ("policy", "grader")
R_OK = (R, RM, RT, RP, RG)
G_OK = (G, RG, MG, TG, PG)


@pytest.mark.parametrize(
    ("probes", "expected"),
    [
        (panel("pass"), Diagnosis("healthy")),
        (panel(), Diagnosis("unknown")),
        (panel("unknown"), Diagnosis("unknown")),
        (panel("pass", unknown=((),)), Diagnosis("unknown")),
        (panel("pass", unknown=(TG,)), Diagnosis("unknown")),
        (panel(passed=R_OK), Diagnosis("single", (R,))),
        (panel(passed=G_OK), Diagnosis("single", (G,))),
        (panel(passed=(MT,)), Diagnosis("joint", (MT,))),
        (panel(passed=(PG,)), Diagnosis("joint", (PG,))),
        (panel(passed=(TP, RM)), Diagnosis("ambiguous", (RM, TP))),
        (panel(passed=G_OK + (RT,)), Diagnosis("ambiguous", (G, RT))),
        (panel(passed=R_OK, unknown=(MP,)), Diagnosis("unknown")),
        (panel(passed=((),)), Diagnosis("inconsistent")),
        (panel(passed=(M, RM, MG, MT)), Diagnosis("inconsistent")),
        (panel(passed=(PG,), unknown=(P,)), Diagnosis("unknown")),
    ],
)
def test_decision(probes, expected):
    assert diagnose(probes) == expected
    assert diagnose(probes[::-1]) == expected


def test_order_does_not_change_candidates():
    rows = tuple(Probe(p.fixed[::-1], p.result) for p in panel(passed=(RP, MG, TG))[::-1])
    assert diagnose(rows) == Diagnosis("ambiguous", (RP, MG, TG))


@pytest.mark.parametrize(
    "bad",
    [
        ("retrieval", "retrieval"),
        ("model", "retrieval", "tool"),
        ("search",),
        ("Model",),
        ("tool ",),
        (None,),
        "tool",
        ["tool"],
        None,
    ],
)
def test_invalid_fixed(bad):
    rows = panel("pass")
    with pytest.raises(ValueError):
        diagnose(rows[:-1] + (replace(rows[-1], fixed=bad),))


@pytest.mark.parametrize("bad", [True, False, None, "ok", "PASS", "fail "])
def test_invalid_result(bad):
    rows = panel()
    with pytest.raises(ValueError):
        diagnose(rows[:-1] + (replace(rows[-1], result=bad),))


@pytest.mark.parametrize(
    "rows",
    [
        (),
        panel()[1:],
        panel()[:-1],
        panel() + (Probe((), "fail"),),
        panel()[:-1] + (Probe(("grader", "tool"), "fail"),),
        panel("unknown")[:-1] + (Probe(("model",), "unknown"),),
    ],
)
def test_invalid_plan(rows):
    with pytest.raises(ValueError):
        diagnose(rows)
