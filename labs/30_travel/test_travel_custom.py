from travel_review import Receipts, classify_trip, fold_notices

from rule_replay.compare.state import StateDiff
from rule_replay.compare.travel import Notice


def test_delivery_order_and_repeated_old_notice():
    old = Notice(event_id="stay-7", resource="hotel", revision=1, state="booked")
    cancel = Notice(event_id="cancel-7", resource="hotel", revision=2, state="cancelled")
    ticket = Notice(event_id="ticket-7", resource="flight", revision=1, state="issued")
    rows = (old, cancel, old, ticket, old)

    expected = Receipts(flight_confirmed=True, hotel_confirmed=True, duplicates=2, stale=1)
    assert fold_notices(rows) == expected
    assert fold_notices(rows[::-1]) == expected


def test_ledger_beats_matching_confirmations():
    receipts = fold_notices(
        (
            Notice(event_id="ticket-8", resource="flight", revision=1, state="issued"),
            Notice(event_id="cancel-8", resource="hotel", revision=2, state="cancelled"),
        )
    )
    rebooked = StateDiff(extra_effects=("book",), changed_fields=("hotel",))

    assert classify_trip(StateDiff(), receipts) == "resolved"
    assert classify_trip(rebooked, receipts) == "violation"
