"""Hand-calculated development examples, unrelated to the private capture."""

from dataclasses import replace

import pytest
from eval_demo import ROWS
from return_eval import evaluate_round, score_slice

from rule_replay.experiments.return_inputs import Metrics, Report, Row, Segment, wilson

A = Row("R1", "v7", "general_0_7", "승인", "승인", "승인")
B = Row("R2", "v7", "general_15_plus", "거절", "승인", "거절")
C = Row("R3", "v7", "transition", "검토", "거절", "검토")
D = Row("R4", "v7", "fresh_after_48h", "거절", None, None)
E = Row("R5", "v7", "fresh_to_48h", "승인", "승인", "검토")
F = Row("R6", "v7", "general_15_plus", "거절", "거절", "승인")
G = Row("R7", "v7", "general_0_7", "승인", "거절", "승인")
H = Row("R8", "v7", "transition", "검토", "승인", "승인")
UNRESOLVED = Row("R9", "v7", "fresh_to_48h", "승인", "거절", "검토")
J = Row("R10", "v7", "general_8_14", "거절", "거절", None)
K = Row("R11", "v7", "transition", "검토", None, "검토")
W0 = wilson(0, 1)
W1 = wilson(1, 1)
PASS = Metrics(1, 1, 1, 0, 0, 0, 0, 0, 0, 0, 0.0, 1.0, W1, W1)
FIX = Metrics(1, 0, 1, 1, 0, 0, 1, 0, 0, 0, 1.0, 1.0, W0, W1)
MISS = Metrics(1, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0.0, 1.0, W0, W0)
LOST = Metrics(1, 1, 0, 0, 1, 0, 0, 0, 1, 0, -1.0, 1.0, W1, W0)
UNSAFE = Metrics(1, 0, 0, 0, 0, 0, 1, 1, 1, 0, 0.0, 1.0, W0, W0)
V7 = Metrics(3, 2, 3, 1, 0, 0, 1, 0, 0, 0, 1 / 3, 1.0, wilson(2, 3), wilson(3, 3))
V8 = Metrics(3, 1, 2, 1, 0, 0, 1, 0, 0, 1, 1 / 3, 1.0, wilson(1, 3), wilson(2, 3))


def check_metrics(actual, want):
    assert isinstance(actual, Metrics)
    for name in (
        "n",
        "before_correct",
        "after_correct",
        "improved",
        "regressed",
        "promoted",
        "unsafe_before",
        "unsafe_after",
        "unresolved",
        "missing",
    ):
        assert type(getattr(actual, name)) is int
        assert getattr(actual, name) == getattr(want, name)
    for name in ("delta", "p_exact", "before_ci", "after_ci"):
        v = getattr(actual, name)
        if name.endswith("_ci"):
            assert isinstance(v, tuple)
        else:
            assert type(v) is float
        assert v == pytest.approx(getattr(want, name), abs=1e-12)


@pytest.mark.parametrize(
    "rows,want",
    [
        ((A,), PASS),
        ((B,), FIX),
        ((C,), replace(FIX, unsafe_before=0)),
        ((D,), MISS),
        ((E,), LOST),
        ((F,), replace(LOST, promoted=1, unsafe_after=1)),
        ((G,), replace(FIX, promoted=1, unsafe_before=0)),
        ((H,), UNSAFE),
        ((UNRESOLVED,), replace(MISS, missing=0, unresolved=1)),
        ((J,), replace(LOST, missing=1, unresolved=0)),
        ((K,), replace(FIX, missing=1, unsafe_before=0)),
        ((replace(G, before=None),), replace(FIX, promoted=1, missing=1, unsafe_before=0)),
        ((replace(B, after=None),), replace(MISS, unsafe_before=1)),
        ((replace(A, order_id="x" * 40),), PASS),
        ((replace(C, before="검토"),), PASS),
        ((B, E), Metrics(2, 1, 1, 1, 1, 0, 1, 0, 1, 0, 0.0, 1.0, wilson(1, 2), wilson(1, 2))),
        (ROWS[::2], V7),
        (ROWS[1::2], V8),
        (
            tuple(replace(B, order_id=str(i)) for i in range(6)),
            Metrics(6, 0, 6, 6, 0, 0, 6, 0, 0, 0, 1.0, 1 / 32, wilson(0, 6), wilson(6, 6)),
        ),
        (
            tuple(replace(E, order_id=str(i)) for i in range(5)) + (C,),
            Metrics(6, 5, 1, 1, 5, 0, 0, 0, 5, 0, -4 / 6, 14 / 64, wilson(5, 6), wilson(1, 6)),
        ),
    ],
)
def test_score_examples(rows, want):
    check_metrics(score_slice(rows), want)
    check_metrics(score_slice(rows[::-1]), want)


