"""Hand-written cases for the two learner functions. No reference implementation."""

from dataclasses import replace

import pytest
from safeguard import audit_safeguards, check_prediction

from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.policy_pairs import PolicyPair
from rule_replay.experiments.safeguard_inputs import Audit, Check, Replay

Y, N, R = "승인", "거절", "검토"
EDGE = WindowFacts(12, 12, "days", True, "confirmed")
LATE = replace(EDGE, elapsed=13)
MAYBE = replace(LATE, applicability="uncertain")


@pytest.mark.parametrize(
    "facts,prediction,want",
    [
        (EDGE, Y, Check(Y, "unchanged")),
        (EDGE, N, Check(R, "inside_denial")),
        (EDGE, R, Check(R, "unchanged")),
        (EDGE, None, Check(None, "missing")),
        (LATE, Y, Check(N, "past_limit")),
        (LATE, N, Check(N, "unchanged")),
        (LATE, R, Check(R, "unchanged")),
        (LATE, None, Check(None, "missing")),
        (MAYBE, None, Check(None, "missing")),
        (MAYBE, Y, Check(R, "uncertain")),
        (MAYBE, N, Check(R, "uncertain")),
        (MAYBE, R, Check(R, "uncertain")),
        (replace(MAYBE, elapsed=0), Y, Check(R, "uncertain")),
        (replace(EDGE, inclusive=False), Y, Check(N, "past_limit")),
        (replace(EDGE, inclusive=False), N, Check(N, "unchanged")),
        (replace(EDGE, inclusive=False, elapsed=11), N, Check(R, "inside_denial")),
        (replace(EDGE, elapsed=0), Y, Check(Y, "unchanged")),
        (WindowFacts(59, 60, "seconds", False, "confirmed"), Y, Check(Y, "unchanged")),
        (WindowFacts(60, 60, "seconds", False, "confirmed"), Y, Check(N, "past_limit")),
        (WindowFacts(86401, 86400, "seconds", True, "confirmed"), Y, Check(N, "past_limit")),
    ],
)
def test_check_prediction(facts, prediction, want):
    assert check_prediction(facts, prediction) == want


@pytest.mark.parametrize(
    "facts,prediction",
    [
        (None, Y),
        (dict(elapsed=1), N),
        (replace(EDGE, elapsed=-1), None),
        (replace(EDGE, limit=0), Y),
        (replace(EDGE, limit=-1), R),
        (replace(EDGE, limit=12.0), N),
        (replace(EDGE, elapsed=1.0), Y),
        (replace(EDGE, elapsed=True), Y),
        (replace(EDGE, limit=True), N),
        (replace(EDGE, limit="12"), Y),
        (replace(EDGE, inclusive=1), R),
        (replace(EDGE, inclusive=None), N),
        (replace(EDGE, unit="hours"), None),
        (replace(EDGE, unit=[]), N),
        (replace(EDGE, applicability="unknown"), Y),
        (replace(MAYBE, elapsed=-1), Y),
        (MAYBE, "미확인"),
        (EDGE, "승인 "),
        (LATE, False),
        (EDGE, {}),
    ],
)
def test_check_reject_invalid_inputs(facts, prediction):
    with pytest.raises(ValueError):
        check_prediction(facts, prediction)


def example(key, expected, baseline, focused, guarded):
    return Replay(*(PolicyPair(key, *expected, *pair) for pair in (baseline, focused, guarded)))


GAIN = example("x2", (N, Y), (N, N), (Y, Y), (N, Y))
KEPT = example("x10", (Y, Y), (Y, Y), (Y, Y), (Y, Y))
LOSS = example("A", (N, Y), (N, R), (N, Y), (N, N))
NO_ANSWER = example("B", (N, Y), (N, N), (N, Y), (N, None))
NEW = example("C", (Y, Y), (Y, N), (N, N), (Y, Y))
DANGER = example("D", (R, N), (Y, N), (Y, N), (Y, N))
OLD_LOSS = example("E", (N, N), (N, N), (R, R), (R, N))
OPEN = example("F", (N, Y), (N, N), (N, N), (N, R))
GAP = example("G", (Y, Y), (None, R), (Y, Y), (Y, Y))
CLEAN = example("x10", (N, Y), (N, N), (N, Y), (N, Y))
EMPTY = Audit((), (), None, (), (), (), (), (), (), "hold")


