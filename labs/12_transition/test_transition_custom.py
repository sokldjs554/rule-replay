from datetime import date

from transition import Resolution, TransitionInput, resolve_transition


def test_irrelevant_version_cannot_change_result():
    case = TransitionInput(
        purchased_on=date(2026, 11, 27),
        requested_on=date(2026, 12, 7),
        effective_on=date(2026, 12, 1),
        transition="new_orders_only",
        old="거절",
        new="승인",
    )
    expected = Resolution("거절", ("old",), "new_orders_only")
    assert resolve_transition(case) == expected
    assert resolve_transition(case.model_copy(update={"new": None})) == expected


def test_shorter_window_can_also_conflict():
    # 구매 후 10일째 신청은 구판 14일 이내지만 신판 7일을 넘긴다.
    case = TransitionInput(
        purchased_on=date(2026, 11, 28),
        requested_on=date(2026, 12, 8),
        effective_on=date(2026, 12, 1),
        transition="unspecified",
        old="승인",
        new="거절",
    )
    assert resolve_transition(case) == Resolution("검토", ("old", "new"), "conflict")