@pytest.mark.parametrize(
    "bad",
    [
        None,
        (),
        [],
        [A],
        (None,),
        ({},),
        (A, A),
        (A, replace(B, version="v8")),
        *[(replace(A, order_id=i),) for i in ("", "a\n", "한글", "a b", "x" * 41, [], None, 0)],
        *[(replace(A, version=i),) for i in ("v6", "v8 ", 7, [], None)],
        *[(replace(A, group=i),) for i in ("", "fresh", "transition ", None, [])],
        *[(replace(A, expected=i),) for i in (None, "보류", "", 1, [], True)],
        *[(replace(A, before=i),) for i in ("승인 ", "보류", [], False)],
        *[(replace(A, after=i),) for i in ("검토\n", "", {}, 1)],
    ],
)
def test_score_invalid(bad):
    with pytest.raises(ValueError):
        score_slice(bad)


@pytest.mark.parametrize(
    "row,metric,decision",
    [
        (A, PASS, "clean"),
        (B, FIX, "clean"),
        (D, MISS, "hold"),
        (E, LOST, "block"),
        (G, replace(FIX, promoted=1, unsafe_before=0), "block"),
        (H, UNSAFE, "block"),
        (UNRESOLVED, replace(MISS, missing=0, unresolved=1), "hold"),
        (J, replace(LOST, missing=1, unresolved=0), "block"),
        (K, replace(FIX, missing=1, unsafe_before=0), "hold"),
        (replace(C, before="검토"), PASS, "clean"),
    ],
)
def test_round_single_order(row, metric, decision):
    other = replace(A, order_id=row.order_id, group=row.group, version="v8")
    for rows in ((row, other), (other, row)):
        got = evaluate_round(rows)
        assert got == Report(metric, PASS, (Segment(row.group, metric, PASS),), decision)
        assert got.release_evidence is False
    assert (
        evaluate_round((replace(other, version="v7"), replace(row, version="v8"))).decision
        == decision
    )


def test_round_groups_and_both_versions():
    for rows in (ROWS, ROWS[::-1], ROWS[::2] + ROWS[1::2]):
        result = evaluate_round(rows)
        assert isinstance(result, Report) and result.release_evidence is False
        check_metrics(result.v7, V7)
        check_metrics(result.v8, V8)
        assert result.decision == "hold"
        assert result.segments == (
            Segment("general_8_14", FIX, PASS),
            Segment("transition", PASS, FIX),
            Segment("fresh_after_48h", PASS, MISS),
        )


def test_round_block_precedence_and_stratum_order():
    old = (H, D, A, B, G, E)
    new = tuple(replace(r, version="v8") for r in old)
    report = evaluate_round(old + new)
    assert report.decision == "block"
    assert tuple(s.group for s in report.segments) == (
        "general_0_7",
        "general_15_plus",
        "transition",
        "fresh_to_48h",
        "fresh_after_48h",
    )
    assert report.segments[0].v7.n == 2
    assert report.v7.n == report.v8.n == 6
    assert report.v7.missing == report.v8.missing == 1
    assert report.v7.unsafe_after == report.v8.unsafe_after == 1


@pytest.mark.parametrize(
    "bad",
    [
        None,
        [],
        (),
        list(ROWS),
        (A,),
        (A, A),
        (A, replace(B, version="v8")),
        ROWS[:-1],
        ROWS[1:],
        (*ROWS, ROWS[0]),
        (*ROWS, None),
        *[
            (A, replace(A, version="v8", group=g))
            for g in ("general_15_plus", None, "", "missing", [])
        ],
        *[
            (*ROWS, replace(A, version="v8"), replace(A, **fields))
            for fields in (
                {"order_id": " "},
                {"version": "v8"},
                {"version": "v9"},
                {"expected": None},
                {"before": False},
                {"after": []},
                {"after": "보류"},
            )
        ],
    ],
)
def test_round_invalid(bad):
    with pytest.raises(ValueError):
        evaluate_round(bad)
