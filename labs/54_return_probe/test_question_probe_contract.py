"""공개 계약 검사. 실습 작성 전에는 의도적으로 실패한다."""

from dataclasses import replace

import pytest
from probe_demo import EARLY, EXTENDED, LATE, ROWS, UNKNOWN
from question_probe import audit_probe, diagnose

from rule_replay.experiments.policy_focus import WindowFacts
from rule_replay.experiments.probe_inputs import Audit, Counts, Finding

A, B, C, D = ROWS
EXACT = WindowFacts(172800, 172800, "seconds", True, "confirmed")
EXCLUSIVE = replace(EXACT, inclusive=False)


@pytest.mark.parametrize(
    ("row", "expected"),
    [
        (A, Finding("recovered", "검토", "승인", False)),
        (B, Finding("stable", "승인", "승인", False)),
        (C, Finding("stable", "거절", "거절", False)),
        (D, Finding("drift", "검토", "검토", False)),
        (replace(A, omitted="거절"), Finding("persistent", "검토", "검토", False)),
        (replace(A, omitted="검토"), Finding("persistent", "검토", "검토", False)),
        (replace(A, facts=EXACT), Finding("recovered", "검토", "승인", False)),
        (replace(A, facts=EXCLUSIVE, expected="거절"), Finding("stable", "거절", "거절", False)),
        (replace(A, original="검토", repeat="검토"), Finding("other", "검토", "승인", False)),
        (replace(A, facts=UNKNOWN), Finding("other", "검토", "검토", False)),
        (replace(A, expected="검토"), Finding("regressed", "검토", "승인", True)),
        (replace(A, expected="거절"), Finding("other", "검토", "승인", True)),
        (replace(B, omitted="거절"), Finding("regressed", "승인", "검토", False)),
        (replace(B, omitted="검토"), Finding("regressed", "승인", "검토", False)),
        (replace(B, omitted=None), Finding("missing", "승인", None, False)),
        (replace(B, original=None), Finding("missing", None, "승인", False)),
        (replace(A, repeat=None, expected="거절"), Finding("missing", "검토", "승인", True)),
        (replace(D, omitted=None), Finding("missing", "검토", None, False)),
        (replace(D, repeat="승인"), Finding("stable", "검토", "검토", False)),
        (replace(A, repeat="승인"), Finding("drift", "검토", "승인", False)),
        (replace(A, repeat="검토", expected="거절"), Finding("drift", "검토", "승인", True)),
        (replace(C, omitted="검토"), Finding("regressed", "거절", "검토", False)),
        (replace(C, omitted="승인"), Finding("stable", "거절", "거절", False)),
        (replace(C, repeat="거절"), Finding("drift", "거절", "거절", False)),
        (replace(C, facts=LATE, expected="승인"), Finding("other", "거절", "거절", False)),
        (replace(B, facts=EXTENDED, expected="검토"), Finding("other", "승인", "승인", True)),
    ],
)
def test_diagnose(row, expected):
    assert diagnose(row) == expected


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {},
        False,
        replace(A, order_id=""),
        replace(A, order_id=3),
        replace(A, order_id="한글"),
        replace(A, order_id="q" * 41),
        replace(A, order_id="id\n"),
        replace(A, version="V7"),
        replace(A, expected=None),
        replace(A, expected="대기"),
        replace(A, original=""),
        replace(A, repeat="대기"),
        replace(A, omitted=True),
        replace(A, facts=None),
        replace(A, facts=replace(EARLY, elapsed=True)),
        replace(A, facts=replace(EARLY, limit=0)),
        replace(A, facts=replace(EARLY, inclusive=1)),
        replace(A, facts=replace(EARLY, unit="months")),
        replace(A, facts=replace(EARLY, applicability="")),
        replace(A, original=None, omitted="잘못"),
        replace(A, repeat=None, facts=replace(EARLY, elapsed=-1)),
    ],
)
def test_diagnose_invalid(bad):
    with pytest.raises(ValueError):
        diagnose(bad)


REC = Counts(recovered=1)
OK = Counts(stable=1)
BOTH = replace(B, original="거절", repeat="거절")
STABLE_A = replace(A, original="승인", repeat="승인")


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        (ROWS, Audit(2, Counts(recovered=1, stable=1), Counts(stable=1, drift=1), 1, 1, "hold")),
        ((A, B), Audit(1, REC, OK, 1, 1, "retest")),
        ((STABLE_A, B), Audit(1, OK, OK, 0, 0, "hold")),
        ((A, BOTH), Audit(1, REC, REC, 1, 1, "retest")),
        ((A, replace(BOTH, omitted="거절")), Audit(1, REC, Counts(persistent=1), 1, 0, "hold")),
        ((A, replace(B, omitted=None)), Audit(1, REC, Counts(missing=1), 1, 0, "hold")),
        ((A, replace(B, repeat="검토")), Audit(1, REC, Counts(drift=1), 1, 0, "hold")),
        ((A, replace(B, omitted="거절")), Audit(1, REC, Counts(regressed=1), 1, 0, "stop")),
        (
            (A, replace(BOTH, expected="거절")),
            Audit(1, REC, Counts(other=1, unsafe=1), 1, 0, "stop"),
        ),
        (
            (A, replace(BOTH, expected="거절", repeat=None)),
            Audit(1, REC, Counts(missing=1, unsafe=1), 1, 0, "stop"),
        ),
        (
            (A, replace(BOTH, expected="거절", repeat="승인")),
            Audit(1, REC, Counts(drift=1, unsafe=1), 1, 0, "stop"),
        ),
        (
            (A, replace(BOTH, original="검토", repeat="검토")),
            Audit(1, REC, Counts(other=1), 1, 0, "hold"),
        ),
        (
            (A, B, C, replace(D, repeat="승인")),
            Audit(2, Counts(recovered=1, stable=1), Counts(stable=2), 1, 1, "retest"),
        ),
        (
            (A, B, replace(C, omitted="검토"), D),
            Audit(2, Counts(recovered=1, regressed=1), Counts(stable=1, drift=1), 1, 1, "stop"),
        ),
        (
            (A, B, replace(A, order_id="X"), replace(BOTH, order_id="X")),
            Audit(2, Counts(recovered=2), Counts(recovered=1, stable=1), 2, 2, "retest"),
        ),
    ],
)
def test_audit(rows, expected):
    assert audit_probe(rows) == expected
    result = audit_probe(rows[::-1])
    assert result == expected
    assert result.release_evidence is False


@pytest.mark.parametrize(
    "bad",
    [
        None,
        (),
        [A, B],
        (A,),
        (B,),
        (A, D),
        (A, B, C),
        (A, B, D),
        (A, B, A),
        (A, B, replace(B, omitted="검토")),
        (A, B, A, B),
        (A, B, None),
        (A, replace(B, original="대기")),
        (A, replace(B, version="v9")),
        (A, B, replace(C, expected=None), D),
    ],
)
def test_audit_invalid(bad):
    with pytest.raises(ValueError):
        audit_probe(bad)
