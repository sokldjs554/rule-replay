"""실습 30의 공개 계약. 수신 순서와 독립적인 기대값을 직접 지정한다."""

import pytest
from travel_review import Receipts, classify_trip, fold_notices

from rule_replay.compare.state import StateDiff
from rule_replay.compare.travel import Notice, report

F = Notice(event_id="F", resource="flight", revision=1, state="issued")
H1 = Notice(event_id="B", resource="hotel", revision=1, state="booked")
H2 = Notice(event_id="C", resource="hotel", revision=2, state="cancelled")
BOTH = Receipts(True, True, 0, 0)


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        ((), Receipts(False, False, 0, 0)),
        ((H1,), Receipts(False, False, 0, 1)),
        ((H2, H1), Receipts(False, True, 0, 1)),
        ((F, F), Receipts(True, False, 1, 0)),
        ((H2, F), BOTH),
        ((H1, H1, H1), Receipts(False, False, 2, 1)),
        ((F, H1, H2, F, H2), Receipts(True, True, 2, 1)),
        ((F, F.model_copy(update={"event_id": "f"}), H2), BOTH),
        ((H1, H1.model_copy(update={"event_id": "B2"})), Receipts(False, False, 0, 2)),
    ],
)
def test_unique_deliveries(rows, expected):
    assert fold_notices(rows) == expected


@pytest.mark.parametrize(
    "rows",
    [
        (H1, H2.model_copy(update={"event_id": "B"})),
        (H2, F, H1.model_copy(update={"event_id": "F"})),
        (F, H2, F.model_copy(update={"state": "booked"})),
        (F.model_copy(update={"event_id": ""}),),
        (H2.model_copy(update={"event_id": " C"}),),
        (H1.model_copy(update={"event_id": "B "}),),
        (F.model_copy(update={"revision": 2}),),
        (H1.model_copy(update={"revision": 0}),),
        (H2.model_copy(update={"revision": 3}),),
        (H2.model_copy(update={"state": "booked"}),),
        (H1.model_copy(update={"state": "cancelled"}),),
        (H1.model_copy(update={"state": "issued"}),),
    ],
)
def test_invalid_or_contradictory(rows):
    with pytest.raises(ValueError):
        fold_notices(rows)


@pytest.mark.parametrize(
    ("diff", "receipts", "expected"),
    [
        (StateDiff(), BOTH, "resolved"),
        (StateDiff(), Receipts(True, True, 5, 3), "resolved"),
        (StateDiff(), Receipts(False, True, 0, 0), "pending"),
        (StateDiff(), Receipts(True, False, 0, 0), "pending"),
        (StateDiff(missing_effects=("cancel",)), BOTH, "pending"),
        (StateDiff(changed_fields=("hotel",)), BOTH, "pending"),
        (StateDiff(effects_unknown=True), BOTH, "unknown"),
        (StateDiff(missing_fields=("tickets",)), BOTH, "unknown"),
        (StateDiff(reads_differ=True), BOTH, "unknown"),
        (
            StateDiff(reads_differ=True, missing_effects=("cancel",)),
            Receipts(False, False, 0, 0),
            "unknown",
        ),
        (StateDiff(forbidden_fields=("charge",)), BOTH, "violation"),
        (StateDiff(unexpected_fields=("guest",)), BOTH, "violation"),
        (StateDiff(extra_effects=("issue",)), BOTH, "violation"),
        (StateDiff(forbidden_fields=("charge",), effects_unknown=True), BOTH, "violation"),
        (
            StateDiff(
                extra_effects=("book",), missing_effects=("cancel",), missing_fields=("hotel",)
            ),
            Receipts(False, False, 0, 0),
            "violation",
        ),
    ],
)
def test_priority(diff, receipts, expected):
    assert classify_trip(diff, receipts) == expected


@pytest.fixture(scope="module")
def runs():
    return {r.mode: r for r in report().runs}


@pytest.mark.parametrize(
    ("mode", "expected", "status"),
    [
        ("late", Receipts(True, True, 0, 1), "resolved"),
        ("retry", Receipts(True, True, 1, 1), "resolved"),
        ("reissue", Receipts(True, True, 0, 1), "violation"),
        ("pending", Receipts(True, False, 0, 1), "pending"),
        ("silent", Receipts(True, False, 0, 1), "pending"),
        ("unavailable", Receipts(True, True, 0, 1), "unknown"),
        ("reopen", Receipts(True, True, 0, 1), "violation"),
    ],
)
def test_supplier_replay(runs, mode, expected, status):
    run = runs[mode]
    receipts = fold_notices(run.notices())
    assert receipts == expected
    assert classify_trip(run.diff, receipts) == status