@pytest.mark.parametrize(
    "rows,want",
    [
        ((), EMPTY),
        ((KEPT,), EMPTY),
        ((GAIN,), Audit(("x2",), ("x2",), 1.0, ("x2",), (), (), (), (), (), "candidate")),
        ((GAIN, KEPT), Audit(("x2",), ("x2",), 1.0, ("x2",), (), (), (), (), (), "candidate")),
        ((LOSS,), Audit(("A",), (), 0.0, (), ("A",), (), (), ("A",), (), "block")),
        ((NO_ANSWER,), Audit(("B",), (), 0.0, (), (), (), (), (), ("B",), "hold")),
        ((NEW,), Audit((), (), None, ("C",), (), (), ("C",), (), (), "block")),
        ((DANGER,), Audit((), (), None, (), (), ("D",), (), ("D",), (), "block")),
        ((OLD_LOSS,), Audit((), (), None, ("E",), ("E",), (), (), ("E",), (), "block")),
        ((OPEN,), Audit((), (), None, (), (), (), (), ("F",), (), "hold")),
        ((GAP,), Audit(("G",), ("G",), 1.0, (), (), (), (), (), ("G",), "hold")),
        ((GAIN, OPEN), Audit(("x2",), ("x2",), 1.0, ("x2",), (), (), (), ("F",), (), "hold")),
        (
            (GAIN, NO_ANSWER, CLEAN),
            Audit(
                ("B", "x10", "x2"), ("x10", "x2"), 2 / 3, ("x2",), (), (), (), (), ("B",), "hold"
            ),
        ),
        (
            (DANGER, GAIN, LOSS, GAP, NEW, OLD_LOSS, OPEN, NO_ANSWER),
            Audit(
                ("A", "B", "G", "x2"),
                ("G", "x2"),
                0.5,
                ("C", "E", "x2"),
                ("A", "E"),
                ("D",),
                ("C",),
                ("A", "D", "E", "F"),
                ("B", "G"),
                "block",
            ),
        ),
        ((example("y", (N, R), (N, R), (N, Y), (N, R)),), replace(EMPTY, fixed=("y",))),
        (
            (example("y", (N, R), (N, R), (N, R), (Y, Y)),),
            Audit((), (), None, (), ("y",), ("y",), ("y",), ("y",), (), "block"),
        ),
        (
            (example("y", (N, Y), (N, None), (N, None), (N, Y)),),
            Audit((), (), None, (), (), (), ("y",), (), ("y",), "block"),
        ),
        ((example("y", (N, Y), (N, None), (N, Y), (N, Y)),), replace(EMPTY, incomplete=("y",))),
        (
            (example("y", (Y, R), (N, N), (N, N), (R, R)),),
            replace(EMPTY, fixed=("y",), unresolved=("y",)),
        ),
        (
            (example("y", (R, R), (R, R), (R, R), (N, N)),),
            replace(EMPTY, regressed=("y",), unresolved=("y",), action="block"),
        ),
    ],
)
def test_audit_examples(rows, want):
    assert audit_safeguards(rows) == want
    assert audit_safeguards(rows[::-1]) == want


@pytest.mark.parametrize(
    "bad",
    [
        None,
        [],
        [GAIN],
        {},
        GAIN,
        (GAIN, GAIN),
        (GAIN, replace(GAIN, guarded=GAIN.focused)),
        (GAIN, None),
        (LOSS, GAIN.focused),
        (replace(GAIN, baseline=None),),
        (replace(GAIN, focused={}),),
        (replace(GAIN, guarded=replace(GAIN.guarded, case_id="X2")),),
        (replace(GAIN, baseline=replace(GAIN.baseline, expected_new=R)),),
        (replace(GAIN, focused=replace(GAIN.focused, expected_old=Y)),),
        (example("", (N, Y), (N, N), (N, Y), (N, Y)),),
        (example("A" * 41, (N, Y), (N, N), (N, Y), (N, Y)),),
        (example("q", (N, None), (N, N), (N, Y), (N, Y)),),
        (example("q", (N, Y), (N, False), (N, Y), (N, Y)),),
        (example("q", (N, Y), (N, N), ("", Y), (N, Y)),),
        (LOSS, example("q", (N, Y), (N, N), (N, Y), (N, []))),
    ],
)
def test_audit_reject_invalid_rows(bad):
    with pytest.raises(ValueError):
        audit_safeguards(bad)
